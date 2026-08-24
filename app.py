import sys
import os
import logging
import traceback

log_file = os.path.join(os.path.dirname(os.path.abspath(__file__)), "crash.log")
handler = logging.FileHandler(log_file, mode="a")
handler.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
logger = logging.getLogger()
logger.setLevel(logging.INFO)
logger.addHandler(handler)

def flush_logs():
    for h in logger.handlers:
        h.flush()

logging.info("=== Application Starting ===")
flush_logs()

def log_uncaught_exceptions(exctype, value, tb):
    err_msg = "".join(traceback.format_exception(exctype, value, tb))
    logging.critical(f"Uncaught exception:\n{err_msg}")
    flush_logs()
    try:
        from PyQt6.QtWidgets import QApplication, QMessageBox
        if not QApplication.instance():
            _app = QApplication(sys.argv)
        QMessageBox.critical(None, "Application Error", f"The application encountered an error:\n\n{value}\n\nSee crash.log for details.")
    except Exception:
        pass
    sys.__excepthook__(exctype, value, tb)

sys.excepthook = log_uncaught_exceptions

try:
    from PyQt6.QtWidgets import QApplication
    from ui.main_window import MainWindow
    logging.info("Imports completed successfully")
    flush_logs()
except Exception as e:
    logging.critical(f"Import failed: {e}\n{traceback.format_exc()}")
    flush_logs()

def main():
    try:
        logging.info("Initializing QApplication...")
        flush_logs()
        app = QApplication(sys.argv)
        
        # Load QSS Stylesheet
        qss_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "ui", "styles.qss")
        if os.path.exists(qss_path):
            try:
                with open(qss_path, "r") as f:
                    app.setStyleSheet(f.read())
            except Exception as e:
                logging.warning(f"Could not load stylesheet: {e}")
                flush_logs()
                
        logging.info("Creating MainWindow...")
        flush_logs()
        win = MainWindow()
        win.show()
        logging.info("MainWindow shown. Entering app.exec()...")
        flush_logs()
        
        ret = app.exec()
        logging.info(f"app.exec() returned with code {ret}")
        flush_logs()
        sys.exit(ret)
    except Exception as e:
        logging.critical(f"Error in main(): {e}\n{traceback.format_exc()}")
        flush_logs()
        raise

if __name__ == "__main__":
    main()


