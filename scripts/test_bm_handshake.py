import os
import sys
import socket
import hashlib
import time
import logging

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")

def run_diagnostic():
    server = os.getenv("DMR_SERVER", "3103.master.brandmeister.network")
    port = int(os.getenv("DMR_PORT", "62031"))
    dmr_id = int(os.getenv("DMR_ID", "3114560"))
    callsign = os.getenv("DMR_CALLSIGN", "KE0CGB").upper()
    password = os.getenv("DMR_PASSWORD", "larren1974")

    if dmr_id < 100000000:
        repeater_id = (dmr_id * 100 + 1).to_bytes(4, 'big')
    else:
        repeater_id = dmr_id.to_bytes(4, 'big')

    logging.info(f"Resolving master server: {server}:{port}...")
    try:
        master_ip = socket.gethostbyname(server)
        master_addr = (master_ip, port)
    except Exception as e:
        logging.error(f"DNS Resolution failed for {server}: {e}")
        return 1

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(2.5)

    try:
        # Step 1: Send RPTL
        rptl_pkt = b"RPTL" + repeater_id
        logging.info(f"TX RPTL len={len(rptl_pkt)} target={master_addr}")
        sock.sendto(rptl_pkt, master_addr)

        data, addr = sock.recvfrom(2048)
        if addr != master_addr:
            logging.error(f"Received response from unexpected address: {addr}")
            return 1

        prefix = data[:4]
        logging.info(f"RX prefix={prefix} len={len(data)} state=WAITING_FOR_SALT")

        if data.startswith(b"MSTNAK") or data.startswith(b"RPTNAK"):
            logging.error(f"RX MSTNAK state=WAITING_FOR_SALT hex={data[:16].hex()}")
            return 1
        if not data.startswith(b"RPTACK") or len(data) < 10:
            logging.error(f"Unexpected response to RPTL: hex={data[:16].hex()}")
            return 1

        salt = data[6:10]
        logging.info("Salt challenge received successfully.")

        # Step 2: Send RPTK
        auth_hash = hashlib.sha256(salt + password.encode('utf-8')).digest()
        rptk_pkt = b"RPTK" + repeater_id + auth_hash
        logging.info(f"TX RPTK len={len(rptk_pkt)} state=WAITING_FOR_AUTH_ACK")
        sock.sendto(rptk_pkt, master_addr)

        data, addr = sock.recvfrom(2048)
        if addr != master_addr:
            logging.error(f"Received response from unexpected address: {addr}")
            return 1

        prefix = data[:4]
        logging.info(f"RX prefix={prefix} len={len(data)} state=WAITING_FOR_AUTH_ACK")

        if data.startswith(b"MSTNAK") or data.startswith(b"RPTNAK"):
            logging.error(f"RX MSTNAK state=WAITING_FOR_AUTH_ACK (Authentication Rejected)")
            return 1
        if not data.startswith(b"RPTACK"):
            logging.error(f"Unexpected response to RPTK: hex={data[:16].hex()}")
            return 1

        logging.info("Authentication ACK received.")

        # Step 3: Send 302-byte ASCII RPTC
        callsign_b = callsign.encode('ascii', errors='ignore').ljust(8, b' ')[:8]
        rx_freq_b = f"{438800000:09d}".encode('ascii')[:9]
        tx_freq_b = f"{438800000:09d}".encode('ascii')[:9]
        power_b = f"{1:02d}".encode('ascii')[:2]
        color_code_b = f"{1:02d}".encode('ascii')[:2]
        lat_b = b"00.00000"[:8]
        lon_b = b"000.00000"[:9]
        height_b = f"{0:03d}".encode('ascii')[:3]
        location_b = b"Desktop Hotspot".ljust(20, b' ')[:20]
        description_b = b"DMR Desktop App".ljust(19, b' ')[:19]
        slots_b = b"4"[:1]
        url_b = b"https://brandmeister.network".ljust(124, b' ')[:124]
        software_id_b = b"MMDVM".ljust(40, b' ')[:40]
        package_id_b = b"MMDVMHost".ljust(40, b' ')[:40]

        rptc_pkt = (b"RPTC" + repeater_id + callsign_b + rx_freq_b + tx_freq_b +
                    power_b + color_code_b + lat_b + lon_b + height_b +
                    location_b + description_b + slots_b + url_b +
                    software_id_b + package_id_b)
        assert len(rptc_pkt) == 302

        logging.info(f"TX RPTC len={len(rptc_pkt)} state=WAITING_FOR_CONFIG_ACK")
        sock.sendto(rptc_pkt, master_addr)

        data, addr = sock.recvfrom(2048)
        if addr != master_addr:
            logging.error(f"Received response from unexpected address: {addr}")
            return 1

        prefix = data[:4]
        logging.info(f"RX prefix={prefix} len={len(data)} state=WAITING_FOR_CONFIG_ACK")

        if data.startswith(b"MSTNAK") or data.startswith(b"RPTNAK"):
            logging.error(f"RX MSTNAK state=WAITING_FOR_CONFIG_ACK (Configuration Rejected)")
            return 1
        if not data.startswith(b"RPTACK"):
            logging.error(f"Unexpected response to RPTC: hex={data[:16].hex()}")
            return 1

        logging.info("Configuration ACK received. State -> CONNECTED")

        # Step 4: Keepalive Loop (Wait for at least 2 MSTPONG responses)
        pongs_received = 0
        start_time = time.time()
        ping_pkt = b"RPTPING" + repeater_id
        assert len(ping_pkt) == 11

        while pongs_received < 2 and (time.time() - start_time < 20.0):
            logging.info(f"TX RPTPING len={len(ping_pkt)}")
            sock.sendto(ping_pkt, master_addr)

            try:
                data, addr = sock.recvfrom(2048)
                if addr == master_addr:
                    prefix = data[:7]
                    logging.info(f"RX prefix={prefix} len={len(data)}")
                    if data.startswith(b"MSTPONG") or data.startswith(b"RPTPONG"):
                        pongs_received += 1
                        logging.info(f"MSTPONG keepalive #{pongs_received} received successfully!")
                    elif data.startswith(b"MSTCL") or data.startswith(b"RPTCL"):
                        logging.error(f"RX MSTCL (Master Closed Connection)")
                        return 1
                    elif data.startswith(b"MSTNAK") or data.startswith(b"RPTNAK"):
                        logging.error(f"RX MSTNAK (Master NAK)")
                        return 1
            except socket.timeout:
                logging.warning("Ping response timeout, retrying...")

            time.sleep(4.0)

        if pongs_received >= 2:
            logging.info("Diagnostic SUCCESS: RPTC registration and repeated MSTPONG keepalives confirmed!")
            return 0
        else:
            logging.error("Diagnostic FAILED: Did not receive 2 MSTPONG keepalives within timeout.")
            return 1
    except Exception as e:
        logging.error(f"Diagnostic exception: {e}")
        return 1
    finally:
        sock.close()

if __name__ == "__main__":
    sys.exit(run_diagnostic())
