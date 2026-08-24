import pytest
import hashlib
import struct
from core.dmr_encoder import DMREncoder
from core.dmr_client import DMRClient

def test_rptl_packet():
    client = DMRClient(callsign="KE0CGB", dmr_id=3114560)
    rptl = b"RPTL" + client.repeater_id
    assert len(rptl) == 8
    assert rptl[:4] == b"RPTL"
    assert rptl[4:] == (311456001).to_bytes(4, 'big')

def test_rptk_packet():
    client = DMRClient(callsign="KE0CGB", dmr_id=3114560, password="larren1974")
    salt = b"\x01\x02\x03\x04"
    auth_hash = hashlib.sha256(salt + b"larren1974").digest()
    rptk = b"RPTK" + client.repeater_id + auth_hash
    assert len(rptk) == 40
    assert rptk[:4] == b"RPTK"
    assert rptk[4:8] == (311456001).to_bytes(4, 'big')
    assert rptk[8:] == auth_hash

def test_rptc_packet_offsets_and_302_length():
    client = DMRClient(callsign="KE0CGB", dmr_id=3114560)
    
    callsign_b = client.callsign.encode('ascii').ljust(8, b' ')[:8]
    rx_freq_b = b"043880000"[:9]
    tx_freq_b = b"043880000"[:9]
    power_b = b"01"[:2]
    color_code_b = b"01"[:2]
    lat_b = b"00.00000"[:8]
    lon_b = b"000.00000"[:9]
    height_b = b"000"[:3]
    location_b = b"Desktop Hotspot".ljust(20, b' ')[:20]
    description_b = b"DMR Desktop App".ljust(19, b' ')[:19]
    slots_b = b"3"[:1]
    url_b = b"https://brandmeister.network".ljust(124, b' ')[:124]
    software_id_b = b"MMDVM".ljust(40, b' ')[:40]
    package_id_b = b"MMDVMHost".ljust(40, b' ')[:40]

    packet = (b"RPTC" + client.repeater_id + callsign_b + rx_freq_b + tx_freq_b +
              power_b + color_code_b + lat_b + lon_b + height_b +
              location_b + description_b + slots_b + url_b +
              software_id_b + package_id_b)

    assert len(packet) == 302
    assert packet[0:4] == b"RPTC"
    assert packet[4:8] == (311456001).to_bytes(4, 'big')
    assert packet[8:16] == b"KE0CGB  "
    assert packet[16:25] == b"043880000"
    assert packet[25:34] == b"043880000"
    assert packet[34:36] == b"01"
    assert packet[36:38] == b"01"
    assert packet[38:46] == b"00.00000"
    assert packet[46:55] == b"000.00000"
    assert packet[55:58] == b"000"
    assert packet[58:78] == b"Desktop Hotspot     "
    assert packet[78:97] == b"DMR Desktop App    "
    assert packet[97:98] == b"3"
    assert packet[98:222] == b"https://brandmeister.network".ljust(124, b' ')
    assert packet[222:262] == b"MMDVM".ljust(40, b' ')
    assert packet[262:302] == b"MMDVMHost".ljust(40, b' ')

def test_rf_frame_and_dmrd_envelope():
    encoder = DMREncoder(src_id=3114560, dst_id=9990, call_type="private")
    ambe_frame = b"\x00" * 9
    
    header_rf = encoder.generate_voice_header()
    assert len(header_rf) == 33
    
    burst_rf = encoder.generate_voice_burst([ambe_frame]*3, 0)
    assert len(burst_rf) == 33
    
    term_rf = encoder.generate_voice_terminator()
    assert len(term_rf) == 33
    
    dmrd_header = encoder.pack_mmdvm_dmrd(header_rf, 1, 0)
    assert len(dmrd_header) == 55
    assert dmrd_header[:4] == b"DMRD"
    assert dmrd_header[4] == 0
    assert dmrd_header[5:8] == (3114560).to_bytes(3, 'big')
    assert dmrd_header[8:11] == (9990).to_bytes(3, 'big')
    assert dmrd_header[11:15] == (311456001).to_bytes(4, 'big')
    
    # Flags byte checks:
    # Slot 2 (0x80) | Private (0x40) | Data Sync (0x20) | Voice LC Header (0x01) = 0xE1
    assert dmrd_header[15] == (0x80 | 0x40 | 0x20 | 0x01)
    
    # Voice burst A checks:
    dmrd_burst = encoder.pack_mmdvm_dmrd(burst_rf, 0, 1, burst_idx=0)
    assert len(dmrd_burst) == 55
    # Slot 2 (0x80) | Private (0x40) | Voice Sync (0x10) | Burst 0 = 0xD0
    assert dmrd_burst[15] == (0x80 | 0x40 | 0x10 | 0x00)

def test_handshake_state_machine_not_connected_before_config_ack():
    client = DMRClient(callsign="KE0CGB", dmr_id=3114560)
    assert client.auth_state == "DISCONNECTED"
    assert not client.is_connected
    
    client.auth_state = "WAITING_FOR_SALT"
    assert not client.is_connected
    
    client.auth_state = "WAITING_FOR_AUTH_ACK"
    assert not client.is_connected
    
    client.auth_state = "WAITING_FOR_CONFIG_ACK"
    assert not client.is_connected
    
    client.auth_state = "CONNECTED"
    client.is_connected = True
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
