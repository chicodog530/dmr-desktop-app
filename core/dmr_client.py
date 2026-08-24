import socket
import threading
import time
import logging
import struct
from .dmr_encoder import DMREncoder

class DMRClient:
    def __init__(self, callsign="KE0CGB", dmr_id=3114560, master_host="3102.master.brandmeister.network", master_port=62031, password="", vocoder=None, on_rx_voice=None, on_status_change=None):
        self.callsign = callsign.upper()
        self.dmr_id = int(dmr_id)
        
        # Virtual Hotspot ID: <dmr_id>01 (e.g. 3114560 -> 311456001)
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
        self.is_connected = False
        self.running = False
        
        self.thread_rx = None
        self.thread_ping = None
        
        self.encoder = DMREncoder(src_id=self.dmr_id, dst_id=9990, call_type="private")
        
        self.tx_active = False
        self.tx_seq = 0
        self.burst_idx = 0
        self.tx_pcm_buffer = []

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

    def connect(self):
        if self.running:
            self.disconnect()
            time.sleep(0.2)
        self.running = True
        
        try:
            ip = socket.gethostbyname(self.master_host)
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            self.sock.bind(("0.0.0.0", 0))
            self.sock.settimeout(2.0)
            self.master_addr = (ip, self.master_port)
            logging.info(f"UDP Socket initialized and bound on port {self.sock.getsockname()[1]}")
        except Exception as e:
            logging.error(f"DNS lookup or socket bind failed for {self.master_host}: {e}")
            if self.on_status_change: self.on_status_change(False, f"Socket Error: {e}")
            self.running = False
            return

        # Start background receiver first so it is listening before login is sent
        self.thread_rx = threading.Thread(target=self._rx_loop, daemon=True)
        self.thread_rx.start()
        
        self.thread_ping = threading.Thread(target=self._ping_loop, daemon=True)
        self.thread_ping.start()
        
        self._send_login()

    def disconnect(self):
        self.running = False
        self.is_connected = False
        if self.sock:
            try: self.sock.close()
            except: pass
            self.sock = None
        if self.on_status_change: self.on_status_change(False, "Disconnected")

    def _send_login(self):
        """Send 8-byte Homebrew RPTL login request"""
        if not self.sock: return
        try:
            # Exact 8-byte RPTL: b"RPTL" + repeater_id (4 bytes)
            rptl_pkt = b"RPTL" + self.repeater_id
            self.sock.sendto(rptl_pkt, self.master_addr)
            logging.info(f"Sent 8-byte RPTL Login to {self.master_addr} (Repeater ID: {self.repeater_id.hex()})")
        except Exception as e:
            logging.error(f"Failed to send RPTL login: {e}")

    def _ping_loop(self):
        """Send RPTK keepalive ping every 10 seconds or retry login if disconnected"""
        while self.running:
            time.sleep(10)
            if self.sock and self.running:
                try:
                    if self.is_connected:
                        # 8-byte keepalive ping: b"RPTP" + repeater_id
                        ping_pkt = b"RPTP" + self.repeater_id
                        self.sock.sendto(ping_pkt, self.master_addr)
                    else:
                        # Retry login if disconnected
                        self._send_login()
                except Exception as e:
                    logging.debug(f"Ping/Login retry error: {e}")

    def _rx_loop(self):
        """Receive incoming UDP packets from BrandMeister Master"""
        import dmr_utils3.decode as dmr_dec
        import hashlib
        
        while self.running:
            try:
                data, addr = self.sock.recvfrom(2048)
                if not data or len(data) < 4: continue
                
                if data.startswith(b"RPTACK") or data.startswith(b"MSTA") or data.startswith(b"RPTA"):
                    if self.repeater_id in data or self.is_connected:
                        # Login confirmed!
                        if not self.is_connected:
                            self.is_connected = True
                            logging.info("BrandMeister Login ACKED! Connected.")
                            if self.on_status_change: self.on_status_change(True, "Connected")
                    elif len(data) >= 10:
                        # Salt challenge received from BrandMeister: b"RPTACK" (6 bytes) + salt (4 bytes)
                        salt = data[6:10]
                        logging.info(f"Received BrandMeister Auth Salt: {salt.hex()}")
                        
                        # Compute SHA256(salt + password)
                        pw_bytes = self.password.encode('utf-8')
                        auth_hash = hashlib.sha256(salt + pw_bytes).digest()
                        
                        # Send 40-byte RPTK auth packet: b"RPTK" + repeater_id + auth_hash
                        rptk_pkt = b"RPTK" + self.repeater_id + auth_hash
                        self.sock.sendto(rptk_pkt, self.master_addr)
                        logging.info("Sent 40-byte RPTK Authentication Hash to BrandMeister.")
                            
                elif data.startswith(b"RPTNAK") or data.startswith(b"MSTN"):
                    logging.warning("BrandMeister NAK received! Incorrect Hotspot Password or DMR ID.")
                    self.is_connected = False
                    if self.on_status_change: self.on_status_change(False, "Auth Failed / Master NAK")
                elif data.startswith(b"DMRD") and len(data) >= 53:
                    # Voice Packet
                    b15 = data[15]
                    is_voice = (b15 & 0x20) == 0  # Voice burst when Data Sync (0x20) is clear
                    if is_voice:
                        src_id = int.from_bytes(data[5:8], 'big')
                        dst_id = int.from_bytes(data[8:11], 'big')
                        
                        rf_frame = data[20:53]
                        v = dmr_dec.voice(rf_frame)
                        ambe_data = v['AMBE'][0].tobytes() + v['AMBE'][1].tobytes() + v['AMBE'][2].tobytes()
                        
                        if self.vocoder and ambe_data:
                            all_pcm_floats = []
                            for i in range(0, len(ambe_data), 9):
                                frame = ambe_data[i:i+9]
                                if len(frame) == 9:
                                    pcm_ints = self.vocoder.decode_frame(frame)
                                    if pcm_ints:
                                        # 3.0x gain with clamping
                                        all_pcm_floats.extend([min(1.0, max(-1.0, (x / 32768.0) * 3.0)) for x in pcm_ints])
                            if all_pcm_floats and self.on_rx_voice:
                                self.on_rx_voice(src_id, dst_id, all_pcm_floats)
            except socket.timeout:
                continue
            except Exception as e:
                if self.running:
                    logging.error(f"Error in RX loop: {e}")

    def start_tx(self, tg_id, call_type="group"):
        if not self.is_connected: return
        self.encoder.dst_id = int(tg_id)
        self.encoder.call_type = call_type
        self.tx_active = True
        self.tx_seq = 0
        self.burst_idx = 0
        self.tx_pcm_buffer.clear()
        
        # Send Voice Header
        hdr = self.encoder.generate_voice_header()
        pkt = self.encoder.pack_mmdvm_dmrd(hdr, 1, self.tx_seq, repeater_id=self.repeater_id)
        self.sock.sendto(pkt, self.master_addr)
        self.tx_seq = (self.tx_seq + 1) % 256

    def process_tx_pcm(self, pcm_floats):
        """Process mic Float32 PCM samples for TX"""
        if not self.tx_active or not self.vocoder: return
        
        # Convert to int16 with 0.7x headroom
        for f in pcm_floats:
            s = int(f * 0.7 * 32767.0)
            if s > 32767: s = 32767
            if s < -32768: s = -32768
            self.tx_pcm_buffer.append(s)

        while len(self.tx_pcm_buffer) >= 480:
            ambe_frames = []
            for i in range(3):
                chunk = self.tx_pcm_buffer[:160]
                self.tx_pcm_buffer = self.tx_pcm_buffer[160:]
                ambe = self.vocoder.encode_frame(chunk)
                ambe_frames.append(ambe)

            burst = self.encoder.generate_voice_burst(ambe_frames, self.burst_idx)
            pkt = self.encoder.pack_mmdvm_dmrd(burst, 0, self.tx_seq, self.burst_idx, repeater_id=self.repeater_id)
            if self.sock:
                self.sock.sendto(pkt, self.master_addr)
            self.tx_seq = (self.tx_seq + 1) % 256
            self.burst_idx = (self.burst_idx + 1) % 6

    def stop_tx(self):
        if not self.tx_active: return
        
        # Flush remaining PCM
        if self.tx_pcm_buffer and self.vocoder:
            remainder = len(self.tx_pcm_buffer) % 480
            if remainder > 0:
                self.tx_pcm_buffer.extend([0] * (480 - remainder))
            while len(self.tx_pcm_buffer) >= 480:
                ambe_frames = []
                for i in range(3):
                    chunk = self.tx_pcm_buffer[:160]
                    self.tx_pcm_buffer = self.tx_pcm_buffer[160:]
                    ambe = self.vocoder.encode_frame(chunk)
                    ambe_frames.append(ambe)
                burst = self.encoder.generate_voice_burst(ambe_frames, self.burst_idx)
                pkt = self.encoder.pack_mmdvm_dmrd(burst, 0, self.tx_seq, self.burst_idx, repeater_id=self.repeater_id)
                if self.sock:
                    self.sock.sendto(pkt, self.master_addr)
                self.tx_seq = (self.tx_seq + 1) % 256
                self.burst_idx = (self.burst_idx + 1) % 6

        # Send Voice Terminator
        term = self.encoder.generate_voice_terminator()
        pkt = self.encoder.pack_mmdvm_dmrd(term, 2, self.tx_seq, repeater_id=self.repeater_id)
        if self.sock:
            self.sock.sendto(pkt, self.master_addr)
        self.tx_seq = (self.tx_seq + 1) % 256
        self.tx_active = False
