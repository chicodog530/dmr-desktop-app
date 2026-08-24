import socket
import hashlib
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QFormLayout,
                             QLineEdit, QComboBox, QPushButton, QGroupBox, QLabel, QMessageBox)
from PyQt6.QtCore import Qt
from core.audio_io import AudioEngine

class SettingsDialog(QDialog):
    def __init__(self, parent=None, config=None):
        super().__init__(parent)
        self.setWindowTitle("DMR Transceiver Settings")
        self.setMinimumWidth(540)
        self.config = config or {}

        self.init_ui()

    def init_ui(self):
        layout = QVBoxLayout(self)

        # --- Audio Hardware Settings Group ---
        grp_audio = QGroupBox("Audio Hardware Devices")
        layout_audio = QFormLayout(grp_audio)

        self.combo_mic = QComboBox()
        self.combo_spk = QComboBox()

        inputs, outputs = AudioEngine.get_devices()

        self.combo_mic.addItem("System Default Input", None)
        for idx, name in inputs:
            self.combo_mic.addItem(f"{name}", idx)

        self.combo_spk.addItem("System Default Output", None)
        for idx, name in outputs:
            self.combo_spk.addItem(f"{name}", idx)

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

        # --- Network Master & Credentials Group ---
        grp_bm = QGroupBox("Network Master & Standalone Credentials")
        layout_bm = QFormLayout(grp_bm)

        self.txt_callsign = QLineEdit(self.config.get("callsign", "KE0CGB"))
        self.txt_dmr_id = QLineEdit(str(self.config.get("dmr_id", "3114560")))

        self.combo_master = QComboBox()
        self.combo_master.setEditable(True)
        masters = [
            ("3102.master.brandmeister.network", "BrandMeister US Master 3102"),
            ("3103.master.brandmeister.network", "BrandMeister US Master 3103"),
            ("tgif.network", "TGIF Network (tgif.network)"),
        ]
        for host, label in masters:
            self.combo_master.addItem(f"{label}", host)

        saved_master = self.config.get("master_host", "3102.master.brandmeister.network")
        master_idx = self.combo_master.findData(saved_master)
        if master_idx >= 0:
            self.combo_master.setCurrentIndex(master_idx)
        else:
            self.combo_master.setCurrentText(str(saved_master))

        self.txt_password = QLineEdit(self.config.get("password", ""))
        self.txt_password.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_password.setPlaceholderText("Hotspot Security Password (from BrandMeister Self-Service)")

        btn_test_auth = QPushButton("🔑 Test Password Auth")
        btn_test_auth.clicked.connect(self.test_password_auth)

        layout_bm.addRow(QLabel("Callsign:"), self.txt_callsign)
        layout_bm.addRow(QLabel("DMR ID:"), self.txt_dmr_id)
        layout_bm.addRow(QLabel("Master Server:"), self.combo_master)
        layout_bm.addRow(QLabel("Hotspot Password:"), self.txt_password)
        layout_bm.addRow(QLabel("Auth Verification:"), btn_test_auth)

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

    def test_password_auth(self):
        # Prevent test while main client session is active
        if hasattr(self.parent(), 'client') and self.parent().client and self.parent().client.running and self.parent().client.is_connected:
            QMessageBox.warning(
                self,
                "Main Session Active",
                "The main transceiver is currently connected to the network.\n\n"
                "Testing authentication while connected would disrupt your active session. "
                "Please disconnect the main transceiver before testing."
            )
            return

        dmr_id_str = self.txt_dmr_id.text().strip()
        password = self.txt_password.text().strip()

        host = self.combo_master.currentData() or self.combo_master.currentText().strip()
        if "(" in host and ")" in host:
            host = host.split("(")[-1].rstrip(")")

        if not dmr_id_str.isdigit() or len(dmr_id_str) < 6:
            QMessageBox.warning(self, "Invalid DMR ID", "Please enter a valid numeric DMR ID.")
            return

        dmr_id = int(dmr_id_str)
        repeater_id = (dmr_id * 100 + 1).to_bytes(4, 'big') if dmr_id < 100000000 else dmr_id.to_bytes(4, 'big')

        sock = None
        try:
            ip = socket.gethostbyname(host)
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sock.settimeout(2.5)

            sock.sendto(b"RPTL" + repeater_id, (ip, 62031))
            data, _ = sock.recvfrom(2048)

            if not data.startswith(b"RPTACK") or len(data) < 10:
                QMessageBox.warning(self, "Server Response", f"Unexpected server response: {data}")
                return

            salt = data[6:10]
            auth_hash = hashlib.sha256(salt + password.encode('utf-8')).digest()
            sock.sendto(b"RPTK" + repeater_id + auth_hash, (ip, 62031))
            ack, _ = sock.recvfrom(2048)

            if ack.startswith(b"RPTACK") or ack.startswith(b"MSTA"):
                QMessageBox.information(
                    self,
                    "Authentication Success",
                    f"Password was accepted by {host}, but full RPTC registration and voice routing were not tested."
                )
            elif ack.startswith(b"MSTNAK") or ack.startswith(b"RPTNAK"):
                QMessageBox.warning(
                    self,
                    "Authentication Failed (MSTNAK)",
                    f"Password REJECTED by {host} (MSTNAK).\n\n"
                    "BrandMeister requires your Hotspot Security Password.\n"
                    "Please log into https://brandmeister.network/?page=selfservice\n"
                    "go to Self Service -> Hotspot Security, set your password, and enter it here."
                )
            else:
                QMessageBox.warning(self, "Auth Test Response", f"Server responded with: {ack}")
        except Exception as e:
            QMessageBox.critical(self, "Connection Error", f"Could not test connection to {host}: {e}")
        finally:
            if sock:
                try: sock.close()
                except: pass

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

        selected_master = self.combo_master.currentData()
        if not selected_master:
            selected_master = self.combo_master.currentText().strip()
        self.config["master_host"] = selected_master
        self.config["password"] = self.txt_password.text().strip()

        self.accept()
