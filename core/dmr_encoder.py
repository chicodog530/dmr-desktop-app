import random
import struct

class DMREncoder:
    def __init__(self, src_id=3114560, dst_id=9990, call_type="private"):
        self.src_id = int(src_id)
        self.dst_id = int(dst_id)
        self.call_type = call_type  # "group" or "private"
        self.stream_id = random.randint(1, 0xfffffffe)
        self.random = random.Random()
        
    def generate_voice_header(self, tg_id=None, call_type=None):
        if tg_id is not None: self.dst_id = int(tg_id)
        if call_type is not None: self.call_type = call_type
        
        frame = bytearray(33)
        frame[0] = 0x20  # Voice Header LC
        frame[1] = 0x00 if self.call_type == "group" else 0x03
        
        dst_bytes = self.dst_id.to_bytes(3, 'big')
        src_bytes = self.src_id.to_bytes(3, 'big')
        
        frame[2:5] = dst_bytes
        frame[5:8] = src_bytes
        
        # Embedded LC Sync pattern
        sync_pattern = bytes([0x75, 0x5F, 0xD7, 0xDF, 0x75, 0xF7])
        frame[13:19] = sync_pattern
        return bytes(frame)

    def generate_voice_terminator(self):
        frame = bytearray(33)
        frame[0] = 0x28  # Voice Terminator LC
        frame[1] = 0x00 if self.call_type == "group" else 0x03
        
        dst_bytes = self.dst_id.to_bytes(3, 'big')
        src_bytes = self.src_id.to_bytes(3, 'big')
        
        frame[2:5] = dst_bytes
        frame[5:8] = src_bytes
        
        sync_pattern = bytes([0x75, 0x5F, 0xD7, 0xDF, 0x75, 0xF7])
        frame[13:19] = sync_pattern
        return bytes(frame)

    def generate_voice_burst(self, ambe_frames_3x9bytes, burst_idx):
        if len(ambe_frames_3x9bytes) != 3:
            raise ValueError("Must supply exactly 3 AMBE frames (9 bytes each)")
            
        frame = bytearray(33)
        # Pack 3x9 = 27 bytes of AMBE into 33-byte DMR RF burst frame
        raw_ambe = ambe_frames_3x9bytes[0] + ambe_frames_3x9bytes[1] + ambe_frames_3x9bytes[2]
        
        frame[0:13] = raw_ambe[0:13]
        
        # Center field: Burst A gets Sync, Bursts B-F get Embedded LC
        if burst_idx == 0:
            frame[13:19] = bytes([0x75, 0x5F, 0xD7, 0xDF, 0x75, 0xF7])
        else:
            frame[13:19] = bytes([0x10, 0x00, 0x00, 0x00, 0x00, 0x00])
            
        frame[19:33] = raw_ambe[13:27]
        return bytes(frame)

    def pack_mmdvm_dmrd(self, rf_frame_33bytes, frame_type, seq_no, burst_idx=0, repeater_id=None):
        if repeater_id is None:
            if self.src_id < 100000000:
                repeater_id = (self.src_id * 100 + 1).to_bytes(4, 'big')
            else:
                repeater_id = self.src_id.to_bytes(4, 'big')
                
        header = bytearray(20)
        header[0:4] = b"DMRD"
        header[4] = seq_no & 0xFF
        header[5:8] = self.src_id.to_bytes(3, 'big')
        header[8:11] = self.dst_id.to_bytes(3, 'big')
        header[11:15] = repeater_id
        
        # MMDVM Homebrew Byte 15 flag calculation (Slot 2 = 0x80)
        byte_15 = 0x80
        if self.call_type == "private":
            byte_15 |= 0x40
            
        if frame_type == 1: # Voice Header
            self.stream_id = self.random.randint(1, 0xfffffffe)
            byte_15 |= (0x20 | 1) # HBPF_DATA_SYNC + Voice Header
        elif frame_type == 2: # Terminator
            byte_15 |= (0x20 | 2) # HBPF_DATA_SYNC + Terminator
        else: # Voice Bursts A-F
            if burst_idx == 0:
                byte_15 |= 0x10  # HBPF_VOICE_SYNC (Burst A only)
            # Bursts B-F: HBPF_VOICE (0x00)
            byte_15 |= (burst_idx & 0x0F)
            
        header[15] = byte_15
        header[16:20] = self.stream_id.to_bytes(4, 'big')
        
        return bytes(header) + rf_frame_33bytes
