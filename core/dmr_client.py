import socket
import threading
import time
import logging
import struct
import queue
import json
import hashlib
import asyncio
from .dmr_encoder import DMREncoder

class DMRClient:
    def __init__(self, callsign="KE0CGB", dmr_id=3114560, master_host="3102.master.brandmeister.network", master_port=62031, password="", vocoder=None, on_rx_voice=None, on_status_change=None):
        self.callsign = callsign.upper()
        self.dmr_id = int(dmr_id)

        if self.dmr_id < 100000000:
            self.repeater_id = (self.dmr_id * 100 + 1).to_bytes(4, 'big')
        else:
            self.repeater_id = self.dmr_id.to_bytes(4, 'big')

        self.master_host = master_host
        self.master_port = int(master_port)
        self.password = password

        self.vocoder = vocoder
        self.on_rx_voice = on_rx_voice
        self.on_status_change = on_status_change

        self.sock = None
        self.master_addr = None
        self.is_connected = False
        self.running = False
        self.use_ws = False
        self.auth_state = "DISCONNECTED"
        self.last_disconnect_reason = ""

        self.last_tx_packet = None
        self.last_tx_time = 0.0
        self.retry_count = 0
        self.last_rx_time = 0.0

        self.thread_rx = None
        self.thread_ping = None
        self.tx_thread = None
        self.thread_ws = None

        self.ws_loop = None
        self.ws = None

        self.encoder = DMREncoder(src_id=self.dmr_id, dst_id=9990, call_type="private")

        self.tx_active = False
        self.tx_seq = 0
        self.burst_idx = 0
        self.tx_queue = queue.Queue()

    def set_credentials(self, callsign, dmr_id, master_host, master_port, password):
        self.callsign = callsign.upper()
        self.dmr_id = int(dmr_id)
        if self.dmr_id < 100000000:
            self.repeater_id = (self.dmr_id * 100 + 1).to_bytes(4, 'big')
        else:
            self.repeater_id = self.dmr_id.to_bytes(4, 'big')
        self.master_host = master_host
        self.master_port = int(master_port)
        self.password = password
        self.encoder.src_id = self.dmr_id

    def _set_auth_state(self, new_state):
        old_state = getattr(self, "auth_state", "DISCONNECTED")
        self.auth_state = new_state
        logging.info(f"[STATE] Handshake State Transition: {old_state} -> {new_state}")

    def connect(self):
        if self.running:
            self.disconnect()
            time.sleep(0.2)
        self.running = True
        self.is_connected = False
        self.last_disconnect_reason = ""
        self.retry_count = 0
        self.last_tx_packet = None
        self.last_tx_time = 0.0
        self.last_rx_time = time.time()
        self._set_auth_state("DISCONNECTED")

        is_ws = (self.master_host.startswith("ws://") or
                 self.master_host.startswith("wss://") or
                 self.master_port == 8081)

        if is_ws:
            self.use_ws = True
            self.thread_ws = threading.Thread(target=self._ws_loop, daemon=True)
            self.thread_ws.start()
        else:
            self.use_ws = False
            try:
                ip = socket.gethostbyname(self.master_host)
                self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
                self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
                self.sock.bind(("0.0.0.0", 0))
                self.sock.settimeout(2.0)
                self.master_addr = (ip, self.master_port)
                logging.info(f"UDP Socket bound on port {self.sock.getsockname()[1]}, target {self.master_addr}")
            except Exception as e:
                logging.error(f"DNS lookup or socket bind failed for {self.master_host}: {e}")
                self.last_disconnect_reason = f"Socket Error: {e}"
                if self.on_status_change: self.on_status_change(False, self.last_disconnect_reason)
                self.running = False
                return

            self.thread_rx = threading.Thread(target=self._rx_loop, daemon=True)
            self.thread_rx.start()

            self.thread_ping = threading.Thread(target=self._ping_loop, daemon=True)
            self.thread_ping.start()

            self._send_login()

    def disconnect(self, reason="Disconnected"):
        self.running = False
        self.is_connected = False
        self.last_disconnect_reason = reason
        self._set_auth_state("DISCONNECTED")
        if self.sock:
            try: self.sock.close()
            except: pass
            self.sock = None
        if self.on_status_change: self.on_status_change(False, reason)

    def _ws_loop(self):
        try:
            import websockets
        except ImportError:
            logging.error("websockets package missing! Run 'pip install websockets'")
            if self.on_status_change: self.on_status_change(False, "Missing websockets package")
            return

        async def run_client():
            self.ws_loop = asyncio.get_running_loop()
            url = self.master_host
            if not url.startswith("ws://") and not url.startswith("wss://"):
                url = f"ws://{self.master_host}:{self.master_port}"

            logging.info(f"Connecting to YWD Hotspot Audio Bridge at {url}...")
            try:
                async with websockets.connect(url) as ws:
                    self.ws = ws
                    self.is_connected = True
                    self._set_auth_state("CONNECTED")
                    logging.info("YWD Hotspot WebSocket Bridge Connected!")
                    if self.on_status_change: self.on_status_change(True, "Connected (YWD Hotspot Bridge)")

                    while self.running:
                        msg = await ws.recv()
                        if isinstance(msg, str):
                            try:
                                data = json.loads(msg)
                                logging.info(f"YWD Hotspot WS Message: {data}")
                            except Exception: pass
                        elif isinstance(msg, bytes):
                            try:
                                count = len(msg) // 4
                                floats = list(struct.unpack(f"<{count}f", msg))
                                if floats and self.on_rx_voice:
                                    self.on_rx_voice(0, 0, floats)
                            except Exception as e:
                                logging.error(f"Error unpacking WS PCM: {e}")
            except Exception as e:
                logging.error(f"YWD Hotspot WS Connection Error: {e}")
                self.is_connected = False
                self._set_auth_state("FAILED")
                if self.on_status_change: self.on_status_change(False, f"YWD Hotspot WS Error: {e}")

        asyncio.run(run_client())

    async def _ws_send_json(self, payload):
        if self.ws:
            await self.ws.send(json.dumps(payload))

    async def _ws_send_bytes(self, raw_bytes):
        if self.ws:
            await self.ws.send(raw_bytes)

    def _send_login(self):
        try:
            self._set_auth_state("WAITING_FOR_SALT")
            rptl_pkt = b"RPTL" + self.repeater_id
            self.last_tx_packet = rptl_pkt
            self.last_tx_time = time.time()
            self.retry_count = 0

            if self.sock and self.master_addr:
                self.sock.sendto(rptl_pkt, self.master_addr)
            logging.info(f"TX RPTL len={len(rptl_pkt)} target={self.master_addr}")
        except Exception as e:
            logging.error(f"Failed to send RPTL login: {e}")

    def _ping_loop(self):
        """Monitors connected health, sends RPTPING every 5s, and handles handshake retransmissions"""
        last_ping_time = 0.0
        while self.running:
            time.sleep(1.0)
            now = time.time()

            if not self.running: break

            # --- Handshake Retransmission Logic ---
            if self.auth_state in ["WAITING_FOR_SALT", "WAITING_FOR_AUTH_ACK", "WAITING_FOR_CONFIG_ACK"]:
                if now - self.last_tx_time >= 10.0:
                    if self.retry_count < 3:
                        self.retry_count += 1
                        self.last_tx_time = now
                        if self.last_tx_packet and self.sock and self.master_addr:
                            try:
                                self.sock.sendto(self.last_tx_packet, self.master_addr)
                                logging.info(f"Retransmitting handshake packet for state {self.auth_state} (retry {self.retry_count}/3)")
                            except Exception as retrans_err:
                                logging.error(f"Retransmit error: {retrans_err}")
                    else:
                        logging.warning(f"Handshake timed out in state {self.auth_state} after 3 retries.")
                        self.last_disconnect_reason = "Handshake Timed Out (Server Unresponsive)"
                        self.is_connected = False
                        self._set_auth_state("DISCONNECTED")
                        if self.on_status_change:
                            self.on_status_change(False, self.last_disconnect_reason)
                        # Backoff and reconnect
                        time.sleep(5.0)
                        if self.running:
                            self.connect()
                        return

            # --- Connected Session Health Check & Keepalive ---
            elif self.auth_state == "CONNECTED" and self.is_connected:
                # Send RPTPING every 5 seconds
                if now - last_ping_time >= 5.0:
                    last_ping_time = now
                    try:
                        ping_pkt = b"RPTPING" + self.repeater_id
                        assert len(ping_pkt) == 11, f"RPTPING packet length must be 11, got {len(ping_pkt)}"
                        if self.sock and self.master_addr:
                            self.sock.sendto(ping_pkt, self.master_addr)
                            logging.info(f"TX RPTPING len={len(ping_pkt)}")
                    except Exception as e:
                        logging.debug(f"RPTPING error: {e}")

                # 60-Second RX Timeout Check
                if now - self.last_rx_time >= 60.0:
                    logging.warning("Connected session timeout: No valid master response received for 60 seconds.")
                    self.last_disconnect_reason = "Connection Timed Out (No response for 60s)"
                    self.is_connected = False
                    self._set_auth_state("DISCONNECTED")
                    if self.on_status_change:
                        self.on_status_change(False, self.last_disconnect_reason)
                    time.sleep(5.0)
                    if self.running:
                        self.connect()
                    return

    def build_rptc_packet(self):
        """Builds and returns the exact 302-byte fixed-width ASCII RPTC repeater configuration packet from CDMRGateway::getConfig()"""
        callsign_b = self.callsign.encode('ascii', errors='ignore').ljust(8, b' ')[:8]
        rx_freq_b = f"{438800000:09d}".encode('ascii')[:9]
        tx_freq_b = f"{438800000:09d}".encode('ascii')[:9]
        power_b = f"{1:02d}".encode('ascii')[:2]
        color_code_b = f"{1:02d}".encode('ascii')[:2]
        lat_b = b"00.00000"[:8]
        lon_b = b"000.00000"[:9]
        height_b = f"{0:03d}".encode('ascii')[:3]
        location_b = b"Desktop Hotspot".ljust(20, b' ')[:20]
        description_b = b"DMR Desktop App".ljust(19, b' ')[:19]
        slots_b = b"4"[:1]  # ASCII "4" = Simplex Hotspot capability in MMDVMHost/DMRGateway
        url_b = b"https://brandmeister.network".ljust(124, b' ')[:124]
        software_id_b = b"MMDVM".ljust(40, b' ')[:40]
        package_id_b = b"MMDVMHost".ljust(40, b' ')[:40]

        packet = (b"RPTC" + self.repeater_id + callsign_b + rx_freq_b + tx_freq_b +
                  power_b + color_code_b + lat_b + lon_b + height_b +
                  location_b + description_b + slots_b + url_b +
                  software_id_b + package_id_b)

        assert len(packet) == 302, f"RPTC configuration packet must be exactly 302 bytes, got {len(packet)}"
        return packet

    def _send_config(self):
        """Transmits the 302-byte ASCII RPTC repeater configuration packet built by build_rptc_packet()"""
        try:
            packet = self.build_rptc_packet()
            self.last_tx_packet = packet
            self.last_tx_time = time.time()
            self.retry_count = 0

            self._set_auth_state("WAITING_FOR_CONFIG_ACK")
            if self.sock and self.master_addr:
                self.sock.sendto(packet, self.master_addr)
            logging.info(f"TX RPTC len={len(packet)} state=WAITING_FOR_CONFIG_ACK")
        except Exception as e:
            logging.error(f"Failed to send RPTC configuration packet: {e}")

    def handle_master_packet(self, data, addr=None):
        """Processes an incoming UDP packet from Master server through the production state machine"""
        import dmr_utils3.decode as dmr_dec

        if not data or len(data) < 4: return

        # Ignore UDP packets not received from the selected master address
        if addr and self.master_addr and (addr[0] != self.master_addr[0] or addr[1] != self.master_addr[1]):
            logging.debug(f"Ignoring UDP packet from unselected sender: {addr}")
            return

        prefix = data[:4]

        if data.startswith(b"MSTPONG") or data.startswith(b"RPTPONG"):
            logging.info(f"RX MSTPONG len={len(data)}")
            self.last_rx_time = time.time()

        elif data.startswith(b"MSTCL") or data.startswith(b"RPTCL"):
            logging.warning(f"RX MSTCL state={self.auth_state} hex={data[:16].hex()}")
            self.last_disconnect_reason = "Master Closed Connection (MSTCL)"
            self.is_connected = False
            self._set_auth_state("DISCONNECTED")
            if self.on_status_change:
                self.on_status_change(False, self.last_disconnect_reason)

        elif data.startswith(b"MSTNAK") or data.startswith(b"RPTNAK"):
            logging.warning(f"RX MSTNAK state={self.auth_state} hex={data[:16].hex()}")
            self.last_disconnect_reason = f"Master NAK in state {self.auth_state} (Password or ID rejected)"
            self.is_connected = False
            self._set_auth_state("FAILED")
            if self.on_status_change:
                self.on_status_change(False, self.last_disconnect_reason)

        elif data.startswith(b"RPTACK"):
            if self.auth_state == "WAITING_FOR_SALT":
                if len(data) >= 10:
                    salt = data[6:10]
                    logging.info(f"RX RPTACK len={len(data)} state=WAITING_FOR_SALT")
                    pw_bytes = self.password.encode('utf-8')
                    auth_hash = hashlib.sha256(salt + pw_bytes).digest()
                    rptk_pkt = b"RPTK" + self.repeater_id + auth_hash

                    self.last_tx_packet = rptk_pkt
                    self.last_tx_time = time.time()
                    self.retry_count = 0

                    self._set_auth_state("WAITING_FOR_AUTH_ACK")
                    if self.sock and self.master_addr:
                        self.sock.sendto(rptk_pkt, self.master_addr)
                    logging.info(f"TX RPTK len={len(rptk_pkt)} state=WAITING_FOR_AUTH_ACK")
                else:
                    logging.warning(f"Unexpected short RPTACK salt packet: hex={data[:16].hex()}")

            elif self.auth_state == "WAITING_FOR_AUTH_ACK":
                logging.info(f"RX RPTACK state=WAITING_FOR_AUTH_ACK")
                self._send_config()

            elif self.auth_state == "WAITING_FOR_CONFIG_ACK":
                logging.info(f"RX RPTACK state=WAITING_FOR_CONFIG_ACK CONNECTED")
                self.is_connected = True
                self.last_rx_time = time.time()
                self._set_auth_state("CONNECTED")
                if self.on_status_change:
                    self.on_status_change(True, "Connected")

            elif self.auth_state == "CONNECTED":
                logging.debug(f"RX RPTACK while CONNECTED")
                self.last_rx_time = time.time()

            else:
                logging.warning(f"Unexpected RPTACK in state {self.auth_state}: hex={data[:16].hex()}")

        elif data.startswith(b"DMRD") and len(data) >= 53:
            seq = data[4]
            src_id = int.from_bytes(data[5:8], 'big')
            dst_id = int.from_bytes(data[8:11], 'big')
            b15 = data[15]
            stream_id = int.from_bytes(data[16:20], 'big')
            is_voice = (b15 & 0x20) == 0
            self.last_rx_time = time.time()

            logging.info(f"RX DMRD len={len(data)} seq={seq} src={src_id} dst={dst_id} flags=0x{b15:02x} stream_id=0x{stream_id:08x}")

            if is_voice:
                rf_frame = data[20:53]
                try:
                    v = dmr_dec.voice(rf_frame)
                    if 'AMBE' in v:
                        ambe_data = v['AMBE'][0].tobytes() + v['AMBE'][1].tobytes() + v['AMBE'][2].tobytes()
                        if self.vocoder and ambe_data:
                            all_pcm_floats = []
                            for i in range(0, len(ambe_data), 9):
                                frame = ambe_data[i:i+9]
                                if len(frame) == 9:
                                    pcm_ints = self.vocoder.decode_frame(frame)
                                    if pcm_ints:
                                        all_pcm_floats.extend([min(1.0, max(-1.0, (x / 32768.0) * 3.0)) for x in pcm_ints])
                            if all_pcm_floats and self.on_rx_voice:
                                self.on_rx_voice(src_id, dst_id, all_pcm_floats)
                except Exception as decode_err:
                    logging.debug(f"AMBE Decode error: {decode_err}")
        else:
            logging.warning(f"Unexpected packet response from master: prefix={prefix} length={len(data)} hex={data[:16].hex()}")

    def _rx_loop(self):
        """Receive incoming UDP packets and run handle_master_packet()"""
        while self.running:
            try:
                data, addr = self.sock.recvfrom(2048)
                self.handle_master_packet(data, addr)
            except socket.timeout:
                continue
            except Exception as e:
                if self.running:
                    logging.error(f"Error in RX loop: {e}")

    def start_tx(self, tg_id, call_type=None):
        if not self.is_connected or self.tx_active: return
        self.tx_active = True

        target_tg = int(tg_id)
        if target_tg == 9990:
            effective_call_type = "private"
        else:
            effective_call_type = call_type if call_type is not None else "group"

        if getattr(self, "use_ws", False):
            if hasattr(self, "ws_loop") and self.ws_loop:
                asyncio.run_coroutine_threadsafe(
                    self._ws_send_json({"type": "tx_start", "tg": target_tg, "call_type": effective_call_type}),
                    self.ws_loop
                )
        else:
            self.encoder.dst_id = target_tg
            self.encoder.call_type = effective_call_type

            sid = self.encoder.generate_new_stream_id()
            logging.info(f"Starting new voice transmission to TG {target_tg} ({effective_call_type}) with stream ID 0x{sid:08x}")

            self.tx_seq = 0
            self.burst_idx = 0
            self.tx_queue = queue.Queue()

            self.tx_thread = threading.Thread(target=self._tx_worker_loop, daemon=True)
            self.tx_thread.start()

    def process_tx_pcm(self, pcm_floats):
        if not self.tx_active: return

        if getattr(self, "use_ws", False):
            if hasattr(self, "ws_loop") and self.ws_loop:
                raw_bytes = struct.pack(f"<{len(pcm_floats)}f", *pcm_floats)
                asyncio.run_coroutine_threadsafe(self._ws_send_bytes(raw_bytes), self.ws_loop)
        else:
            if hasattr(self, 'tx_queue'):
                for f in pcm_floats:
                    s = int(f * 0.7 * 32767.0)
                    if s > 32767: s = 32767
                    if s < -32768: s = -32768
                    self.tx_queue.put(s)

    def _tx_worker_loop(self):
        sid = self.encoder.stream_id
        logging.info(f"Starting DMR TX Worker Stream to TG {self.encoder.dst_id} ({self.encoder.call_type}) stream_id=0x{sid:08x}...")

        # 1. Voice Header (Send 2 headers)
        hdr = self.encoder.generate_voice_header()
        for _ in range(2):
            pkt = self.encoder.pack_mmdvm_dmrd(hdr, 1, self.tx_seq, repeater_id=self.repeater_id, stream_id=sid)
            assert len(pkt) == 55, f"DMRD packet length must be 55, got {len(pkt)}"
            if self.sock:
                self.sock.sendto(pkt, self.master_addr)
                logging.info(f"Outgoing DMRD [Voice Header]: seq={self.tx_seq} src={self.dmr_id} dst={self.encoder.dst_id} flags=0x{pkt[15]:02x} stream_id=0x{sid:08x} len={len(pkt)}")
            self.tx_seq = (self.tx_seq + 1) % 256
            time.sleep(0.06)

        pcm_buf = []
        while self.tx_active or not self.tx_queue.empty():
            try:
                s = self.tx_queue.get(timeout=0.04)
                pcm_buf.append(s)
            except queue.Empty:
                pass

            while len(pcm_buf) >= 480:
                ambe_frames = []
                for i in range(3):
                    chunk = pcm_buf[:160]
                    pcm_buf = pcm_buf[160:]
                    ambe = self.vocoder.encode_frame(chunk) if self.vocoder else (b"\x00"*9)
                    ambe_frames.append(ambe)

                burst = self.encoder.generate_voice_burst(ambe_frames, self.burst_idx)
                pkt = self.encoder.pack_mmdvm_dmrd(burst, 0, self.tx_seq, self.burst_idx, repeater_id=self.repeater_id, stream_id=sid)
                assert len(pkt) == 55, f"DMRD packet length must be 55, got {len(pkt)}"
                if self.sock:
                    self.sock.sendto(pkt, self.master_addr)
                    logging.info(f"Outgoing DMRD [Voice Burst]: seq={self.tx_seq} src={self.dmr_id} dst={self.encoder.dst_id} flags=0x{pkt[15]:02x} stream_id=0x{sid:08x} len={len(pkt)}")
                self.tx_seq = (self.tx_seq + 1) % 256
                self.burst_idx = (self.burst_idx + 1) % 6
                time.sleep(0.058)

        if pcm_buf:
            remainder = len(pcm_buf) % 480
            if remainder > 0:
                pcm_buf.extend([0] * (480 - remainder))
            while len(pcm_buf) >= 480:
                ambe_frames = []
                for i in range(3):
                    chunk = pcm_buf[:160]
                    pcm_buf = pcm_buf[160:]
                    ambe = self.vocoder.encode_frame(chunk) if self.vocoder else (b"\x00"*9)
                    ambe_frames.append(ambe)
                burst = self.encoder.generate_voice_burst(ambe_frames, self.burst_idx)
                pkt = self.encoder.pack_mmdvm_dmrd(burst, 0, self.tx_seq, self.burst_idx, repeater_id=self.repeater_id, stream_id=sid)
                assert len(pkt) == 55, f"DMRD packet length must be 55, got {len(pkt)}"
                if self.sock:
                    self.sock.sendto(pkt, self.master_addr)
                    logging.info(f"Outgoing DMRD [Voice Burst Flush]: seq={self.tx_seq} src={self.dmr_id} dst={self.encoder.dst_id} flags=0x{pkt[15]:02x} stream_id=0x{sid:08x} len={len(pkt)}")
                self.tx_seq = (self.tx_seq + 1) % 256
                self.burst_idx = (self.burst_idx + 1) % 6
                time.sleep(0.058)

        # 3. Voice Terminator (Send 2 terminators)
        term = self.encoder.generate_voice_terminator()
        for _ in range(2):
            pkt = self.encoder.pack_mmdvm_dmrd(term, 2, self.tx_seq, repeater_id=self.repeater_id, stream_id=sid)
            assert len(pkt) == 55, f"DMRD packet length must be 55, got {len(pkt)}"
            if self.sock:
                self.sock.sendto(pkt, self.master_addr)
                logging.info(f"Outgoing DMRD [Voice Terminator]: seq={self.tx_seq} src={self.dmr_id} dst={self.encoder.dst_id} flags=0x{pkt[15]:02x} stream_id=0x{sid:08x} len={len(pkt)}")
            self.tx_seq = (self.tx_seq + 1) % 256
            time.sleep(0.06)

        logging.info("Finished DMR TX Worker Stream.")

    def stop_tx(self):
        if not self.tx_active: return
        if getattr(self, "use_ws", False):
            if hasattr(self, "ws_loop") and self.ws_loop:
                asyncio.run_coroutine_threadsafe(self._ws_send_json({"type": "tx_stop"}), self.ws_loop)
            self.tx_active = False
        else:
            self.tx_active = False
