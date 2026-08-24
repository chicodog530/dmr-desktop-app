import logging
import queue
import numpy as np
import sounddevice as sd

class AudioEngine:
    def __init__(self, sample_rate=8000, input_device=None, output_device=None):
        self.sample_rate = sample_rate
        self.input_device = input_device
        self.output_device = output_device
        
        self.gain = 1.0
        self.volume = 1.0
        
        self.in_stream = None
        self.out_stream = None
        
        self.rx_queue = queue.Queue()
        self.tx_callback = None
        self.is_recording = False

    @staticmethod
    def get_devices():
        """Enumerate system audio devices"""
        try:
            devices = sd.query_devices()
            inputs = []
            outputs = []
            for i, dev in enumerate(devices):
                if dev['max_input_channels'] > 0:
                    inputs.append((i, dev['name']))
                if dev['max_output_channels'] > 0:
                    outputs.append((i, dev['name']))
            return inputs, outputs
        except Exception as e:
            logging.error(f"Error querying audio devices: {e}")
            return [], []

    def set_devices(self, input_device=None, output_device=None):
        self.input_device = input_device
        self.output_device = output_device

    def start_playback(self):
        """Start audio playback stream"""
        if self.out_stream: return
        try:
            self.out_stream = sd.OutputStream(
                samplerate=self.sample_rate,
                channels=1,
                dtype='float32',
                device=self.output_device,
                callback=self._audio_out_callback
            )
            self.out_stream.start()
            logging.info("Audio playback stream started.")
        except Exception as e:
            logging.error(f"Failed to start audio playback stream: {e}")

    def stop_playback(self):
        if self.out_stream:
            try:
                self.out_stream.stop()
                self.out_stream.close()
            except: pass
            self.out_stream = None

    def queue_rx_pcm(self, pcm_floats):
        """Queue decoded float32 PCM samples [-1.0, 1.0] for speaker output"""
        for sample in pcm_floats:
            self.rx_queue.put(sample * self.volume)

    def _audio_out_callback(self, outdata, frames, time_info, status):
        """Sounddevice callback for feeding speaker data"""
        for i in range(frames):
            try:
                outdata[i] = self.rx_queue.get_nowait()
            except queue.Empty:
                outdata[i] = 0.0

    def start_recording(self, tx_callback):
        """Start microphone recording stream for TX"""
        if self.is_recording: return
        self.tx_callback = tx_callback
        self.is_recording = True
        try:
            self.in_stream = sd.InputStream(
                samplerate=self.sample_rate,
                channels=1,
                dtype='float32',
                blocksize=1024,
                device=self.input_device,
                callback=self._audio_in_callback
            )
            self.in_stream.start()
            logging.info("Microphone recording stream started.")
        except Exception as e:
            logging.error(f"Failed to start mic recording stream: {e}")
            self.is_recording = False

    def stop_recording(self):
        self.is_recording = False
        if self.in_stream:
            try:
                self.in_stream.stop()
                self.in_stream.close()
            except: pass
            self.in_stream = None

    def _audio_in_callback(self, indata, frames, time_info, status):
        """Sounddevice callback for mic input"""
        if not self.is_recording or not self.tx_callback: return
        # Apply mic gain
        pcm_floats = (indata[:, 0] * self.gain).tolist()
        self.tx_callback(pcm_floats)
