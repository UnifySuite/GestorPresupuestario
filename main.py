"""
PyQt6 Desktop Application Entry Point for Gestor Presupuestario.
Supports local Profile + PIN unlock, "Recordar sesión", and instant lock.
"""
import sys
from pathlib import Path

# Fix path resolution for frozen exe and local execution
if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
    BASE_DIR = Path(sys._MEIPASS)
else:
    BASE_DIR = Path(__file__).resolve().parent

sys.path.insert(0, str(BASE_DIR))

from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QApplication

# Initialize DB tables
from core.config import settings
from core.updater import schedule_update_check
from db.database import SessionLocal, create_tables
import models.models  # noqa: F401

create_tables()

from services.auth_service import load_remembered_user
from ui.login_dialog import LoginDialog
from ui.main_window import MainWindow
from ui.styles import get_stylesheet, load_theme_mode


class AppController:
    def __init__(self, app: QApplication):
        self.app = app
        self.window: MainWindow | None = None

    def start(self) -> int:
        schedule_update_check(None)

        user = self._try_auto_login()
        if user is None:
            user = self._prompt_login()
            if user is None:
                return 0

        self._open_main_window(user)
        return self.app.exec()

    def _try_auto_login(self):
        db = SessionLocal()
        try:
            user = load_remembered_user(db)
            if user is not None:
                db.expunge(user)
            return user
        finally:
            db.close()

    def _prompt_login(self, locked_user_id: int | None = None):
        dlg = LoginDialog(locked_user_id=locked_user_id)
        if dlg.exec() == LoginDialog.DialogCode.Accepted:
            return dlg.authenticated_user
        return None

    def _open_main_window(self, user):
        self.window = MainWindow(current_user=user)
        self.window.lock_requested.connect(self._on_lock)
        self.window.show()

    def _on_lock(self, user_id: int):
        user = self._prompt_login(locked_user_id=(user_id or None))
        if user is not None:
            self._open_main_window(user)
        else:
            self.app.quit()


def main():
    app = QApplication(sys.argv)
    app.setApplicationName(settings.APP_DISPLAY_NAME)
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))
    app.setStyleSheet(get_stylesheet(load_theme_mode()))

    controller = AppController(app)
    sys.exit(controller.start())


if __name__ == "__main__":
    main()
