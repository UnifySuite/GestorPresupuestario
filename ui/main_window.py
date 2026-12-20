"""
Main Window containing Sidebar navigation, pending counter badge, logout, and stacked views.
"""
from PyQt6.QtCore import pyqtSignal
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from core.config import settings
from db.database import SessionLocal
from models.models import User
from services.auth_service import clear_remembered_session, get_user_by_id
from services.transaction_service import get_transaction_count
from ui.accounts_view import AccountsView
from ui.dashboard_view import DashboardView
from ui.email_sync_view import EmailSyncView
from ui.installments_view import InstallmentsView
from ui.planned_expenses_view import PlannedExpensesView
from ui.styles import DARK_THEME_QSS
from ui.transactions_view import CurrentMovementsView, HistoryView


class MainWindow(QMainWindow):
    logout_requested = pyqtSignal()

    PAGE_DASHBOARD = 0
    PAGE_CURRENT = 1
    PAGE_HISTORY = 2
    PAGE_PLANNED = 3
    PAGE_DEBTS = 4
    PAGE_ACCOUNTS = 5
    PAGE_EMAILS = 6

    def __init__(self, current_user: User):
        super().__init__()
        self.user = current_user
        self.setWindowTitle(
            f"{settings.APP_DISPLAY_NAME} — {self.user.username} ({self.user.currency_code})"
        )
        self.resize(1240, 760)
        self.setMinimumSize(1000, 640)
        self.setStyleSheet(DARK_THEME_QSS)

        central_widget = QWidget()
        self.setCentralWidget(central_widget)
        main_layout = QHBoxLayout(central_widget)
        main_layout.setContentsMargins(0, 0, 0, 0)
        main_layout.setSpacing(0)

        # ── 1. Sidebar ──────────────────────────────────────────────────────
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(235)
        side_layout = QVBoxLayout(sidebar)
        side_layout.setContentsMargins(14, 22, 14, 16)
        side_layout.setSpacing(6)

        logo_text = QLabel(settings.APP_DISPLAY_NAME)
        logo_text.setStyleSheet("font-size: 16px; font-weight: 700; color: #ffffff; padding-left: 6px;")
        logo_text.setWordWrap(True)
        side_layout.addWidget(logo_text)
        side_layout.addSpacing(14)

        self.nav_buttons: list[QPushButton] = []
        self._base_nav_labels = [
            "Dashboard",
            "Movimientos Actuales",
            "Histórico",
            "Plan de Gastos",
            "Deudas",
            "Tarjetas y Cuentas",
            "Correos",
        ]

        for index, label in enumerate(self._base_nav_labels):
            btn = QPushButton(label)
            btn.setObjectName("nav_btn")
            btn.setCheckable(True)
            btn.clicked.connect(lambda _, idx=index: self.switch_page(idx))
            side_layout.addWidget(btn)
            self.nav_buttons.append(btn)

        side_layout.addStretch()

        user_frame = QFrame()
        user_frame.setObjectName("card")
        user_layout = QVBoxLayout(user_frame)
        user_layout.setContentsMargins(12, 10, 12, 10)
        user_layout.setSpacing(4)

        lbl_uname = QLabel(self.user.username)
        lbl_uname.setStyleSheet("font-weight: 700; color: #ffffff;")
        lbl_email = QLabel(self.user.email)
        lbl_email.setObjectName("subtitle")
        lbl_email.setWordWrap(True)
        user_layout.addWidget(lbl_uname)
        user_layout.addWidget(lbl_email)

        btn_logout = QPushButton("Cerrar sesión")
        btn_logout.setObjectName("btn_danger")
        btn_logout.setFixedHeight(32)
        btn_logout.clicked.connect(self._handle_logout)
        user_layout.addSpacing(6)
        user_layout.addWidget(btn_logout)

        side_layout.addWidget(user_frame)
        main_layout.addWidget(sidebar)

        # ── 2. Main Stacked Views ───────────────────────────────────────────
        self.stack = QStackedWidget()
        self.view_dashboard = DashboardView(self.user, navigate_cb=self.switch_page)
        self.view_current = CurrentMovementsView(self.user, on_data_changed=self._update_badges)
        self.view_history = HistoryView(self.user, on_data_changed=self._update_badges)
        self.view_planned = PlannedExpensesView(self.user, on_user_updated=self._reload_user)
        self.view_debts = InstallmentsView(self.user)
        self.view_accounts = AccountsView(self.user)
        self.view_emails = EmailSyncView(
            self.user,
            on_sync_completed=self._on_email_synced,
            navigate_cb=self.switch_page,
        )

        self.stack.addWidget(self.view_dashboard)
        self.stack.addWidget(self.view_current)
        self.stack.addWidget(self.view_history)
        self.stack.addWidget(self.view_planned)
        self.stack.addWidget(self.view_debts)
        self.stack.addWidget(self.view_accounts)
        self.stack.addWidget(self.view_emails)

        main_layout.addWidget(self.stack, 1)

        self.switch_page(self.PAGE_DASHBOARD)

    def _reload_user(self):
        db = SessionLocal()
        try:
            fresh = get_user_by_id(db, self.user.id)
            if fresh:
                db.expunge(fresh)
                self.user = fresh
                for i in range(self.stack.count()):
                    w = self.stack.widget(i)
                    if hasattr(w, "user"):
                        w.user = fresh
        finally:
            db.close()

    def _update_badges(self):
        db = SessionLocal()
        try:
            pending_count = get_transaction_count(db, self.user.id, status_filter="PENDING")
        finally:
            db.close()

        base = self._base_nav_labels[self.PAGE_CURRENT]
        if pending_count > 0:
            self.nav_buttons[self.PAGE_CURRENT].setText(f"{base}  ({pending_count})")
        else:
            self.nav_buttons[self.PAGE_CURRENT].setText(base)

    def _on_email_synced(self):
        self._update_badges()

    def switch_page(self, index: int):
        self._reload_user()
        self.stack.setCurrentIndex(index)
        for i, btn in enumerate(self.nav_buttons):
            btn.setChecked(i == index)
        self._update_badges()

        current_widget = self.stack.currentWidget()
        if hasattr(current_widget, "refresh"):
            current_widget.refresh()

    def _handle_logout(self):
        reply = QMessageBox.question(
            self,
            "Cerrar sesión",
            "¿Cerrar tu sesión actual?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            clear_remembered_session()
            self.logout_requested.emit()
            self.close()
