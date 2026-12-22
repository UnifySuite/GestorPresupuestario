"""
Main Window — Structure 5 (Focus Deck + Floating Bottom Pill Dock).
Features minimal top bar, Light/Dark animated toggle switch, centered smooth-fading stage,
floating bottom dock with pending counter, and toast feedback banner.
"""
from datetime import date

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtGui import QColor, QKeySequence, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QMainWindow,
    QPushButton,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.config import settings
from db.database import SessionLocal
from models.models import User
from services.auth_service import clear_remembered_session, get_user_by_id
from services.transaction_service import get_transaction_count
from ui.accounts_view import AccountsView
from ui.animations import AnimatedStack, ThemeToggleSwitch, ToastBanner
from ui.dashboard_view import DashboardView
from ui.email_sync_view import EmailSyncView
from ui.installments_view import InstallmentsView
from ui.login_dialog import ProfileSettingsDialog
from ui.planned_expenses_view import PlannedExpensesView
from ui.styles import get_stylesheet, load_theme_mode, save_theme_mode
from ui.transactions_view import CurrentMovementsView, HistoryView

_MONTH_NAMES = [
    "", "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
    "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre",
]


class MainWindow(QMainWindow):
    lock_requested = pyqtSignal(int)

    PAGE_CLASSIFY = 0
    PAGE_DASHBOARD = 1
    PAGE_HISTORY = 2
    PAGE_PLANNED = 3
    PAGE_DEBTS = 4
    PAGE_ACCOUNTS = 5
    PAGE_EMAILS = 6

    def __init__(self, current_user: User):
        super().__init__()
        self.user = current_user
        self._theme_mode = load_theme_mode()

        self.setWindowTitle(
            f"{settings.APP_DISPLAY_NAME} — {self.user.username} ({self.user.currency_code})"
        )
        self.resize(1140, 780)
        self.setMinimumSize(940, 660)
        self._apply_theme(self._theme_mode, refresh_views=False)

        central = QWidget()
        self.setCentralWidget(central)
        root_layout = QVBoxLayout(central)
        root_layout.setContentsMargins(0, 0, 0, 18)
        root_layout.setSpacing(0)

        # ── 1. Minimal Centered Top Bar ─────────────────────────────────────
        topbar_outer = QFrame()
        topbar_outer.setObjectName("topbar")
        tb_outer_lay = QHBoxLayout(topbar_outer)
        tb_outer_lay.setContentsMargins(24, 16, 24, 10)

        tb_inner = QWidget()
        tb_inner.setMaximumWidth(1000)
        tb_lay = QHBoxLayout(tb_inner)
        tb_lay.setContentsMargins(0, 0, 0, 0)
        tb_lay.setSpacing(10)

        lbl_brand = QLabel(settings.APP_DISPLAY_NAME)
        lbl_brand.setStyleSheet("font-size: 16px; font-weight: 800;")
        tb_lay.addWidget(lbl_brand)

        today = date.today()
        lbl_month = QLabel(f"{_MONTH_NAMES[today.month]} {today.year}")
        lbl_month.setObjectName("pill_info")
        tb_lay.addWidget(lbl_month)

        btn_user = QPushButton(f"{self.user.username} · {self.user.currency_code}")
        btn_user.setObjectName("pill_btn")
        btn_user.setToolTip("Perfil, recuerdo y seguridad")
        btn_user.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_user.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        btn_user.clicked.connect(self._open_profile_settings)
        tb_lay.addWidget(btn_user)

        tb_lay.addStretch()

        btn_sync = QPushButton("Sincronizar")
        btn_sync.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        btn_sync.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_sync.clicked.connect(lambda: self.switch_page(self.PAGE_EMAILS))
        tb_lay.addWidget(btn_sync)

        self.theme_switch = ThemeToggleSwitch(is_light=(self._theme_mode == "light"))
        self.theme_switch.toggled.connect(self._on_theme_toggled)
        tb_lay.addWidget(self.theme_switch)

        btn_lock = QPushButton("Bloquear")
        btn_lock.setToolTip("Bloquear acceso (Ctrl+L)")
        btn_lock.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        btn_lock.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_lock.clicked.connect(self._handle_lock)
        tb_lay.addWidget(btn_lock)

        # Quick lock shortcut
        QShortcut(QKeySequence("Ctrl+L"), self, activated=self._handle_lock)

        tb_outer_lay.addStretch()
        tb_outer_lay.addWidget(tb_inner, 1)
        tb_outer_lay.addStretch()
        root_layout.addWidget(topbar_outer)

        # ── 2. Centered Animated Main Stage ─────────────────────────────────
        stage_row = QHBoxLayout()
        stage_row.setContentsMargins(24, 4, 24, 12)

        self.stack = AnimatedStack()
        self.stack.setMaximumWidth(1000)

        self.view_classify = CurrentMovementsView(
            self.user,
            on_data_changed=self._update_badges,
            navigate_cb=self.switch_page,
            notify_cb=self.show_toast,
        )
        self.view_dashboard = DashboardView(
            self.user,
            navigate_cb=self.switch_page,
            notify_cb=self.show_toast,
        )
        self.view_history = HistoryView(
            self.user,
            on_data_changed=self._update_badges,
            notify_cb=self.show_toast,
        )
        self.view_planned = PlannedExpensesView(
            self.user,
            on_user_updated=self._reload_user,
            notify_cb=self.show_toast,
        )
        self.view_debts = InstallmentsView(
            self.user,
            notify_cb=self.show_toast,
        )
        self.view_accounts = AccountsView(
            self.user,
            notify_cb=self.show_toast,
        )
        self.view_emails = EmailSyncView(
            self.user,
            on_sync_completed=self._on_email_synced,
            navigate_cb=self.switch_page,
            notify_cb=self.show_toast,
        )

        self.stack.addWidget(self.view_classify)
        self.stack.addWidget(self.view_dashboard)
        self.stack.addWidget(self.view_history)
        self.stack.addWidget(self.view_planned)
        self.stack.addWidget(self.view_debts)
        self.stack.addWidget(self.view_accounts)
        self.stack.addWidget(self.view_emails)

        stage_row.addStretch()
        stage_row.addWidget(self.stack, 1)
        stage_row.addStretch()
        root_layout.addLayout(stage_row, 1)

        # ── 3. Floating Bottom Pill Dock ────────────────────────────────────
        dock_row = QHBoxLayout()
        dock_row.setContentsMargins(16, 4, 16, 0)
        dock_row.addStretch()

        self.dock_frame = QFrame()
        self.dock_frame.setObjectName("dock")
        shadow = QGraphicsDropShadowEffect(self.dock_frame)
        shadow.setBlurRadius(28)
        shadow.setOffset(0, 8)
        shadow.setColor(QColor(0, 0, 0, 95))
        self.dock_frame.setGraphicsEffect(shadow)

        dock_lay = QHBoxLayout(self.dock_frame)
        dock_lay.setContentsMargins(8, 6, 8, 6)
        dock_lay.setSpacing(4)

        self.dock_buttons: list[QPushButton] = []
        self._base_dock_labels = [
            "Clasificar",
            "Resumen",
            "Histórico",
            "Plan de Gastos",
            "Deudas",
            "Tarjetas",
            "Correos",
        ]

        for idx, label in enumerate(self._base_dock_labels):
            btn = QPushButton(label)
            btn.setObjectName("dock_btn")
            btn.setCheckable(True)
            btn.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda _, i=idx: self.switch_page(i))
            dock_lay.addWidget(btn)
            self.dock_buttons.append(btn)

        dock_row.addWidget(self.dock_frame)
        dock_row.addStretch()
        root_layout.addLayout(dock_row)

        # Toast banner overlay
        self.toast = ToastBanner(self)

        # Default start page: Resumen (with live badge on Clasificar)
        self._update_badges()
        self.switch_page(self.PAGE_DASHBOARD, animate=False)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "toast") and self.toast.isVisible():
            self.toast._reposition()

    def show_toast(self, message: str):
        if hasattr(self, "toast"):
            self.toast.show_message(message)

    def _on_theme_toggled(self, is_light: bool):
        mode = "light" if is_light else "dark"
        save_theme_mode(mode)
        self._apply_theme(mode, refresh_views=True)
        self.show_toast("Modo Claro activado" if is_light else "Modo Oscuro activado")

    def _apply_theme(self, mode: str, refresh_views: bool = True):
        self._theme_mode = mode
        qss = get_stylesheet(mode)
        app = QApplication.instance()
        if app is not None:
            app.setStyleSheet(qss)
        self.setStyleSheet(qss)

        if refresh_views and hasattr(self, "stack"):
            current = self.stack.currentWidget()
            if current and hasattr(current, "refresh"):
                current.refresh()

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
        if not hasattr(self, "dock_buttons") or not self.dock_buttons:
            return
        db = SessionLocal()
        try:
            pending_count = get_transaction_count(db, self.user.id, status_filter="PENDING")
        finally:
            db.close()

        base = self._base_dock_labels[self.PAGE_CLASSIFY]
        if pending_count > 0:
            self.dock_buttons[self.PAGE_CLASSIFY].setText(f"{base} ({pending_count})")
        else:
            self.dock_buttons[self.PAGE_CLASSIFY].setText(base)

    def _on_email_synced(self):
        self._update_badges()

    def switch_page(self, index: int, animate: bool = True):
        self._reload_user()
        if animate:
            self.stack.setCurrentIndexAnimated(index)
        else:
            self.stack.setCurrentIndex(index)

        for i, btn in enumerate(self.dock_buttons):
            btn.setChecked(i == index)
        self._update_badges()

        current_widget = self.stack.currentWidget()
        if hasattr(current_widget, "refresh"):
            current_widget.refresh()

    def _open_profile_settings(self):
        self._reload_user()
        dlg = ProfileSettingsDialog(self.user, parent=self)
        if dlg.exec() == ProfileSettingsDialog.DialogCode.Accepted:
            if dlg.profile_deleted:
                self.hide()
                self.lock_requested.emit(0)
                self.close()
                return
            self._reload_user()
            if dlg.data_imported:
                self._update_badges()
                current = self.stack.currentWidget()
                if current and hasattr(current, "refresh"):
                    current.refresh()
            if dlg.status_message:
                self.show_toast(dlg.status_message)

    def _handle_lock(self):
        clear_remembered_session()
        self.hide()
        self.lock_requested.emit(self.user.id)
        self.close()
