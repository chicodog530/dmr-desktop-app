import ctypes
import os
import logging
import platform
from typing import List

class Vocoder:
    def __init__(self, lib_path=None):
        if lib_path is None:
            base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            if platform.system() == "Windows":
                lib_path = os.path.join(base_dir, "lib", "vocoder.dll")
                if not os.path.exists(lib_path):
                    lib_path = os.path.join(base_dir, "lib", "vocoder", "vocoder.dll")
            else:
                lib_path = os.path.join(base_dir, "lib", "vocoder.so")
                if not os.path.exists(lib_path):
                    lib_path = os.path.join(base_dir, "lib", "vocoder", "vocoder.so")
                    
        self.lib = None
        self.obj = None
        
        if os.path.exists(lib_path):
            try:
                self.lib = ctypes.CDLL(lib_path)
                self.lib.create.restype = ctypes.c_void_p
                self.lib.destroy.argtypes = [ctypes.c_void_p]
                self.lib.encode_2450x1150_c.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int16), ctypes.POINTER(ctypes.c_uint8)]
                self.lib.decode_2450x1150_c.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_int16), ctypes.POINTER(ctypes.c_uint8)]
                self.obj = self.lib.create()
                logging.info(f"Loaded native C++ vocoder library: {lib_path}")
            except Exception as e:
                logging.warning(f"Could not load native vocoder library {lib_path}: {e}")

    def __del__(self):
        if self.lib and self.obj:
            try: self.lib.destroy(self.obj)
            except: pass

    def reset(self):
        if self.lib and self.obj:
            try: self.lib.destroy(self.obj)
            except: pass
            self.obj = self.lib.create()

    def encode_frame(self, pcm_samples: List[int]) -> bytes:
        if len(pcm_samples) != 160:
            raise ValueError(f"AMBE encoding requires exactly 160 samples, got {len(pcm_samples)}")
            
        if self.lib and self.obj:
            PcmArray = ctypes.c_int16 * 160
            pcm_in = PcmArray(*pcm_samples)
            CodecArray = ctypes.c_uint8 * 9
            codec_out = CodecArray()
            self.lib.encode_2450x1150_c(self.obj, pcm_in, codec_out)
            return bytes(codec_out)
        else:
            # Silence fallback (9 bytes)
            return b"\x00" * 9

    def decode_frame(self, ambe_data: bytes) -> List[int]:
        if len(ambe_data) != 9:
            raise ValueError(f"AMBE decoding requires exactly 9 bytes, got {len(ambe_data)}")
            
        if self.lib and self.obj:
            CodecArray = ctypes.c_uint8 * 9
            codec_in = CodecArray(*ambe_data)
            PcmArray = ctypes.c_int16 * 160
            pcm_out = PcmArray()
            self.lib.decode_2450x1150_c(self.obj, pcm_out, codec_in)
            return list(pcm_out)
        else:
            # Silence fallback (160 samples)
            return [0] * 160
