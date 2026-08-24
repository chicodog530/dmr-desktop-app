from PyQt6.QtWidgets import (QWidget, QHBoxLayout, QPushButton, QInputDialog, 
                             QMenu, QMessageBox, QGroupBox)
from PyQt6.QtCore import pyqtSignal, Qt

DEFAULT_PRESETS = [
    {"tg": 91, "name": "Worldwide", "call_type": "group"},
    {"tg": 3100, "name": "USA Nationwide", "call_type": "group"},
    {"tg": 9990, "name": "Parrot Echo", "call_type": "private"},
    {"tg": 93, "name": "North America", "call_type": "group"},
]

class PresetsWidget(QGroupBox):
    preset_selected = pyqtSignal(int, str, str)  # (tg_id, name, call_type)
    presets_changed = pyqtSignal(list)

    def __init__(self, parent=None, presets=None):
        super().__init__("Favorite Talkgroup Presets", parent)
        self.presets = presets if presets is not None else DEFAULT_PRESETS.copy()
        
        self.layout_btns = QHBoxLayout(self)
        self.layout_btns.setContentsMargins(8, 12, 8, 8)
        self.layout_btns.setSpacing(6)
        
        self.refresh_ui()

    def set_presets(self, presets):
        self.presets = presets.copy() if presets else DEFAULT_PRESETS.copy()
        self.refresh_ui()

    def refresh_ui(self):
        # Clear existing buttons
        while self.layout_btns.count():
            item = self.layout_btns.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        for p in self.presets:
            tg = p.get("tg")
            name = p.get("name", f"TG {tg}")
            call_type = p.get("call_type", "group")
            
            btn = QPushButton(f"{name} ({tg})")
            btn.setObjectName("btnPreset")
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            
            # Custom right-click context menu to remove preset
            btn.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
            btn.customContextMenuRequested.connect(lambda pos, p_item=p: self.show_context_menu(pos, p_item))
            
            # Left-click to select TG
            btn.clicked.connect(lambda checked, t=tg, n=name, c=call_type: self.preset_selected.emit(t, n, c))
            self.layout_btns.addWidget(btn)

        # Add '+' button to add custom preset
        btn_add = QPushButton("+ Add Preset")
        btn_add.setToolTip("Add a new Talkgroup Preset")
        btn_add.clicked.connect(self.add_preset_dialog)
        self.layout_btns.addWidget(btn_add)
        self.layout_btns.addStretch()

    def show_context_menu(self, pos, preset):
        menu = QMenu(self)
        action_remove = menu.addAction(f"Remove '{preset.get('name')}' Preset")
        action = menu.exec(self.sender().mapToGlobal(pos))
        if action == action_remove:
            self.presets.remove(preset)
            self.refresh_ui()
            self.presets_changed.emit(self.presets)

    def add_preset_dialog(self):
        tg_num, ok = QInputDialog.getInt(self, "Add Preset", "Enter Talkgroup Number:", 91, 1, 9999999)
        if not ok: return
        
        name, ok = QInputDialog.getText(self, "Add Preset", f"Enter Label Name for TG {tg_num}:", text=f"TG {tg_num}")
        if not ok or not name: name = f"TG {tg_num}"
        
        new_p = {"tg": int(tg_num), "name": name.strip(), "call_type": "group"}
        self.presets.append(new_p)
        self.refresh_ui()
        self.presets_changed.emit(self.presets)
