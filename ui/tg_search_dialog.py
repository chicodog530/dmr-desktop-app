from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QHBoxLayout, QLineEdit, 
                             QPushButton, QTableWidget, QTableWidgetItem, QHeaderView, QLabel)
from PyQt6.QtCore import pyqtSignal, Qt

# Default known BrandMeister Talkgroups database
DEFAULT_TALKGROUPS = [
    (91, "Worldwide", "Global Group Call"),
    (93, "North America", "North American English"),
    (95, "Australia / NZ", "Australia and New Zealand"),
    (910, "German Worldwide", "Worldwide German Language"),
    (920, "European English", "Europe Regional English"),
    (3100, "USA Nationwide", "United States Main Calling Channel"),
    (3108, "Tac 310", "Tactical 310 USA"),
    (3109, "Tac 311", "Tactical 311 USA"),
    (3112, "Florida State", "Florida Statewide"),
    (3148, "Texas State", "Texas Statewide"),
    (3129, "Missouri State", "Missouri Statewide"),
    (3106, "California State", "California Statewide"),
    (9990, "Parrot Echo", "Echo Voice Test Service (Private)"),
]

class TGSearchDialog(QDialog):
    tg_selected = pyqtSignal(int, str, str) # (tg_id, name, call_type)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("BrandMeister Talkgroup Directory Search")
        self.setMinimumSize(600, 450)
        
        self.init_ui()
        self.filter_talkgroups("")

    def init_ui(self):
        layout = QVBoxLayout(self)
        
        # Search Bar
        search_layout = QHBoxLayout()
        search_layout.addWidget(QLabel("Search Directory:"))
        self.txt_search = QLineEdit()
        self.txt_search.setPlaceholderText("Search by Talkgroup Number or Name (e.g., Texas, 3100, Worldwide)...")
        self.txt_search.textChanged.connect(self.filter_talkgroups)
        search_layout.addWidget(self.txt_search)
        layout.addLayout(search_layout)
        
        # Results Table
        self.table = QTableWidget()
        self.table.setColumnCount(3)
        self.table.setHorizontalHeaderLabels(["TG ID", "Talkgroup Name", "Description"])
        self.table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self.table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.itemDoubleClicked.connect(self.on_row_double_clicked)
        layout.addWidget(self.table)

        # Action Buttons
        btn_layout = QHBoxLayout()
        btn_cancel = QPushButton("Close")
        btn_cancel.clicked.connect(self.reject)
        
        btn_tune = QPushButton("Tune Active Talkgroup")
        btn_tune.setDefault(True)
        btn_tune.clicked.connect(self.tune_selected)
        
        btn_layout.addStretch()
        btn_layout.addWidget(btn_cancel)
        btn_layout.addWidget(btn_tune)
        layout.addLayout(btn_layout)

    def filter_talkgroups(self, text):
        query = text.strip().lower()
        self.table.setRowCount(0)
        
        for tg_id, name, desc in DEFAULT_TALKGROUPS:
            if not query or query in str(tg_id) or query in name.lower() or query in desc.lower():
                row = self.table.rowCount()
                self.table.insertRow(row)
                
                item_id = QTableWidgetItem(str(tg_id))
                item_name = QTableWidgetItem(name)
                item_desc = QTableWidgetItem(desc)
                
                item_id.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                
                self.table.setItem(row, 0, item_id)
                self.table.setItem(row, 1, item_name)
                self.table.setItem(row, 2, item_desc)

    def tune_selected(self):
        row = self.table.currentRow()
        if row >= 0:
            tg_id = int(self.table.item(row, 0).text())
            name = self.table.item(row, 1).text()
            call_type = "private" if tg_id == 9990 else "group"
            self.tg_selected.emit(tg_id, name, call_type)
            self.accept()

    def on_row_double_clicked(self, item):
        self.tune_selected()
