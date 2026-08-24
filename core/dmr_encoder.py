import random
import struct
from bitarray import bitarray
import dmr_utils3.bptc as bptc
import dmr_utils3.golay as golay
import dmr_utils3.qr as qr

# Standard ETSI TS 102 361-1 Mobile Station Sync Patterns for Hotspot Transmission
MS_VOICE_SYNC = bitarray('011111010111110101011101010101010111110111110101')
MS_DATA_SYNC  = bitarray('110101011101011111110111111111010101110101110111')

class DMREncoder:
    def __init__(self, color_code=1, src_id=1234567, dst_id=9990, call_type="private"):
        self.color_code = color_code
        self.src_id = src_id
        self.dst_id = dst_id
        self.call_type = call_type
        self.stream_id = random.randint(1, 0xfffffffe)
        self.random = random

    def generate_new_stream_id(self):
        """Generate a new nonzero 32-bit stream ID for a new transmission stream"""
        self.stream_id = self.random.randint(1, 0xfffffffe)
        return self.stream_id

    def _get_slot_type_bits(self, data_type):
        val = (self.color_code << 4) | data_type
        g20 = golay.encode_2087(chr(val))
        bits = bitarray(f"{g20:020b}")
        return bits

    def _create_lc(self, is_terminator=False):
        dst_bytes = self.dst_id.to_bytes(3, 'big')
        src_bytes = self.src_id.to_bytes(3, 'big')
        byte0 = 0x03 if self.call_type == "private" else 0x00
        byte1 = 0x00  # FID Standard
        lc = bytearray([byte0, byte1, 0x00]) + dst_bytes + src_bytes
        return bytes(lc)

    def generate_voice_header(self):
        """Generates the 33-byte RF Voice Header packet"""
        lc = self._create_lc()
        full_lc = bptc.encode_header_lc(lc)
        slot_type = self._get_slot_type_bits(1)  # 1 = Voice LC Header
        
        frame = bitarray(endian='big')
        frame.extend(full_lc[:98])
        frame.extend(slot_type[:10])
        frame.extend(MS_DATA_SYNC)
        frame.extend(slot_type[10:])
        frame.extend(full_lc[98:])
        
        rf_frame = frame.tobytes()
        assert len(rf_frame) == 33, f"RF frame length must be 33, got {len(rf_frame)}"
        return rf_frame

    def generate_voice_terminator(self):
        """Generates the 33-byte RF Voice Terminator packet"""
        lc = self._create_lc(is_terminator=True)
        term_lc = bptc.encode_terminator_lc(lc)
        slot_type = self._get_slot_type_bits(2)  # 2 = Terminator with LC
        
        frame = bitarray(endian='big')
        frame.extend(term_lc[:98])
        frame.extend(slot_type[:10])
        frame.extend(MS_DATA_SYNC)
        frame.extend(slot_type[10:])
        frame.extend(term_lc[98:])
        
        rf_frame = frame.tobytes()
        assert len(rf_frame) == 33, f"RF frame length must be 33, got {len(rf_frame)}"
        return rf_frame

    def generate_voice_burst(self, ambe_frames, sequence_number):
        """Generates a 33-byte RF Voice Burst (A-F) given 3 AMBE frames (27 bytes)"""
        frame = bitarray(endian='big')
        
        a0 = bitarray(endian='big'); a0.frombytes(ambe_frames[0])
        a1 = bitarray(endian='big'); a1.frombytes(ambe_frames[1])
        a2 = bitarray(endian='big'); a2.frombytes(ambe_frames[2])
        
        frame.extend(a0)
        frame.extend(a1[:36])
        
        if sequence_number == 0:
            # Burst A ONLY uses Voice SYNC
            frame.extend(MS_VOICE_SYNC)
        else:
            # Bursts B, C, D, E, F use Embedded Signaling
            lc = self._create_lc()
            emb_lc_ints = bptc.encode_emblc(lc)
            emb_idx = sequence_number if sequence_number in (1, 2, 3, 4) else 4
            emb_int = emb_lc_ints[emb_idx]
            
            lcss_map = {1: 1, 2: 3, 3: 3, 4: 2, 5: 0}  # B=1, C=3, D=3, E=2, F=0 (Null LCSS)
            lcss = lcss_map.get(sequence_number, 0)
            pi = 0
            b0 = (self.color_code << 4) | (pi << 3) | (lcss << 1)
            emb = qr.encode(bytearray([b0, 0]))
            
            center_bits = bitarray(endian='big')
            center_bits.frombytes(bytes([emb[0]]))
            center_bits.extend(emb_int)
            end_bits = bitarray(endian='big')
            end_bits.frombytes(bytes([emb[1]]))
            center_bits.extend(end_bits)
            
            frame.extend(center_bits)
            
        frame.extend(a1[36:])
        frame.extend(a2)
        
        rf_frame = frame.tobytes()
        assert len(rf_frame) == 33, f"RF frame length must be 33, got {len(rf_frame)}"
        return rf_frame

    def pack_mmdvm_dmrd(self, rf_frame, frame_type, sequence, burst_idx=0, repeater_id=None, stream_id=None):
        """Wraps a 33-byte RF frame in a 55-byte Homebrew MMDVM DMRD packet"""
        assert len(rf_frame) == 33, f"RF frame payload must be exactly 33 bytes, got {len(rf_frame)}"
        
        header = b"DMRD"
        header += bytes([sequence & 0xFF])
        
        src_3 = self.src_id.to_bytes(3, 'big')
        dst_3 = self.dst_id.to_bytes(3, 'big')
        
        if repeater_id is None:
            if self.src_id < 100000000:
                repeater_id = (self.src_id * 100 + 1).to_bytes(4, 'big')
            else:
                repeater_id = self.src_id.to_bytes(4, 'big')
            
        # Byte 15 Calculation (Slot 2 = 0x80)
        byte_15 = 0x80
        
        if self.call_type == "private":
            byte_15 |= 0x40
            
        if frame_type == 1:  # Voice Header
            byte_15 |= (0x20 | 1)  # HBPF_DATA_SYNC + DT_VOICE_LC_HEADER
        elif frame_type == 2:  # Terminator
            byte_15 |= (0x20 | 2)  # HBPF_DATA_SYNC + DT_TERMINATOR_WITH_LC
        else:  # Voice Bursts (A-F)
            if burst_idx == 0:
                byte_15 |= 0x10  # HBPF_VOICE_SYNC (Burst A only)
            byte_15 |= (burst_idx & 0x0F)
                
        sid = stream_id if stream_id is not None else self.stream_id
        stream_bytes = (sid & 0xFFFFFFFF).to_bytes(4, 'big')
        
        header += src_3
        header += dst_3
        header += repeater_id
        header += bytes([byte_15])
        header += stream_bytes
        
        ber_rssi = bytes([0x00, 0x00])
        packet = header + rf_frame + ber_rssi
        assert len(packet) == 55, f"DMRD packet must be exactly 55 bytes, got {len(packet)}"
        return packet
