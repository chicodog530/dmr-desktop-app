import pytest
import hashlib
import struct
from core.dmr_encoder import DMREncoder
from core.dmr_client import DMRClient

class MockUDPSocket:
    def __init__(self):
        self.sent_packets = []

    def sendto(self, data, addr):
        self.sent_packets.append((data, addr))

    def getsockname(self):
        return ("127.0.0.1", 12345)

def test_rptl_packet():
    client = DMRClient(callsign="KE0CGB", dmr_id=3114560)
    rptl = b"RPTL" + client.repeater_id
    assert len(rptl) == 8
    assert rptl[:4] == b"RPTL"
    assert rptl[4:] == (311456001).to_bytes(4, 'big')

def test_rptping_keepalive_packet():
    client = DMRClient(callsign="KE0CGB", dmr_id=3114560)
    ping = b"RPTPING" + client.repeater_id
    assert len(ping) == 11
    assert ping[:7] == b"RPTPING"
    assert ping[7:11] == client.repeater_id

def test_rptk_packet():
    test_password = "unit-test-password"
    client = DMRClient(callsign="KE0CGB", dmr_id=3114560, password=test_password)
    salt = b"\x01\x02\x03\x04"
    auth_hash = hashlib.sha256(salt + test_password.encode('utf-8')).digest()
    rptk = b"RPTK" + client.repeater_id + auth_hash
    assert len(rptk) == 40
    assert rptk[:4] == b"RPTK"
    assert rptk[4:8] == (311456001).to_bytes(4, 'big')
    assert rptk[8:] == auth_hash

def test_production_build_rptc_packet_offsets_and_302_length():
    client = DMRClient(callsign="KE0CGB", dmr_id=3114560)
    packet = client.build_rptc_packet()

    assert len(packet) == 302
    assert packet[0:4] == b"RPTC"
    assert packet[4:8] == (311456001).to_bytes(4, 'big')
    assert packet[8:16] == b"KE0CGB  "
    assert packet[16:25] == b"438800000"
    assert packet[25:34] == b"438800000"
    assert packet[34:36] == b"01"
    assert packet[36:38] == b"01"
    assert packet[38:46] == b"00.00000"
    assert packet[46:55] == b"000.00000"
    assert packet[55:58] == b"000"
    assert packet[58:78] == b"Desktop Hotspot     "
    assert packet[78:97] == b"DMR Desktop App    "
    assert packet[97:98] == b"4"  # ASCII "4" = Simplex Hotspot capability
    assert packet[98:222] == b"https://brandmeister.network".ljust(124, b' ')
    assert packet[222:262] == b"MMDVM".ljust(40, b' ')
    assert packet[262:302] == b"MMDVMHost".ljust(40, b' ')

def test_rf_frame_and_dmrd_envelope():
    encoder = DMREncoder(src_id=3114560, dst_id=9990, call_type="private")
    ambe_frame = b"\x00" * 9

    header_rf = encoder.generate_voice_header()
    assert len(header_rf) == 33

    burst_rf0 = encoder.generate_voice_burst([ambe_frame]*3, 0)
    assert len(burst_rf0) == 33

    burst_rf5 = encoder.generate_voice_burst([ambe_frame]*3, 5)
    assert len(burst_rf5) == 33

    term_rf = encoder.generate_voice_terminator()
    assert len(term_rf) == 33

    dmrd_header = encoder.pack_mmdvm_dmrd(header_rf, 1, 0)
    assert len(dmrd_header) == 55
    assert dmrd_header[:4] == b"DMRD"
    assert dmrd_header[4] == 0
    assert dmrd_header[5:8] == (3114560).to_bytes(3, 'big')
    assert dmrd_header[8:11] == (9990).to_bytes(3, 'big')
    assert dmrd_header[11:15] == (311456001).to_bytes(4, 'big')
    assert dmrd_header[15] == (0x80 | 0x40 | 0x20 | 0x01)

    # Burst 0 (A) contains HBPF_VOICE_SYNC (0x10)
    dmrd_burst0 = encoder.pack_mmdvm_dmrd(burst_rf0, 0, 1, burst_idx=0)
    assert len(dmrd_burst0) == 55
    assert dmrd_burst0[15] == (0x80 | 0x40 | 0x10 | 0x00)

    # Burst 5 (F) does NOT contain HBPF_VOICE_SYNC
    dmrd_burst5 = encoder.pack_mmdvm_dmrd(burst_rf5, 0, 6, burst_idx=5)
    assert len(dmrd_burst5) == 55
    assert dmrd_burst5[15] == (0x80 | 0x40 | 0x05)

def test_full_handshake_with_mock_socket_outgoing_bytes():
    test_password = "unit-test-password"
    client = DMRClient(callsign="KE0CGB", dmr_id=3114560, password=test_password)
    client.master_addr = ("74.91.114.19", 62031)

    mock_sock = MockUDPSocket()
    client.sock = mock_sock

    assert client.auth_state == "DISCONNECTED"
    assert not client.is_connected

    # Step 1: Send RPTL
    client._send_login()
    assert client.auth_state == "WAITING_FOR_SALT"
    assert not client.is_connected
    assert len(mock_sock.sent_packets) == 1

    rptl_sent, addr1 = mock_sock.sent_packets[0]
    assert rptl_sent == b"RPTL" + client.repeater_id
    assert len(rptl_sent) == 8

    # Step 2: Feed exact Master RPTACK salt challenge (b"RPTACK" + 4-byte salt = 10 bytes)
    salt = b"\x10\x20\x30\x40"
    salt_challenge = b"RPTACK" + salt
    assert len(salt_challenge) == 10

    client.handle_master_packet(salt_challenge, client.master_addr)
    assert client.auth_state == "WAITING_FOR_AUTH_ACK"
    assert not client.is_connected
    assert len(mock_sock.sent_packets) == 2

    rptk_sent, addr2 = mock_sock.sent_packets[1]
    assert len(rptk_sent) == 40
    assert rptk_sent[:4] == b"RPTK"
    assert rptk_sent[4:8] == client.repeater_id
    expected_hash = hashlib.sha256(salt + test_password.encode('utf-8')).digest()
    assert rptk_sent[8:] == expected_hash

    # Step 3: Feed Master Password RPTACK (b"RPTACK" + repeater_id = 10 bytes)
    auth_ack = b"RPTACK" + client.repeater_id
    client.handle_master_packet(auth_ack, client.master_addr)
    assert client.auth_state == "WAITING_FOR_CONFIG_ACK"
    assert not client.is_connected
    assert len(mock_sock.sent_packets) == 3

    rptc_sent, addr3 = mock_sock.sent_packets[2]
    assert len(rptc_sent) == 302
    assert rptc_sent[:4] == b"RPTC"
    assert rptc_sent[4:8] == client.repeater_id
    assert rptc_sent[97:98] == b"4"  # ASCII 4

    # Step 4: Feed Master Config RPTACK -> State becomes CONNECTED
    config_ack = b"RPTACK" + client.repeater_id
    client.handle_master_packet(config_ack, client.master_addr)
    assert client.auth_state == "CONNECTED"
    assert client.is_connected

def test_stream_id_retention_across_transmission():
    encoder = DMREncoder(src_id=3114560, dst_id=9990, call_type="private")
    sid1 = encoder.generate_new_stream_id()
    assert sid1 != 0

    header_rf = encoder.generate_voice_header()
    burst_rf = encoder.generate_voice_burst([b"\x00"*9]*3, 0)
    term_rf = encoder.generate_voice_terminator()

    p1 = encoder.pack_mmdvm_dmrd(header_rf, 1, 0, stream_id=sid1)
    p2 = encoder.pack_mmdvm_dmrd(burst_rf, 0, 1, burst_idx=0, stream_id=sid1)
    p3 = encoder.pack_mmdvm_dmrd(term_rf, 2, 2, stream_id=sid1)

    assert p1[16:20] == sid1.to_bytes(4, 'big')
    assert p2[16:20] == sid1.to_bytes(4, 'big')
    assert p3[16:20] == sid1.to_bytes(4, 'big')

    sid2 = encoder.generate_new_stream_id()
    assert sid2 != sid1
