from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, 
                             QLineEdit, QComboBox, QPushButton, QGroupBox, QLabel, QMessageBox)
from PyQt6.QtCore import Qt
from core.audio_io import AudioEngine

class SettingsDialog(QDialog):
    def __init__(self, parent=None, config=None):
        super().__init__(parent)
        self.setWindowTitle("DMR Transceiver Settings")
        self.setMinimumWidth(480)
        self.config = config or {}
        
        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)
        
        # --- Audio Hardware Settings Group ---
        grp_audio = QGroupBox("Audio Hardware Devices")
        layout_audio = QFormLayout(grp_audio)
        
        self.combo_mic = QComboBox()
        self.combo_spk = QComboBox()
        
        # Populate Audio Devices
        inputs, outputs = AudioEngine.get_devices()
        
        self.combo_mic.addItem("System Default Input", None)
        for idx, name in inputs:
            self.combo_mic.addItem(f"{name}", idx)
            
        self.combo_spk.addItem("System Default Output", None)
        for idx, name in outputs:
            self.combo_spk.addItem(f"{name}", idx)
            
        # Select current config device if present
        saved_mic = self.config.get("input_device")
        saved_spk = self.config.get("output_device")
        
        if saved_mic is not None:
            idx = self.combo_mic.findData(saved_mic)
            if idx >= 0: self.combo_mic.setCurrentIndex(idx)
            
        if saved_spk is not None:
            idx = self.combo_spk.findData(saved_spk)
            if idx >= 0: self.combo_spk.setCurrentIndex(idx)

        layout_audio.addRow(QLabel("Microphone Input:"), self.combo_mic)
        layout_audio.addRow(QLabel("Speaker Output:"), self.combo_spk)
        layout.addWidget(grp_audio)

        # --- BrandMeister Account Credentials Group ---
        grp_bm = QGroupBox("BrandMeister Account & Server")
        layout_bm = QFormLayout(grp_bm)
        
        self.txt_callsign = QLineEdit(self.config.get("callsign", "KE0CGB"))
        self.txt_dmr_id = QLineEdit(str(self.config.get("dmr_id", "3114560")))
        
        self.combo_master = QComboBox()
        masters = [
            ("3102.master.brandmeister.network", "US Master 3102"),
            ("3101.master.brandmeister.network", "US Master 3101"),
            ("3103.master.brandmeister.network", "US Master 3103"),
            ("3108.master.brandmeister.network", "US Master 3108"),
            ("master.brandmeister.network", "Global Auto Master"),
        ]
        for host, label in masters:
            self.combo_master.addItem(f"{label} ({host})", host)
            
        saved_master = self.config.get("master_host", "3102.master.brandmeister.network")
        master_idx = self.combo_master.findData(saved_master)
        if master_idx >= 0: self.combo_master.setCurrentIndex(master_idx)
        
        self.txt_password = QLineEdit(self.config.get("password", ""))
        self.txt_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_password.setPlaceholderText("Hotspot Security Password (from BM Self-Service)")
        
        layout_bm.addRow(QLabel("Callsign:"), self.txt_callsign)
        layout_bm.addRow(QLabel("DMR ID:"), self.txt_dmr_id)
        layout_bm.addRow(QLabel("Master Server:"), self.combo_master)
        layout_bm.addRow(QLabel("Hotspot Password:"), self.txt_password)
        
        layout.addWidget(grp_bm)

        # --- Buttons ---
        btn_layout = QHBoxLayout()
        btn_cancel = QPushButton("Cancel")
        btn_cancel.clicked.connect(self.reject)
        
        btn_save = QPushButton("Save Settings")
        btn_save.setDefault(True)
        btn_save.clicked.connect(self.save_settings)
        
        btn_layout.addStretch()
        btn_layout.addWidget(btn_cancel)
        btn_layout.addWidget(btn_save)
        layout.addLayout(btn_layout)

    def save_settings(self):
        callsign = self.txt_callsign.text().strip().upper()
        dmr_id_str = self.txt_dmr_id.text().strip()
        
        if not callsign:
            QMessageBox.warning(self, "Invalid Input", "Please enter your Callsign.")
            return
            
        if not dmr_id_str.isdigit() or len(dmr_id_str) < 6:
            QMessageBox.warning(self, "Invalid Input", "Please enter a valid 7-digit DMR ID.")
            return
            
        self.config["callsign"] = callsign
        self.config["dmr_id"] = int(dmr_id_str)
        self.config["input_device"] = self.combo_mic.currentData()
        self.config["output_device"] = self.combo_spk.currentData()
        self.config["master_host"] = self.combo_master.currentData()
        self.config["password"] = self.txt_password.text().strip()
        
        self.accept()
