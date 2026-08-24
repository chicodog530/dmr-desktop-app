import sys, traceback

try:
    print("1. Importing PyQt6...")
    from PyQt6.QtWidgets import QApplication
    print("2. Importing MainWindow...")
    from ui.main_window import MainWindow
    print("3. Creating QApplication...")
    app = QApplication(sys.argv)
    print("4. Creating MainWindow...")
    win = MainWindow()
    print("5. MainWindow created successfully!")
except Exception as e:
    print("CRASH DETECTED:")
    traceback.print_exc()
