import os
import json
import logging
from PyQt6.QtWidgets import (QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
                             QLabel, QPushButton, QLineEdit, QSlider, QCheckBox,
                             QGroupBox, QStatusBar, QMessageBox, QFrame, QTabWidget,
                             QPlainTextEdit)
from PyQt6.QtCore import Qt, QTimer, pyqtSignal, QObject
from PyQt6.QtGui import QIcon, QTextCursor

from ui.presets_widget import PresetsWidget
from ui.tg_search_dialog import TGSearchDialog
from ui.settings_dialog import SettingsDialog
from core.dmr_client import DMRClient
from core.audio_io import AudioEngine
from core.vocoder import Vocoder

CONFIG_PATH = os.path.expanduser("~/.dmr_transceiver_config.json")

class QLogSignal(QObject):
    log_emitted = pyqtSignal(str)

class QStatusSignal(QObject):
    status_changed = pyqtSignal(bool, str)

class QLogHandler(logging.Handler):
    def __init__(self, signal):
        super().__init__()
        self.signal = signal

    def emit(self, record):
        msg = self.format(record)
        self.signal.log_emitted.emit(msg)

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("DMR Transceiver v1.0.2")
        self.setMinimumSize(740, 580)

        # Thread-safe Signals Setup
        self.log_signal = QLogSignal()
        self.log_signal.log_emitted.connect(self.append_log_message)

        self.status_signal = QStatusSignal()
        self.status_signal.status_changed.connect(self._update_status_ui)

        self.config = self.load_config()
        self.current_tg = 9990
        self.current_tg_name = "Parrot Echo"
        self.call_type = "private"

        # Initialize UI widgets first before attaching logging handlers
        self.init_ui()

        # Attach Log Handler to logging after self.txt_logs widget is created
        self.log_handler = QLogHandler(self.log_signal)
        self.log_handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(message)s", "%H:%M:%S"))
        logging.getLogger().addHandler(self.log_handler)
        logging.getLogger().setLevel(logging.INFO)

        self.vocoder = Vocoder()

        # Audio Engine
        self.audio = AudioEngine(
            input_device=self.config.get("input_device"),
            output_device=self.config.get("output_device")
        )

        # DMR Homebrew Client
        self.client = DMRClient(
            callsign=self.config.get("callsign", "KE0CGB"),
            dmr_id=self.config.get("dmr_id", 3114560),
            master_host=self.config.get("master_host", "3102.master.brandmeister.network"),
            master_port=62031,
            password=self.config.get("password", ""),
            vocoder=self.vocoder,
            on_rx_voice=self.handle_rx_voice,
            on_status_change=self.handle_status_change
        )

        self.statusBar.showMessage("Ready. Virtual Hotspot ID: " + str(self.client.repeater_id.hex()))
        self.audio.start_playback()

        # Auto-connect if callsign/id is configured
        QTimer.singleShot(500, self.connect_network)

    def load_config(self):
        if os.path.exists(CONFIG_PATH):
            try:
                with open(CONFIG_PATH, "r") as f:
                    return json.load(f)
            except Exception as e:
                logging.error(f"Error loading config: {e}")
        return {
            "callsign": "KE0CGB",
            "dmr_id": 3114560,
            "master_host": "3102.master.brandmeister.network",
            "password": "",
            "presets": None,
            "input_device": None,
            "output_device": None
        }

    def save_config(self):
        try:
            with open(CONFIG_PATH, "w") as f:
                json.dump(self.config, f, indent=2)
        except Exception as e:
            logging.error(f"Error saving config: {e}")

    def init_ui(self):
        central = QWidget(self)
        self.setCentralWidget(central)
        layout_root = QVBoxLayout(central)
        layout_root.setSpacing(8)

        # Tab Widget
        self.tabs = QTabWidget()
        layout_root.addWidget(self.tabs)

        # --- TAB 1: TRANSCEIVER ---
        tab_trx = QWidget()
        main_layout = QVBoxLayout(tab_trx)
        main_layout.setSpacing(10)

        # --- Top Header / Status Bar ---
        header_box = QFrame()
        header_box.setStyleSheet("background-color: #161b22; border: 1px solid #30363d; border-radius: 8px;")
        header_layout = QHBoxLayout(header_box)

        self.lbl_station = QLabel(f"<b>{self.config.get('callsign','KE0CGB')}</b> ({self.config.get('dmr_id',3114560)})")
        self.lbl_station.setStyleSheet("font-size: 15px; color: #58a6ff;")

        self.lbl_status = QLabel("DISCONNECTED")
        self.lbl_status.setStyleSheet("background-color: #30363d; color: #ffffff; padding: 4px 10px; border-radius: 4px; font-weight: bold;")

        btn_settings = QPushButton("⚙ Settings")
        btn_settings.clicked.connect(self.open_settings)

        self.btn_connect = QPushButton("Connect")
        self.btn_connect.clicked.connect(self.toggle_connection)

        header_layout.addWidget(self.lbl_station)
        header_layout.addStretch()
        header_layout.addWidget(self.lbl_status)
        header_layout.addWidget(self.btn_connect)
        header_layout.addWidget(btn_settings)
        main_layout.addWidget(header_box)

        # --- Presets Quick-Bar ---
        self.presets_widget = PresetsWidget(presets=self.config.get("presets"))
        self.presets_widget.preset_selected.connect(self.tune_talkgroup)
        self.presets_widget.presets_changed.connect(self.on_presets_changed)
        main_layout.addWidget(self.presets_widget)

        # --- Active Channel & Talkgroup Bar ---
        chan_box = QGroupBox("Active Channel & Talkgroup Tuning")
        chan_layout = QHBoxLayout(chan_box)

        chan_layout.addWidget(QLabel("Talkgroup ID:"))
        self.txt_tg = QLineEdit(str(self.current_tg))
        self.txt_tg.setFixedWidth(90)
        chan_layout.addWidget(self.txt_tg)

        self.chk_private = QCheckBox("Private Call")
        self.chk_private.setChecked(self.call_type == "private")
        chan_layout.addWidget(self.chk_private)

        btn_tune = QPushButton("Tune TG")
        btn_tune.clicked.connect(self.manual_tune)
        chan_layout.addWidget(btn_tune)

        btn_link = QPushButton("⚡ Link TG")
        btn_link.setToolTip("Sends a brief 0.5s PTT keyup to dynamically activate this Talkgroup on BrandMeister")
        btn_link.clicked.connect(self.link_current_tg)
        chan_layout.addWidget(btn_link)

        btn_search = QPushButton("🔍 Directory Search")
        btn_search.clicked.connect(self.open_tg_search)
        chan_layout.addWidget(btn_search)

        chan_layout.addStretch()

        self.lbl_active_tg = QLabel(f"Active: <b>{self.current_tg_name} (TG {self.current_tg})</b>")
        self.lbl_active_tg.setStyleSheet("font-size: 14px; color: #3fb950;")
        chan_layout.addWidget(self.lbl_active_tg)

        main_layout.addWidget(chan_box)

        # --- PTT & Traffic Monitor Group ---
        ptt_box = QGroupBox("Push-To-Talk Transceiver Controls")
        ptt_layout = QVBoxLayout(ptt_box)

        self.lbl_traffic = QLabel("Idle - Listening for network traffic")
        self.lbl_traffic.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lbl_traffic.setStyleSheet("font-size: 14px; font-weight: bold; color: #8b949e;")
        ptt_layout.addWidget(self.lbl_traffic)

        self.btn_ptt = QPushButton("PUSH TO TALK (Hold Spacebar)")
        self.btn_ptt.setObjectName("btnPtt")
        self.btn_ptt.setMinimumHeight(60)
        self.btn_ptt.setCursor(Qt.CursorShape.PointingHandCursor)

        self.btn_ptt.pressed.connect(self.start_tx)
        self.btn_ptt.released.connect(self.stop_tx)
        ptt_layout.addWidget(self.btn_ptt)

        main_layout.addWidget(ptt_box)

        # --- Audio Gain & Volume Sliders ---
        audio_box = QGroupBox("Audio Levels & Devices")
        audio_layout = QHBoxLayout(audio_box)

        audio_layout.addWidget(QLabel("Speaker Volume:"))
        self.slider_vol = QSlider(Qt.Orientation.Horizontal)
        self.slider_vol.setRange(0, 200)
        self.slider_vol.setValue(100)
        self.slider_vol.valueChanged.connect(self.on_volume_changed)
        audio_layout.addWidget(self.slider_vol)

        audio_layout.addWidget(QLabel("Mic Gain:"))
        self.slider_gain = QSlider(Qt.Orientation.Horizontal)
        self.slider_gain.setRange(0, 200)
        self.slider_gain.setValue(100)
        self.slider_gain.valueChanged.connect(self.on_gain_changed)
        audio_layout.addWidget(self.slider_gain)

        main_layout.addWidget(audio_box)

        self.tabs.addTab(tab_trx, "📻 Transceiver")

        # --- TAB 2: SYSTEM LOGS ---
        tab_logs = QWidget()
        logs_layout = QVBoxLayout(tab_logs)

        self.txt_logs = QPlainTextEdit()
        self.txt_logs.setReadOnly(True)
        self.txt_logs.setStyleSheet("background-color: #0d1117; color: #58a6ff; font-family: Consolas, 'Courier New', monospace; font-size: 12px;")
        logs_layout.addWidget(self.txt_logs)

        logs_btn_layout = QHBoxLayout()
        btn_clear_logs = QPushButton("Clear Logs")
        btn_clear_logs.clicked.connect(self.txt_logs.clear)

        self.chk_autoscroll = QCheckBox("Auto-scroll logs")
        self.chk_autoscroll.setChecked(True)

        logs_btn_layout.addWidget(self.chk_autoscroll)
        logs_btn_layout.addStretch()
        logs_btn_layout.addWidget(btn_clear_logs)
        logs_layout.addLayout(logs_btn_layout)

        self.tabs.addTab(tab_logs, "📜 System Logs")

        # --- Status Bar ---
        self.statusBar = QStatusBar()
        self.setStatusBar(self.statusBar)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            if self.client.is_connected and not self.client.tx_active:
                self.start_tx()
            event.accept()
            return
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event):
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            if self.client.tx_active:
                self.stop_tx()
            event.accept()
            return
        super().keyReleaseEvent(event)

    def append_log_message(self, msg):
        if hasattr(self, 'txt_logs') and self.txt_logs:
            self.txt_logs.appendPlainText(msg)
            if hasattr(self, 'chk_autoscroll') and self.chk_autoscroll and self.chk_autoscroll.isChecked():
                self.txt_logs.moveCursor(QTextCursor.MoveOperation.End)

    def connect_network(self):
        self.lbl_status.setText("CONNECTING...")
        self.lbl_status.setStyleSheet("background-color: #d29922; color: #ffffff; padding: 4px 10px; border-radius: 4px; font-weight: bold;")
        self.btn_connect.setText("Disconnect")
        self.client.connect()

    def toggle_connection(self):
        if self.client.running:
            self.client.disconnect()
            self.lbl_status.setText("DISCONNECTED")
            self.lbl_status.setStyleSheet("background-color: #da3633; color: #ffffff; padding: 4px 10px; border-radius: 4px; font-weight: bold;")
            self.btn_connect.setText("Connect")
        else:
            self.connect_network()

    def handle_status_change(self, is_connected, message):
        self.status_signal.status_changed.emit(is_connected, message)

    def _update_status_ui(self, is_connected, message):
        if is_connected:
            self.lbl_status.setText("CONNECTED")
            self.lbl_status.setStyleSheet("background-color: #238636; color: #ffffff; padding: 4px 10px; border-radius: 4px; font-weight: bold;")
            self.btn_connect.setText("Disconnect")
        else:
            self.lbl_status.setText("DISCONNECTED")
            self.lbl_status.setStyleSheet("background-color: #da3633; color: #ffffff; padding: 4px 10px; border-radius: 4px; font-weight: bold;")
            self.btn_connect.setText("Connect")
        self.statusBar.showMessage(f"Status: {message}")

    def tune_talkgroup(self, tg_id, name, call_type="group"):
        self.current_tg = int(tg_id)
        self.current_tg_name = name
        self.call_type = call_type

        self.txt_tg.setText(str(self.current_tg))
        self.chk_private.setChecked(self.call_type == "private")
        self.lbl_active_tg.setText(f"Active: <b>{self.current_tg_name} (TG {self.current_tg})</b>")
        self.statusBar.showMessage(f"Tuned to {self.current_tg_name} (TG {self.current_tg})")

    def manual_tune(self):
        try:
            tg = int(self.txt_tg.text().strip())
            call_type = "private" if self.chk_private.isChecked() else "group"
            self.tune_talkgroup(tg, f"TG {tg}", call_type)
        except ValueError:
            QMessageBox.warning(self, "Invalid TG", "Please enter a valid talkgroup number.")

    def link_current_tg(self):
        """Sends a brief 0.5s PTT keyup to dynamically link this Talkgroup on BrandMeister"""
        if not self.client.is_connected:
            QMessageBox.warning(self, "Not Connected", "Please connect to the master server before linking a Talkgroup.")
            return

        logging.info(f"Linking TG {self.current_tg} ({self.current_tg_name}). Sending brief PTT keyup...")
        self.start_tx()
        QTimer.singleShot(500, self.stop_tx)

    def open_tg_search(self):
        dlg = TGSearchDialog(self)
        dlg.tg_selected.connect(self.tune_talkgroup)
        dlg.exec()

    def open_settings(self):
        dlg = SettingsDialog(self, self.config)
        if dlg.exec():
            self.save_config()
            self.lbl_station.setText(f"<b>{self.config.get('callsign')}</b> ({self.config.get('dmr_id')})")
            self.audio.set_devices(self.config.get("input_device"), self.config.get("output_device"))
            self.client.set_credentials(
                self.config.get("callsign"),
                self.config.get("dmr_id"),
                self.config.get("master_host"),
                62031,
                self.config.get("password")
            )
            if self.client.running:
                self.client.disconnect()
                QTimer.singleShot(1000, self.connect_network)

    def on_presets_changed(self, presets):
        self.config["presets"] = presets
        self.save_config()

    def on_volume_changed(self, val):
        self.audio.volume = val / 100.0

    def on_gain_changed(self, val):
        self.audio.gain = val / 100.0

    def start_tx(self):
        if not self.client.is_connected or self.client.tx_active: return
        self.btn_ptt.setObjectName("btnPttActive")
        self.btn_ptt.setText("TRANSMITTING... (RELEASE TO STOP)")
        self.btn_ptt.setStyle(self.btn_ptt.style())
        self.lbl_traffic.setText(f"🔴 TRANSMITTING TO TG {self.current_tg} ({self.current_tg_name})")
        self.lbl_traffic.setStyleSheet("font-size: 14px; font-weight: bold; color: #f85149;")

        self.client.start_tx(self.current_tg, self.call_type)
        self.audio.start_recording(self.client.process_tx_pcm)

    def stop_tx(self):
        if not self.client.tx_active: return
        self.audio.stop_recording()
        self.client.stop_tx()

        self.btn_ptt.setObjectName("btnPtt")
        self.btn_ptt.setText("PUSH TO TALK (Hold Spacebar)")
        self.btn_ptt.setStyle(self.btn_ptt.style())
        self.lbl_traffic.setText("Idle - Listening for network traffic")
        self.lbl_traffic.setStyleSheet("font-size: 14px; font-weight: bold; color: #8b949e;")

    def handle_rx_voice(self, src_id, dst_id, pcm_floats):
        self.audio.queue_rx_pcm(pcm_floats)
        QTimer.singleShot(0, lambda: self._update_rx_ui(src_id, dst_id))

    def _update_rx_ui(self, src_id, dst_id):
        self.lbl_traffic.setText(f"🔊 RECEIVING: {src_id} ➔ TG {dst_id}")
        self.lbl_traffic.setStyleSheet("font-size: 14px; font-weight: bold; color: #3fb950;")

    def closeEvent(self, event):
        self.audio.stop_recording()
        self.audio.stop_playback()
        self.client.disconnect()
        event.accept()
