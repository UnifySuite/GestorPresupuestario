"""
Design 3 Login — Lateral Profile Rail + Clean Stage (Local Profile + PIN auth).
Includes:
- Remembered profile rail + "Olvidar perfil" (hides from start screen without deleting data)
- Manual "Entrar por nombre" for hidden profiles
- Local profile creation (no email) + one-time Recovery Code
- Recovery-code PIN reset ("¿Olvidaste tu PIN?")
- In-account ProfileSettingsDialog (remember controls, Change PIN, Recovery Code, Delete Profile)
"""
from datetime import date
import re

from PyQt6.QtCore import QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from core.config import settings
from core.currencies import list_currencies
from core.exceptions import HTTPException
from db.database import SessionLocal
from models.models import User
from services.auth_service import (
    change_profile_pin,
    clear_remembered_session,
    create_local_profile,
    delete_local_profile,
    generate_recovery_code,
    get_user_by_id,
    has_any_profiles,
    is_session_remembered_for,
    list_remembered_profiles,
    reset_pin_with_recovery_code,
    save_remembered_session,
    set_profile_login_visibility,
    verify_profile_pin,
    verify_username_pin,
)
from services.export_service import (
    export_user_backup_json,
    export_user_csv,
    export_user_excel,
    import_user_backup_json,
)
from ui.animations import AnimatedStack, FlowLayout
from ui.styles import get_palette, get_stylesheet, load_theme_mode


def _make_eye_icon(color_hex: str, visible: bool) -> QIcon:
    """Draw a clean vector eye / eye-off icon using QPainter (zero emojis)."""
    pm = QPixmap(18, 18)
    pm.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pm)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    pen = QPen(QColor(color_hex))
    pen.setWidthF(1.7)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(pen)

    painter.drawArc(QRectF(2.0, 4.5, 14.0, 9.0), 0 * 16, 180 * 16)
    painter.drawArc(QRectF(2.0, 4.5, 14.0, 9.0), 180 * 16, 180 * 16)
    painter.drawEllipse(QRectF(7.0, 7.0, 4.0, 4.0))
    if visible:
        painter.drawLine(3, 15, 15, 3)
    painter.end()
    return QIcon(pm)


def _attach_eye_toggle(line_edit: QLineEdit) -> QHBoxLayout:
    """Pair a password QLineEdit with a clean vector show/hide button."""
    row = QHBoxLayout()
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(6)
    row.addWidget(line_edit, 1)

    p = get_palette(load_theme_mode())
    btn = QPushButton("")
    btn.setObjectName("btn_icon_eye")
    btn.setCheckable(True)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    btn.setToolTip("Mostrar u ocultar PIN")
    btn.setIconSize(QSize(16, 16))
    btn.setIcon(_make_eye_icon(p["muted"], visible=False))

    def _toggle(checked: bool):
        line_edit.setEchoMode(
            QLineEdit.EchoMode.Normal if checked else QLineEdit.EchoMode.Password
        )
        pal = get_palette(load_theme_mode())
        btn.setIcon(_make_eye_icon(pal["accent"] if checked else pal["muted"], visible=checked))

    btn.toggled.connect(_toggle)
    row.addWidget(btn)
    return row


class _RailLogoIcon(QWidget):
    """Minimal vector wallet/card brand icon drawn crisply on any DPI."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(28, 28)

    def paintEvent(self, _event):
        p = get_palette(load_theme_mode())
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(p["accent"]))
        painter.drawRoundedRect(0, 0, 28, 28, 8, 8)

        pen = QPen(QColor("#FFFFFF"))
        pen.setWidthF(1.7)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(6.5, 8.5, 15.0, 11.0), 2.5, 2.5)
        painter.drawLine(7, 12, 21, 12)


class _RailProfileCard(QFrame):
    """Clickable remembered-profile row in the left rail."""

    clicked = pyqtSignal(int)

    def __init__(self, user: User, active: bool = False, parent=None):
        super().__init__(parent)
        self.user_id = user.id
        self.setObjectName("rail_user_card")
        self.setProperty("active", "true" if active else "false")
        self.setFixedHeight(50)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 7, 10, 7)
        lay.setSpacing(10)

        initials = (user.username.strip()[:2] or "US").upper()
        avatar = QLabel(initials)
        avatar.setObjectName("rail_avatar")
        avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        avatar.setFixedSize(30, 30)
        avatar.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        lay.addWidget(avatar)

        meta = QVBoxLayout()
        meta.setContentsMargins(0, 0, 0, 0)
        meta.setSpacing(1)

        lbl_name = QLabel(user.username)
        lbl_name.setStyleSheet("font-size: 13px; font-weight: 700;")
        lbl_name.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        meta.addWidget(lbl_name)

        lbl_cur = QLabel(user.currency_code)
        lbl_cur.setObjectName("subtitle")
        lbl_cur.setStyleSheet("font-size: 11px;")
        lbl_cur.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        meta.addWidget(lbl_cur)

        lay.addLayout(meta, 1)

    def set_active(self, active: bool):
        self.setProperty("active", "true" if active else "false")
        self.style().unpolish(self)
        self.style().polish(self)

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.clicked.emit(self.user_id)
        super().mousePressEvent(event)


class RecoveryCodeDialog(QDialog):
    """Displays a generated one-time recovery code with a copy button."""

    def __init__(
        self,
        username: str,
        code: str,
        title: str = "Código de recuperación",
        subtitle: str = "Guárdalo en un lugar seguro. Te permite restablecer tu PIN si lo olvidas.",
        parent=None,
    ):
        super().__init__(parent)
        self.code = code
        self.setWindowTitle(f"{title} — {username}")
        self.setMinimumWidth(460)
        self.resize(470, 280)
        self.setStyleSheet(get_stylesheet(load_theme_mode()))
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowType.WindowContextHelpButtonHint)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 20)
        root.setSpacing(12)

        lbl_title = QLabel(title)
        lbl_title.setObjectName("section_title")
        root.addWidget(lbl_title)

        lbl_sub = QLabel(subtitle)
        lbl_sub.setObjectName("subtitle")
        lbl_sub.setWordWrap(True)
        root.addWidget(lbl_sub)

        box = QFrame()
        box.setObjectName("inner_panel")
        box_lay = QVBoxLayout(box)
        box_lay.setContentsMargins(16, 14, 16, 14)

        lbl_code = QLabel(code)
        lbl_code.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lbl_code.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lbl_code.setStyleSheet(
            "font-family: Consolas, 'Courier New', monospace; "
            "font-size: 20px; font-weight: 800; letter-spacing: 2px;"
        )
        box_lay.addWidget(lbl_code)
        root.addWidget(box)

        lbl_note = QLabel("Solo se muestra esta vez. Si lo pierdes, puedes generar uno nuevo dentro de tu perfil.")
        lbl_note.setObjectName("subtitle")
        lbl_note.setWordWrap(True)
        root.addWidget(lbl_note)

        root.addStretch()

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        self.btn_copy = QPushButton("Copiar código")
        self.btn_copy.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.btn_copy.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_copy.clicked.connect(self._copy_code)
        btn_row.addWidget(self.btn_copy)

        btn_row.addStretch()

        btn_ok = QPushButton("Ya lo guardé")
        btn_ok.setObjectName("btn_primary")
        btn_ok.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        btn_ok.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_ok.clicked.connect(self.accept)
        btn_row.addWidget(btn_ok)

        root.addLayout(btn_row)

    def _copy_code(self):
        cb = QApplication.clipboard()
        if cb is not None:
            cb.setText(self.code)
        self.btn_copy.setText("Copiado")


class LoginDialog(QDialog):
    """Design 3: Left Profile Rail + Clean Right Stage."""

    PAGE_UNLOCK = 0
    PAGE_MANUAL = 1
    PAGE_CREATE = 2
    PAGE_RECOVER = 3

    def __init__(self, locked_user_id: int | None = None, parent=None):
        super().__init__(parent)
        self.locked_user_id = locked_user_id
        self.authenticated_user = None
        self._selected_user_id: int | None = None
        self._remembered_profiles: list[User] = []
        self._rail_cards: list[_RailProfileCard] = []
        self._has_any_profiles = False

        self.setWindowTitle(f"{settings.APP_DISPLAY_NAME} — Acceso")
        self.setMinimumSize(780, 510)
        self.resize(820, 540)
        self.setStyleSheet(get_stylesheet(load_theme_mode()))
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowType.WindowContextHelpButtonHint)

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ── Left Rail ───────────────────────────────────────────────────────
        self.rail = QFrame()
        self.rail.setObjectName("auth_rail")
        self.rail.setFixedWidth(276)
        rail_lay = QVBoxLayout(self.rail)
        rail_lay.setContentsMargins(16, 22, 16, 18)
        rail_lay.setSpacing(10)

        # Brand Header
        brand_row = QHBoxLayout()
        brand_row.setContentsMargins(4, 0, 4, 4)
        brand_row.setSpacing(10)
        brand_row.addWidget(_RailLogoIcon())
        lbl_brand = QLabel(settings.APP_DISPLAY_NAME)
        lbl_brand.setStyleSheet("font-size: 13.5px; font-weight: 800;")
        lbl_brand.setWordWrap(True)
        brand_row.addWidget(lbl_brand, 1)
        rail_lay.addLayout(brand_row)

        sep_top = QFrame()
        sep_top.setObjectName("rail_sep")
        rail_lay.addWidget(sep_top)

        lbl_rail_sec = QLabel("Perfiles recordados")
        lbl_rail_sec.setObjectName("metric_lbl")
        lbl_rail_sec.setContentsMargins(4, 4, 4, 0)
        rail_lay.addWidget(lbl_rail_sec)

        self.rail_scroll = QScrollArea()
        self.rail_scroll.setWidgetResizable(True)
        self.rail_scroll.setFrameShape(QFrame.Shape.NoFrame)

        self.rail_list_widget = QWidget()
        self.rail_list_widget.setObjectName("clear_panel")
        self.rail_list_lay = QVBoxLayout(self.rail_list_widget)
        self.rail_list_lay.setContentsMargins(0, 0, 2, 0)
        self.rail_list_lay.setSpacing(5)
        self.rail_scroll.setWidget(self.rail_list_widget)
        rail_lay.addWidget(self.rail_scroll, 1)

        sep_bot = QFrame()
        sep_bot.setObjectName("rail_sep")
        rail_lay.addWidget(sep_bot)

        # Rail Bottom Navigation
        self.rail_nav_group = QButtonGroup(self)
        self.rail_nav_group.setExclusive(False)

        self.btn_nav_manual = QPushButton("Entrar por nombre")
        self.btn_nav_manual.setObjectName("rail_nav")
        self.btn_nav_manual.setCheckable(True)
        self.btn_nav_manual.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nav_manual.clicked.connect(lambda: self._open_manual_page())
        rail_lay.addWidget(self.btn_nav_manual)

        self.btn_nav_create = QPushButton("+ Nuevo perfil")
        self.btn_nav_create.setObjectName("rail_nav")
        self.btn_nav_create.setCheckable(True)
        self.btn_nav_create.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nav_create.clicked.connect(self._open_create_page)
        rail_lay.addWidget(self.btn_nav_create)

        self.btn_nav_recover = QPushButton("¿Olvidaste tu PIN?")
        self.btn_nav_recover.setObjectName("rail_nav")
        self.btn_nav_recover.setCheckable(True)
        self.btn_nav_recover.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_nav_recover.clicked.connect(self._open_recover_page)
        rail_lay.addWidget(self.btn_nav_recover)

        root.addWidget(self.rail)

        # ── Right Stage ─────────────────────────────────────────────────────
        self.stage = QFrame()
        self.stage.setObjectName("auth_stage")
        stage_outer = QVBoxLayout(self.stage)
        stage_outer.setContentsMargins(42, 32, 42, 28)
        stage_outer.setSpacing(12)

        # Unified stage notification / error banner
        self.stage_banner = QLabel("")
        self.stage_banner.setWordWrap(True)
        self.stage_banner.setVisible(False)
        stage_outer.addWidget(self.stage_banner)

        self.stack = AnimatedStack()
        self.page_unlock = self._build_unlock_page()
        self.page_manual = self._build_manual_page()
        self.page_create = self._build_create_page()
        self.page_recover = self._build_recover_page()

        self.stack.addWidget(self.page_unlock)
        self.stack.addWidget(self.page_manual)
        self.stack.addWidget(self.page_create)
        self.stack.addWidget(self.page_recover)

        stage_outer.addWidget(self.stack, 1)
        root.addWidget(self.stage, 1)

        self._load_profiles(animate=False)

    # ── Stage Pages ─────────────────────────────────────────────────────────
    def _build_unlock_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("clear_panel")
        vbox = QVBoxLayout(page)
        vbox.setContentsMargins(0, 0, 0, 0)
        vbox.setSpacing(12)

        vbox.addStretch(1)

        badge_row = QHBoxLayout()
        badge_row.setSpacing(8)
        self.lbl_unlock_badge = QLabel("Perfil local")
        self.lbl_unlock_badge.setObjectName("pill_info")
        badge_row.addWidget(self.lbl_unlock_badge)

        btn_help = QPushButton("?")
        btn_help.setObjectName("btn_help")
        btn_help.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_help.setToolTip("Control de recuerdo y privacidad")
        btn_help.clicked.connect(self._show_remember_help)
        badge_row.addWidget(btn_help)
        badge_row.addStretch()
        vbox.addLayout(badge_row)

        self.lbl_unlock_greeting = QLabel("Desbloquear perfil")
        self.lbl_unlock_greeting.setObjectName("title")
        vbox.addWidget(self.lbl_unlock_greeting)

        lbl_sub = QLabel("Ingresa tu PIN para acceder a tus cuentas, movimientos y presupuestos.")
        lbl_sub.setObjectName("subtitle")
        lbl_sub.setWordWrap(True)
        vbox.addWidget(lbl_sub)

        vbox.addSpacing(4)
        lbl_pin = QLabel("PIN o clave")
        lbl_pin.setObjectName("metric_lbl")
        vbox.addWidget(lbl_pin)

        self.pin_input = QLineEdit()
        self.pin_input.setEchoMode(QLineEdit.EchoMode.Password)
        self.pin_input.setPlaceholderText("Ingresa tu PIN o clave")
        self.pin_input.returnPressed.connect(self._handle_unlock)
        self.pin_input.textChanged.connect(lambda: self._clear_banner())
        vbox.addLayout(_attach_eye_toggle(self.pin_input))

        self.chk_remember_unlock = QCheckBox("Recordar sesión automática en este equipo")
        self.chk_remember_unlock.setChecked(True)
        vbox.addWidget(self.chk_remember_unlock)

        vbox.addSpacing(4)
        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)

        self.btn_unlock = QPushButton("Desbloquear")
        self.btn_unlock.setObjectName("btn_primary")
        self.btn_unlock.setMinimumHeight(42)
        self.btn_unlock.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_unlock.clicked.connect(self._handle_unlock)
        btn_row.addWidget(self.btn_unlock, 1)

        self.btn_forget = QPushButton("Olvidar perfil")
        self.btn_forget.setMinimumHeight(42)
        self.btn_forget.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.btn_forget.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_forget.setToolTip("Quitar este perfil de la barra lateral sin borrar datos")
        self.btn_forget.clicked.connect(self._forget_selected_profile)
        btn_row.addWidget(self.btn_forget)

        vbox.addLayout(btn_row)
        vbox.addStretch(2)
        return page

    def _build_manual_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("clear_panel")
        vbox = QVBoxLayout(page)
        vbox.setContentsMargins(0, 0, 0, 0)
        vbox.setSpacing(11)

        vbox.addStretch(1)

        badge_row = QHBoxLayout()
        lbl_badge = QLabel("Acceso manual")
        lbl_badge.setObjectName("pill_info")
        badge_row.addWidget(lbl_badge)
        badge_row.addStretch()
        vbox.addLayout(badge_row)

        lbl_head = QLabel("Entrar por nombre")
        lbl_head.setObjectName("title")
        vbox.addWidget(lbl_head)

        lbl_sub = QLabel("Accede a un perfil oculto o que quitaste del panel lateral.")
        lbl_sub.setObjectName("subtitle")
        lbl_sub.setWordWrap(True)
        vbox.addWidget(lbl_sub)

        vbox.addSpacing(4)
        lbl_n = QLabel("Nombre del perfil")
        lbl_n.setObjectName("metric_lbl")
        vbox.addWidget(lbl_n)
        self.manual_name = QLineEdit()
        self.manual_name.setPlaceholderText("Ej. Alan")
        self.manual_name.textChanged.connect(lambda: self._clear_banner())
        vbox.addWidget(self.manual_name)

        lbl_p = QLabel("PIN o clave")
        lbl_p.setObjectName("metric_lbl")
        vbox.addWidget(lbl_p)
        self.manual_pin = QLineEdit()
        self.manual_pin.setEchoMode(QLineEdit.EchoMode.Password)
        self.manual_pin.setPlaceholderText("Ingresa tu PIN o clave")
        self.manual_pin.returnPressed.connect(self._handle_manual_login)
        self.manual_pin.textChanged.connect(lambda: self._clear_banner())
        vbox.addLayout(_attach_eye_toggle(self.manual_pin))

        self.chk_manual_show = QCheckBox("Mostrar este perfil en la barra lateral")
        self.chk_manual_show.setChecked(True)
        vbox.addWidget(self.chk_manual_show)

        self.chk_manual_session = QCheckBox("Recordar sesión automática en este equipo")
        self.chk_manual_session.setChecked(True)
        vbox.addWidget(self.chk_manual_session)

        vbox.addSpacing(4)
        btn_enter = QPushButton("Entrar")
        btn_enter.setObjectName("btn_primary")
        btn_enter.setMinimumHeight(42)
        btn_enter.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_enter.clicked.connect(self._handle_manual_login)
        vbox.addWidget(btn_enter)

        vbox.addStretch(2)
        return page

    def _build_create_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("clear_panel")
        vbox = QVBoxLayout(page)
        vbox.setContentsMargins(0, 0, 0, 0)
        vbox.setSpacing(10)

        vbox.addStretch(1)

        badge_row = QHBoxLayout()
        lbl_badge = QLabel("Sin correo")
        lbl_badge.setObjectName("pill_info")
        badge_row.addWidget(lbl_badge)
        badge_row.addStretch()
        vbox.addLayout(badge_row)

        lbl_head = QLabel("Crear nuevo perfil")
        lbl_head.setObjectName("title")
        vbox.addWidget(lbl_head)

        lbl_sub = QLabel("Solo necesitas nombre y PIN. Se generará un código de respaldo local.")
        lbl_sub.setObjectName("subtitle")
        lbl_sub.setWordWrap(True)
        vbox.addWidget(lbl_sub)

        lbl_n = QLabel("Nombre")
        lbl_n.setObjectName("metric_lbl")
        vbox.addWidget(lbl_n)
        self.reg_name = QLineEdit()
        self.reg_name.setPlaceholderText("Ej. Alan")
        self.reg_name.textChanged.connect(lambda: self._clear_banner())
        vbox.addWidget(self.reg_name)

        pin_row = QHBoxLayout()
        pin_row.setSpacing(10)

        col_p1 = QVBoxLayout()
        col_p1.setSpacing(5)
        l1 = QLabel("PIN o clave")
        l1.setObjectName("metric_lbl")
        col_p1.addWidget(l1)
        self.reg_pin = QLineEdit()
        self.reg_pin.setEchoMode(QLineEdit.EchoMode.Password)
        self.reg_pin.setPlaceholderText("Mín. 4 caracteres")
        self.reg_pin.textChanged.connect(lambda: self._clear_banner())
        col_p1.addLayout(_attach_eye_toggle(self.reg_pin))
        pin_row.addLayout(col_p1, 1)

        col_p2 = QVBoxLayout()
        col_p2.setSpacing(5)
        l2 = QLabel("Confirmar PIN")
        l2.setObjectName("metric_lbl")
        col_p2.addWidget(l2)
        self.reg_pin_confirm = QLineEdit()
        self.reg_pin_confirm.setEchoMode(QLineEdit.EchoMode.Password)
        self.reg_pin_confirm.setPlaceholderText("Repite tu PIN")
        self.reg_pin_confirm.returnPressed.connect(self._handle_create)
        self.reg_pin_confirm.textChanged.connect(lambda: self._clear_banner())
        col_p2.addLayout(_attach_eye_toggle(self.reg_pin_confirm))
        pin_row.addLayout(col_p2, 1)
        vbox.addLayout(pin_row)

        meta_row = QHBoxLayout()
        meta_row.setSpacing(10)

        col_cur = QVBoxLayout()
        col_cur.setSpacing(5)
        lc = QLabel("Moneda")
        lc.setObjectName("metric_lbl")
        col_cur.addWidget(lc)
        self.reg_currency = QComboBox()
        self.reg_currency.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        for cur in list_currencies():
            self.reg_currency.addItem(f"{cur['code']} — {cur['name']}", cur["code"])
        col_cur.addWidget(self.reg_currency)
        meta_row.addLayout(col_cur, 1)

        col_inc = QVBoxLayout()
        col_inc.setSpacing(5)
        li = QLabel("Sueldo (opcional)")
        li.setObjectName("metric_lbl")
        col_inc.addWidget(li)
        self.reg_income = QDoubleSpinBox()
        self.reg_income.setRange(0, 500_000_000)
        self.reg_income.setDecimals(0)
        self.reg_income.setSingleStep(50_000)
        self.reg_income.setPrefix("$ ")
        col_inc.addWidget(self.reg_income)
        meta_row.addLayout(col_inc, 1)
        vbox.addLayout(meta_row)

        self.chk_create_show = QCheckBox("Mostrar este perfil en la barra lateral")
        self.chk_create_show.setChecked(True)
        vbox.addWidget(self.chk_create_show)

        self.chk_remember_create = QCheckBox("Recordar sesión automática en este equipo")
        self.chk_remember_create.setChecked(True)
        vbox.addWidget(self.chk_remember_create)

        vbox.addSpacing(4)
        self.btn_create = QPushButton("Crear perfil")
        self.btn_create.setObjectName("btn_primary")
        self.btn_create.setMinimumHeight(42)
        self.btn_create.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_create.clicked.connect(self._handle_create)
        vbox.addWidget(self.btn_create)

        vbox.addStretch(2)
        return page

    def _build_recover_page(self) -> QWidget:
        page = QWidget()
        page.setObjectName("clear_panel")
        vbox = QVBoxLayout(page)
        vbox.setContentsMargins(0, 0, 0, 0)
        vbox.setSpacing(10)

        vbox.addStretch(1)

        badge_row = QHBoxLayout()
        lbl_badge = QLabel("Recuperación local")
        lbl_badge.setObjectName("pill_info")
        badge_row.addWidget(lbl_badge)
        badge_row.addStretch()
        vbox.addLayout(badge_row)

        lbl_head = QLabel("Restablecer PIN")
        lbl_head.setObjectName("title")
        vbox.addWidget(lbl_head)

        lbl_sub = QLabel("Ingresa tu nombre y código de recuperación para definir un PIN nuevo.")
        lbl_sub.setObjectName("subtitle")
        lbl_sub.setWordWrap(True)
        vbox.addWidget(lbl_sub)

        ln = QLabel("Nombre del perfil")
        ln.setObjectName("metric_lbl")
        vbox.addWidget(ln)
        self.rec_name = QLineEdit()
        self.rec_name.setPlaceholderText("Ej. Alan")
        self.rec_name.textChanged.connect(lambda: self._clear_banner())
        vbox.addWidget(self.rec_name)

        lc = QLabel("Código de recuperación")
        lc.setObjectName("metric_lbl")
        vbox.addWidget(lc)
        self.rec_code = QLineEdit()
        self.rec_code.setPlaceholderText("XXXX-XXXX-XXXX")
        self.rec_code.setStyleSheet("font-family: Consolas, 'Courier New', monospace; letter-spacing: 1px;")
        self.rec_code.textChanged.connect(lambda: self._clear_banner())
        vbox.addWidget(self.rec_code)

        pin_row = QHBoxLayout()
        pin_row.setSpacing(10)

        col_p1 = QVBoxLayout()
        col_p1.setSpacing(5)
        l1 = QLabel("Nuevo PIN")
        l1.setObjectName("metric_lbl")
        col_p1.addWidget(l1)
        self.rec_new_pin = QLineEdit()
        self.rec_new_pin.setEchoMode(QLineEdit.EchoMode.Password)
        self.rec_new_pin.setPlaceholderText("Mín. 4 caracteres")
        self.rec_new_pin.textChanged.connect(lambda: self._clear_banner())
        col_p1.addLayout(_attach_eye_toggle(self.rec_new_pin))
        pin_row.addLayout(col_p1, 1)

        col_p2 = QVBoxLayout()
        col_p2.setSpacing(5)
        l2 = QLabel("Confirmar PIN")
        l2.setObjectName("metric_lbl")
        col_p2.addWidget(l2)
        self.rec_confirm_pin = QLineEdit()
        self.rec_confirm_pin.setEchoMode(QLineEdit.EchoMode.Password)
        self.rec_confirm_pin.setPlaceholderText("Repite el PIN")
        self.rec_confirm_pin.returnPressed.connect(self._handle_recover)
        self.rec_confirm_pin.textChanged.connect(lambda: self._clear_banner())
        col_p2.addLayout(_attach_eye_toggle(self.rec_confirm_pin))
        pin_row.addLayout(col_p2, 1)
        vbox.addLayout(pin_row)

        vbox.addSpacing(4)
        btn_reset = QPushButton("Restablecer PIN")
        btn_reset.setObjectName("btn_primary")
        btn_reset.setMinimumHeight(42)
        btn_reset.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_reset.clicked.connect(self._handle_recover)
        vbox.addWidget(btn_reset)

        vbox.addStretch(2)
        return page

    # ── Profile Loading & Rail Sync ─────────────────────────────────────────
    def _load_profiles(self, animate: bool = False, notice: str = ""):
        self._rail_cards.clear()
        while self.rail_list_lay.count():
            item = self.rail_list_lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

        db = SessionLocal()
        try:
            self._has_any_profiles = has_any_profiles(db)
            self._remembered_profiles = list_remembered_profiles(db)
            for u in self._remembered_profiles:
                db.expunge(u)
        finally:
            db.close()

        self._selected_user_id = None

        if not self._has_any_profiles:
            self.btn_nav_manual.setVisible(False)
            self.btn_nav_recover.setVisible(False)
            lbl_empty = QLabel("Crea tu primer perfil local.")
            lbl_empty.setObjectName("subtitle")
            lbl_empty.setWordWrap(True)
            lbl_empty.setContentsMargins(6, 4, 6, 4)
            self.rail_list_lay.addWidget(lbl_empty)
            self.rail_list_lay.addStretch()
            self._open_create_page(animate=animate)
            return

        self.btn_nav_manual.setVisible(True)
        self.btn_nav_recover.setVisible(True)

        if not self._remembered_profiles:
            lbl_none = QLabel("Sin perfiles fijados")
            lbl_none.setObjectName("subtitle")
            lbl_none.setContentsMargins(6, 4, 6, 4)
            self.rail_list_lay.addWidget(lbl_none)
            self.rail_list_lay.addStretch()
            self._open_manual_page(notice=notice, animate=animate)
            return

        default_id = self._remembered_profiles[0].id
        if self.locked_user_id and any(u.id == self.locked_user_id for u in self._remembered_profiles):
            default_id = self.locked_user_id

        for u in self._remembered_profiles:
            card = _RailProfileCard(u, active=(u.id == default_id))
            card.clicked.connect(self._select_profile)
            self.rail_list_lay.addWidget(card)
            self._rail_cards.append(card)
        self.rail_list_lay.addStretch()

        self._select_profile(default_id, animate=animate)
        if notice:
            self._show_banner(notice, "info")

    def _sync_rail_selection(self, page_index: int):
        self.btn_nav_manual.setChecked(page_index == self.PAGE_MANUAL)
        self.btn_nav_create.setChecked(page_index == self.PAGE_CREATE)
        self.btn_nav_recover.setChecked(page_index == self.PAGE_RECOVER)
        for card in self._rail_cards:
            card.set_active(page_index == self.PAGE_UNLOCK and card.user_id == self._selected_user_id)

    def _switch_page(self, index: int, animate: bool = True):
        if animate:
            self.stack.setCurrentIndexAnimated(index)
        else:
            self.stack.setCurrentIndex(index)
        self._sync_rail_selection(index)

    def _select_profile(self, user_id: int, animate: bool = True):
        self._selected_user_id = user_id
        self._clear_banner()
        user = next((u for u in self._remembered_profiles if u.id == user_id), None)
        if user:
            self.lbl_unlock_greeting.setText(f"Desbloquear {user.username}")
            self.lbl_unlock_badge.setText(f"Perfil local · {user.currency_code}")
        self.pin_input.clear()
        self._switch_page(self.PAGE_UNLOCK, animate=animate)
        QTimer.singleShot(0, self.pin_input.setFocus)

    def _forget_selected_profile(self):
        if not self._selected_user_id:
            return
        user = next((u for u in self._remembered_profiles if u.id == self._selected_user_id), None)
        uname = user.username if user else "el perfil"

        db = SessionLocal()
        try:
            set_profile_login_visibility(db, self._selected_user_id, visible=False)
        finally:
            db.close()

        if self.locked_user_id == self._selected_user_id:
            self.locked_user_id = None
        self.pin_input.clear()
        self._load_profiles(
            animate=True,
            notice=f"Se quitó '{uname}' del panel lateral. Tus datos siguen guardados y puedes entrar por nombre.",
        )

    def _open_manual_page(self, notice: str = "", animate: bool = True):
        self._clear_banner()
        if notice:
            self._show_banner(notice, "info")
        self._switch_page(self.PAGE_MANUAL, animate=animate)
        QTimer.singleShot(0, self.manual_name.setFocus)

    def _open_create_page(self, animate: bool = True):
        self._clear_banner()
        self._switch_page(self.PAGE_CREATE, animate=animate)
        QTimer.singleShot(0, self.reg_name.setFocus)

    def _open_recover_page(self, animate: bool = True):
        self._clear_banner()
        prefill = ""
        if self.stack.currentIndex() == self.PAGE_UNLOCK and self._selected_user_id:
            for u in self._remembered_profiles:
                if u.id == self._selected_user_id:
                    prefill = u.username
                    break
        elif self.stack.currentIndex() == self.PAGE_MANUAL:
            prefill = self.manual_name.text().strip()
        if prefill and not self.rec_name.text().strip():
            self.rec_name.setText(prefill)
        self._switch_page(self.PAGE_RECOVER, animate=animate)
        QTimer.singleShot(0, self.rec_code.setFocus if prefill else self.rec_name.setFocus)

    # ── Stage Banner Helpers ────────────────────────────────────────────────
    def _clear_banner(self):
        self.stage_banner.setVisible(False)
        self.stage_banner.setText("")

    def _show_banner(self, message: str, kind: str = "info"):
        p = get_palette(load_theme_mode())
        if kind == "error":
            fg, bg, bd = p["red"], p["red_soft"], p["red"]
        elif kind == "ok":
            fg, bg, bd = p["green"], p["green_soft"], p["green"]
        else:
            fg, bg, bd = p["accent"], p["accent_soft"], p["accent"]

        self.stage_banner.setStyleSheet(
            f"background-color: {bg}; color: {fg}; border: 1px solid {bd}; "
            f"border-radius: 10px; padding: 9px 12px; font-size: 12px; font-weight: 600;"
        )
        self.stage_banner.setText(message)
        self.stage_banner.setVisible(True)

    def _show_remember_help(self):
        QMessageBox.information(
            self,
            "Control de perfiles recordados",
            "• 'Olvidar perfil' solo quita el perfil de la barra lateral y desactiva su inicio automático; "
            "no borra tus tarjetas ni movimientos.\n"
            "• Puedes volver a entrar cuando quieras desde 'Entrar por nombre'.\n"
            "• Para eliminar un perfil permanentemente, debes ingresar primero y hacerlo "
            "desde tu menú de perfil arriba.",
        )

    # ── Auth Handlers ───────────────────────────────────────────────────────
    def _handle_unlock(self):
        pin = self.pin_input.text().strip()
        if not self._selected_user_id:
            self._show_banner("Selecciona un perfil de la barra lateral.", "error")
            return
        if not pin:
            self._show_banner("Ingresa tu PIN o clave.", "error")
            self.pin_input.setFocus()
            return

        db = SessionLocal()
        try:
            user = verify_profile_pin(db, self._selected_user_id, pin)
            if not user:
                self._show_banner("PIN o clave incorrectos.", "error")
                self.pin_input.selectAll()
                self.pin_input.setFocus()
                return
            if self.chk_remember_unlock.isChecked():
                save_remembered_session(user)
            else:
                clear_remembered_session(only_for_user_id=user.id)
            db.expunge(user)
            self.authenticated_user = user
            self.accept()
        except Exception as e:
            self._show_banner(f"Error al desbloquear: {e}", "error")
        finally:
            db.close()

    def _handle_manual_login(self):
        name = self.manual_name.text().strip()
        pin = self.manual_pin.text().strip()
        if not name or not pin:
            self._show_banner("Ingresa tu nombre de perfil y PIN.", "error")
            return

        db = SessionLocal()
        try:
            user = verify_username_pin(
                db,
                username=name,
                pin=pin,
                remember_in_login=self.chk_manual_show.isChecked(),
            )
            if not user:
                self._show_banner("Nombre o PIN incorrectos.", "error")
                self.manual_pin.selectAll()
                self.manual_pin.setFocus()
                return
            if self.chk_manual_session.isChecked():
                save_remembered_session(user)
            else:
                clear_remembered_session(only_for_user_id=user.id)
            db.expunge(user)
            self.authenticated_user = user
            self.accept()
        except Exception as e:
            self._show_banner(f"Error al ingresar: {e}", "error")
        finally:
            db.close()

    def _handle_create(self):
        name = self.reg_name.text().strip()
        pin = self.reg_pin.text().strip()
        confirm = self.reg_pin_confirm.text().strip()
        currency = self.reg_currency.currentData() or "CLP"
        income = self.reg_income.value()

        if len(name) < 2:
            self._show_banner("Ingresa un nombre de al menos 2 caracteres.", "error")
            self.reg_name.setFocus()
            return
        if len(pin) < 4:
            self._show_banner("El PIN o clave debe tener al menos 4 caracteres.", "error")
            self.reg_pin.setFocus()
            return
        if pin != confirm:
            self._show_banner("Los PIN no coinciden.", "error")
            self.reg_pin_confirm.selectAll()
            self.reg_pin_confirm.setFocus()
            return

        db = SessionLocal()
        try:
            user = create_local_profile(
                db,
                username=name,
                pin=pin,
                currency_code=currency,
                monthly_income=income,
                show_in_login=self.chk_create_show.isChecked(),
            )
            recovery_code = generate_recovery_code(db, user.id, require_pin=False)
            if self.chk_remember_create.isChecked():
                save_remembered_session(user)
            db.expunge(user)
            self.authenticated_user = user
        except HTTPException as e:
            self._show_banner(e.detail, "error")
            return
        except Exception as e:
            self._show_banner(f"No se pudo crear el perfil: {e}", "error")
            return
        finally:
            db.close()

        RecoveryCodeDialog(
            username=self.authenticated_user.username,
            code=recovery_code,
            title="Guarda tu código de recuperación",
            subtitle="Te permitirá restablecer tu PIN si alguna vez lo olvidas.",
            parent=self,
        ).exec()
        self.accept()

    def _handle_recover(self):
        name = self.rec_name.text().strip()
        code = self.rec_code.text().strip()
        new_pin = self.rec_new_pin.text().strip()
        confirm = self.rec_confirm_pin.text().strip()

        if not name or not code:
            self._show_banner("Ingresa tu nombre y código de recuperación.", "error")
            return
        if len(new_pin) < 4:
            self._show_banner("El nuevo PIN debe tener al menos 4 caracteres.", "error")
            self.rec_new_pin.setFocus()
            return
        if new_pin != confirm:
            self._show_banner("Los nuevos PIN no coinciden.", "error")
            self.rec_confirm_pin.selectAll()
            self.rec_confirm_pin.setFocus()
            return

        db = SessionLocal()
        try:
            user, next_code = reset_pin_with_recovery_code(db, name, code, new_pin)
            db.expunge(user)
            self.authenticated_user = user
        except HTTPException as e:
            self._show_banner(e.detail, "error")
            return
        except Exception as e:
            self._show_banner(f"No se pudo restablecer el PIN: {e}", "error")
            return
        finally:
            db.close()

        RecoveryCodeDialog(
            username=self.authenticated_user.username,
            code=next_code,
            title="PIN actualizado — Nuevo código",
            subtitle="Tu PIN fue restablecido. Guarda este nuevo código de recuperación para el futuro.",
            parent=self,
        ).exec()
        self.accept()


class ChangePinDialog(QDialog):
    """Modal dialog to update the current profile's PIN or password."""

    def __init__(self, user_id: int, username: str, parent=None):
        super().__init__(parent)
        self.user_id = user_id
        self.setWindowTitle(f"Cambiar PIN — {username}")
        self.setMinimumWidth(400)
        self.resize(420, 350)
        self.setStyleSheet(get_stylesheet(load_theme_mode()))
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowType.WindowContextHelpButtonHint)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 20)
        root.setSpacing(10)

        lbl_title = QLabel("Cambiar PIN de acceso")
        lbl_title.setObjectName("section_title")
        root.addWidget(lbl_title)

        lbl_sub = QLabel("Define un PIN rápido de 4 a 6 dígitos o una clave local.")
        lbl_sub.setObjectName("subtitle")
        lbl_sub.setWordWrap(True)
        root.addWidget(lbl_sub)

        root.addSpacing(4)
        root.addWidget(QLabel("PIN o clave actual:"))
        self.inp_current = QLineEdit()
        self.inp_current.setEchoMode(QLineEdit.EchoMode.Password)
        self.inp_current.setPlaceholderText("Ingresa tu clave actual")
        self.inp_current.textChanged.connect(lambda: self._set_error(""))
        root.addLayout(_attach_eye_toggle(self.inp_current))

        root.addWidget(QLabel("Nuevo PIN o clave (mín. 4 caracteres):"))
        self.inp_new = QLineEdit()
        self.inp_new.setEchoMode(QLineEdit.EchoMode.Password)
        self.inp_new.setPlaceholderText("Ej. 4829")
        self.inp_new.textChanged.connect(lambda: self._set_error(""))
        root.addLayout(_attach_eye_toggle(self.inp_new))

        root.addWidget(QLabel("Confirmar nuevo PIN:"))
        self.inp_confirm = QLineEdit()
        self.inp_confirm.setEchoMode(QLineEdit.EchoMode.Password)
        self.inp_confirm.setPlaceholderText("Repite el nuevo PIN")
        self.inp_confirm.returnPressed.connect(self._save)
        self.inp_confirm.textChanged.connect(lambda: self._set_error(""))
        root.addLayout(_attach_eye_toggle(self.inp_confirm))

        self.lbl_error = QLabel("")
        self.lbl_error.setWordWrap(True)
        self.lbl_error.setVisible(False)
        root.addWidget(self.lbl_error)

        root.addStretch()

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch()

        btn_cancel = QPushButton("Cancelar")
        btn_cancel.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(btn_cancel)

        btn_save = QPushButton("Guardar PIN")
        btn_save.setObjectName("btn_primary")
        btn_save.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        btn_save.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_save.clicked.connect(self._save)
        btn_row.addWidget(btn_save)

        root.addLayout(btn_row)
        QTimer.singleShot(0, self.inp_current.setFocus)

    def _set_error(self, message: str):
        p = get_palette(load_theme_mode())
        self.lbl_error.setStyleSheet(f"color: {p['red']}; font-size: 12px; font-weight: 600;")
        self.lbl_error.setText(message)
        self.lbl_error.setVisible(bool(message))

    def _save(self):
        current = self.inp_current.text().strip()
        new_pin = self.inp_new.text().strip()
        confirm = self.inp_confirm.text().strip()

        if not current:
            self._set_error("Ingresa tu PIN o clave actual.")
            self.inp_current.setFocus()
            return
        if len(new_pin) < 4:
            self._set_error("El nuevo PIN debe tener al menos 4 caracteres.")
            self.inp_new.setFocus()
            return
        if new_pin != confirm:
            self._set_error("Los nuevos PIN no coinciden.")
            self.inp_confirm.selectAll()
            self.inp_confirm.setFocus()
            return

        db = SessionLocal()
        try:
            change_profile_pin(db, self.user_id, current, new_pin)
            self.accept()
        except HTTPException as e:
            self._set_error(e.detail)
        except Exception as e:
            self._set_error(f"No se pudo actualizar el PIN: {e}")
        finally:
            db.close()


class ConfirmPinDialog(QDialog):
    """Small PIN confirmation dialog for sensitive in-account actions."""

    def __init__(
        self,
        title: str,
        subtitle: str,
        confirm_label: str = "Confirmar",
        danger: bool = False,
        parent=None,
    ):
        super().__init__(parent)
        self.entered_pin = ""
        self.setWindowTitle(title)
        self.setMinimumWidth(440)
        self.resize(460, 230)
        self.setStyleSheet(get_stylesheet(load_theme_mode()))
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowType.WindowContextHelpButtonHint)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 20)
        root.setSpacing(10)

        lbl_t = QLabel(title)
        lbl_t.setObjectName("section_title")
        root.addWidget(lbl_t)

        lbl_s = QLabel(subtitle)
        lbl_s.setObjectName("subtitle")
        lbl_s.setWordWrap(True)
        root.addWidget(lbl_s)

        self.inp_pin = QLineEdit()
        self.inp_pin.setEchoMode(QLineEdit.EchoMode.Password)
        self.inp_pin.setPlaceholderText("Ingresa tu PIN o clave actual")
        self.inp_pin.returnPressed.connect(self._confirm)
        root.addLayout(_attach_eye_toggle(self.inp_pin))

        root.addStretch()

        btn_row = QHBoxLayout()
        btn_row.setSpacing(10)
        btn_row.addStretch()

        btn_cancel = QPushButton("Cancelar")
        btn_cancel.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_cancel.clicked.connect(self.reject)
        btn_row.addWidget(btn_cancel)

        btn_ok = QPushButton(confirm_label)
        btn_ok.setObjectName("btn_danger" if danger else "btn_primary")
        btn_ok.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        btn_ok.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_ok.clicked.connect(self._confirm)
        btn_row.addWidget(btn_ok)

        root.addLayout(btn_row)
        QTimer.singleShot(0, self.inp_pin.setFocus)

    def _confirm(self):
        pin = self.inp_pin.text().strip()
        if not pin:
            self.inp_pin.setFocus()
            return
        self.entered_pin = pin
        self.accept()


class ProfileSettingsDialog(QDialog):
    """
    In-account profile & security settings:
    - Control remember session & start-screen visibility
    - Change PIN & generate/regenerate recovery code
    - Permanent profile deletion (only allowed here after signing in + PIN confirmation)
    """

    def __init__(self, user: User, parent=None):
        super().__init__(parent)
        self.user_id = user.id
        self.username = user.username
        self.profile_deleted = False
        self.data_imported = False
        self.status_message = ""

        self.setWindowTitle(f"Mi perfil — {user.username}")
        self.setMinimumWidth(480)
        self.resize(510, 580)
        self.setStyleSheet(get_stylesheet(load_theme_mode()))
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowType.WindowContextHelpButtonHint)

        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 18)
        root.setSpacing(12)

        lbl_head = QLabel(f"{user.username} · {user.currency_code}")
        lbl_head.setObjectName("title")
        root.addWidget(lbl_head)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)

        body = QWidget()
        body.setObjectName("clear_panel")
        bl = QVBoxLayout(body)
        bl.setContentsMargins(0, 0, 4, 0)
        bl.setSpacing(12)

        # Card 1: Remember controls
        c_rem = QFrame()
        c_rem.setObjectName("card")
        rem_lay = QVBoxLayout(c_rem)
        rem_lay.setContentsMargins(16, 14, 16, 14)
        rem_lay.setSpacing(10)

        lbl_rem = QLabel("Recuerdo en este equipo")
        lbl_rem.setObjectName("section_title")
        rem_lay.addWidget(lbl_rem)

        self.chk_show_login = QCheckBox("Mostrar este perfil en la pantalla de inicio")
        self.chk_show_login.toggled.connect(self._on_show_login_toggled)
        rem_lay.addWidget(self.chk_show_login)

        self.chk_auto_login = QCheckBox("Iniciar sesión automáticamente al abrir la app")
        self.chk_auto_login.toggled.connect(self._on_auto_login_toggled)
        rem_lay.addWidget(self.chk_auto_login)

        bl.addWidget(c_rem)

        # Card 2: Security & Recovery
        c_sec = QFrame()
        c_sec.setObjectName("card")
        sec_lay = QVBoxLayout(c_sec)
        sec_lay.setContentsMargins(16, 14, 16, 14)
        sec_lay.setSpacing(10)

        sec_hdr = QHBoxLayout()
        lbl_sec = QLabel("PIN y recuperación")
        lbl_sec.setObjectName("section_title")
        sec_hdr.addWidget(lbl_sec)
        sec_hdr.addStretch()

        self.lbl_rec_badge = QLabel("")
        sec_hdr.addWidget(self.lbl_rec_badge)
        sec_lay.addLayout(sec_hdr)

        lbl_sec_sub = QLabel("Genera un código de respaldo para restablecer tu PIN si lo olvidas.")
        lbl_sec_sub.setObjectName("subtitle")
        lbl_sec_sub.setWordWrap(True)
        sec_lay.addWidget(lbl_sec_sub)

        sec_btns_w = QWidget()
        sec_btns_w.setObjectName("clear_panel")
        sec_btns = FlowLayout(sec_btns_w, h_spacing=8, v_spacing=6)

        btn_pin = QPushButton("Cambiar PIN")
        btn_pin.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        btn_pin.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_pin.clicked.connect(self._change_pin)
        sec_btns.addWidget(btn_pin)

        self.btn_recovery = QPushButton("Generar código")
        self.btn_recovery.setObjectName("btn_primary")
        self.btn_recovery.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.btn_recovery.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_recovery.clicked.connect(self._generate_recovery)
        sec_btns.addWidget(self.btn_recovery)

        sec_lay.addWidget(sec_btns_w)
        bl.addWidget(c_sec)

        # Card 3: Backup & Export (JSON / Excel / CSV)
        c_exp = QFrame()
        c_exp.setObjectName("card")
        exp_lay = QVBoxLayout(c_exp)
        exp_lay.setContentsMargins(16, 14, 16, 14)
        exp_lay.setSpacing(10)

        lbl_exp = QLabel("Respaldo y exportación")
        lbl_exp.setObjectName("section_title")
        exp_lay.addWidget(lbl_exp)

        lbl_exp_sub = QLabel(
            "Guarda o restaura una copia de esta cuenta (JSON), o exporta reportes en Excel y CSV."
        )
        lbl_exp_sub.setObjectName("subtitle")
        lbl_exp_sub.setWordWrap(True)
        exp_lay.addWidget(lbl_exp_sub)

        exp_btns_w = QWidget()
        exp_btns_w.setObjectName("clear_panel")
        exp_btns = FlowLayout(exp_btns_w, h_spacing=8, v_spacing=8)

        btn_exp_json = QPushButton("Exportar respaldo (.json)")
        btn_exp_json.setObjectName("btn_primary")
        btn_exp_json.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        btn_exp_json.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_exp_json.clicked.connect(self._export_backup_json)
        exp_btns.addWidget(btn_exp_json)

        btn_imp_json = QPushButton("Importar respaldo (.json)")
        btn_imp_json.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        btn_imp_json.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_imp_json.clicked.connect(self._import_backup_json)
        exp_btns.addWidget(btn_imp_json)

        btn_exp_xlsx = QPushButton("Exportar Excel (.xlsx)")
        btn_exp_xlsx.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        btn_exp_xlsx.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_exp_xlsx.clicked.connect(self._export_excel)
        exp_btns.addWidget(btn_exp_xlsx)

        btn_exp_csv = QPushButton("Exportar CSV (.csv)")
        btn_exp_csv.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        btn_exp_csv.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_exp_csv.clicked.connect(self._export_csv)
        exp_btns.addWidget(btn_exp_csv)

        exp_lay.addWidget(exp_btns_w)
        bl.addWidget(c_exp)

        # Card 4: Danger Zone (only inside signed-in profile)
        c_del = QFrame()
        c_del.setObjectName("card")
        del_lay = QVBoxLayout(c_del)
        del_lay.setContentsMargins(16, 14, 16, 14)
        del_lay.setSpacing(10)

        lbl_del = QLabel("Eliminar perfil")
        lbl_del.setObjectName("section_title")
        del_lay.addWidget(lbl_del)

        lbl_del_sub = QLabel(
            "Elimina permanentemente este perfil, tarjetas, movimientos, deudas y correos vinculados."
        )
        lbl_del_sub.setObjectName("subtitle")
        lbl_del_sub.setWordWrap(True)
        del_lay.addWidget(lbl_del_sub)

        btn_del = QPushButton("Eliminar mi perfil")
        btn_del.setObjectName("btn_danger")
        btn_del.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        btn_del.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_del.clicked.connect(self._delete_profile)
        del_lay.addWidget(btn_del)

        bl.addWidget(c_del)
        bl.addStretch()

        scroll.setWidget(body)
        root.addWidget(scroll, 1)

        footer = QHBoxLayout()
        footer.addStretch()
        btn_close = QPushButton("Cerrar")
        btn_close.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        btn_close.setCursor(Qt.CursorShape.PointingHandCursor)
        btn_close.clicked.connect(self.accept)
        footer.addWidget(btn_close)
        root.addLayout(footer)

        self._loading = True
        self._refresh_state()
        self._loading = False

    def _refresh_state(self):
        db = SessionLocal()
        try:
            u = get_user_by_id(db, self.user_id)
            if not u:
                return
            self.chk_show_login.setChecked(bool(u.show_in_login))
            self.chk_auto_login.setChecked(is_session_remembered_for(u.id))

            has_code = bool(u.recovery_code_hash)
            if has_code:
                self.lbl_rec_badge.setText("Código activo")
                self.lbl_rec_badge.setObjectName("pill_success")
                self.btn_recovery.setText("Regenerar código")
            else:
                self.lbl_rec_badge.setText("Sin configurar")
                self.lbl_rec_badge.setObjectName("pill_warn")
                self.btn_recovery.setText("Generar código")
            self.lbl_rec_badge.style().unpolish(self.lbl_rec_badge)
            self.lbl_rec_badge.style().polish(self.lbl_rec_badge)
        finally:
            db.close()

    def _on_show_login_toggled(self, checked: bool):
        if self._loading:
            return
        db = SessionLocal()
        try:
            set_profile_login_visibility(db, self.user_id, visible=checked)
            if not checked:
                self._loading = True
                self.chk_auto_login.setChecked(False)
                self._loading = False
            self.status_message = (
                "Perfil visible en el inicio" if checked else "Perfil ocultado del inicio"
            )
        finally:
            db.close()

    def _on_auto_login_toggled(self, checked: bool):
        if self._loading:
            return
        db = SessionLocal()
        try:
            u = get_user_by_id(db, self.user_id)
            if not u:
                return
            if checked:
                save_remembered_session(u)
                self.status_message = "Inicio automático activado"
            else:
                clear_remembered_session(only_for_user_id=u.id)
                self.status_message = "Inicio automático desactivado"
        finally:
            db.close()

    def _change_pin(self):
        dlg = ChangePinDialog(self.user_id, self.username, parent=self)
        if dlg.exec() == ChangePinDialog.DialogCode.Accepted:
            self.status_message = "PIN actualizado correctamente"

    def _generate_recovery(self):
        pin_dlg = ConfirmPinDialog(
            title="Confirmar identidad",
            subtitle="Ingresa tu PIN actual para generar un nuevo código de recuperación.",
            confirm_label="Generar",
            parent=self,
        )
        if pin_dlg.exec() != ConfirmPinDialog.DialogCode.Accepted:
            return

        db = SessionLocal()
        try:
            code = generate_recovery_code(db, self.user_id, current_pin=pin_dlg.entered_pin, require_pin=True)
        except HTTPException as e:
            QMessageBox.warning(self, "Atención", e.detail)
            return
        finally:
            db.close()

        self._loading = True
        self._refresh_state()
        self._loading = False
        self.status_message = "Código de recuperación actualizado"

        RecoveryCodeDialog(
            username=self.username,
            code=code,
            title="Tu código de recuperación",
            subtitle="Guárdalo en un lugar seguro. Si ya tenías uno anterior, fue reemplazado.",
            parent=self,
        ).exec()

    def _delete_profile(self):
        pin_dlg = ConfirmPinDialog(
            title=f"Eliminar perfil '{self.username}'",
            subtitle=(
                "Esta acción es permanente y borrará tus tarjetas, movimientos, deudas, "
                "plan de gastos y correos vinculados.\n\nIngresa tu PIN actual para confirmar:"
            ),
            confirm_label="Eliminar perfil",
            danger=True,
            parent=self,
        )
        if pin_dlg.exec() != ConfirmPinDialog.DialogCode.Accepted:
            return

        db = SessionLocal()
        try:
            delete_local_profile(db, self.user_id, current_pin=pin_dlg.entered_pin)
        except HTTPException as e:
            QMessageBox.warning(self, "Atención", e.detail)
            return
        except Exception as e:
            QMessageBox.critical(self, "Error", f"No se pudo eliminar el perfil: {e}")
            return
        finally:
            db.close()

        self.profile_deleted = True
        self.accept()

    def _safe_slug(self) -> str:
        return re.sub(r"[^a-z0-9]+", "_", self.username.lower()).strip("_") or "perfil"

    def _export_backup_json(self):
        default_name = f"respaldo_{self._safe_slug()}_{date.today().isoformat()}.json"
        path, _ = QFileDialog.getSaveFileName(
            self, "Exportar respaldo de cuenta", default_name, "Respaldo JSON (*.json)"
        )
        if not path:
            return
        db = SessionLocal()
        try:
            stats = export_user_backup_json(db, self.user_id, path)
            self.status_message = "Respaldo JSON exportado"
            QMessageBox.information(
                self,
                "Respaldo exportado",
                f"Se guardó el respaldo de '{self.username}':\n"
                f"• {stats['accounts']} tarjeta(s)\n"
                f"• {stats['transactions']} movimiento(s)\n"
                f"• {stats['planned_expenses']} gasto(s) planificados\n"
                f"• {stats['installments']} deuda(s)",
            )
        except Exception as e:
            QMessageBox.critical(self, "Error", f"No se pudo exportar el respaldo: {e}")
        finally:
            db.close()

    def _import_backup_json(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Importar respaldo de cuenta", "", "Respaldo JSON (*.json)"
        )
        if not path:
            return
        reply = QMessageBox.question(
            self,
            "Confirmar importación",
            f"Esto reemplazará las tarjetas, movimientos, categorías, deudas y plan de gastos "
            f"actuales de '{self.username}' con los del respaldo.\n\n"
            "Tu PIN, código de recuperación y correos IMAP vinculados se conservarán.\n\n"
            "¿Deseas continuar?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return

        db = SessionLocal()
        try:
            stats = import_user_backup_json(db, self.user_id, path)
            self.data_imported = True
            self.status_message = "Respaldo importado correctamente"
            QMessageBox.information(
                self,
                "Respaldo importado",
                f"Datos restaurados en '{self.username}':\n"
                f"• {stats['accounts']} tarjeta(s)\n"
                f"• {stats['transactions']} movimiento(s)\n"
                f"• {stats['planned_expenses']} gasto(s) planificados\n"
                f"• {stats['installments']} deuda(s)",
            )
        except HTTPException as e:
            QMessageBox.warning(self, "Atención", e.detail)
        except Exception as e:
            QMessageBox.critical(self, "Error", f"No se pudo importar el respaldo: {e}")
        finally:
            db.close()

    def _export_excel(self):
        default_name = f"presupuesto_{self._safe_slug()}_{date.today().isoformat()}.xlsx"
        path, _ = QFileDialog.getSaveFileName(
            self, "Exportar a Excel", default_name, "Libro de Excel (*.xlsx)"
        )
        if not path:
            return
        db = SessionLocal()
        try:
            stats = export_user_excel(db, self.user_id, path)
            self.status_message = "Archivo Excel exportado"
            QMessageBox.information(
                self,
                "Excel exportado",
                f"Libro Excel generado con {stats['transactions']} movimiento(s) y {stats['accounts']} tarjeta(s).",
            )
        except Exception as e:
            QMessageBox.critical(self, "Error", f"No se pudo exportar a Excel: {e}")
        finally:
            db.close()

    def _export_csv(self):
        default_name = f"movimientos_{self._safe_slug()}_{date.today().isoformat()}.csv"
        path, _ = QFileDialog.getSaveFileName(
            self, "Exportar movimientos a CSV", default_name, "Archivo CSV (*.csv)"
        )
        if not path:
            return
        db = SessionLocal()
        try:
            count = export_user_csv(db, self.user_id, path)
            self.status_message = "Archivo CSV exportado"
            QMessageBox.information(
                self,
                "CSV exportado",
                f"Se exportaron {count} movimiento(s) en formato CSV.",
            )
        except Exception as e:
            QMessageBox.critical(self, "Error", f"No se pudo exportar a CSV: {e}")
        finally:
            db.close()
