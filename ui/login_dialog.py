"""
Login and registration dialog with "Recordar sesión" support.
"""
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDoubleSpinBox,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from core.config import settings
from core.currencies import list_currencies
from core.security import verify_password
from db.database import SessionLocal
from models.models import User
from schemas.schemas import UserRegister
from services.auth_service import register_user, save_remembered_session
from services.category_service import ensure_default_tags
from ui.styles import DARK_THEME_QSS


class LoginDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"{settings.APP_DISPLAY_NAME} - Acceso")
        self.resize(400, 480)
        self.setStyleSheet(DARK_THEME_QSS)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowType.WindowContextHelpButtonHint)

        self.authenticated_user = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(28, 24, 28, 24)
        layout.setSpacing(14)

        header = QVBoxLayout()
        header.setAlignment(Qt.AlignmentFlag.AlignCenter)

        title = QLabel(settings.APP_DISPLAY_NAME)
        title.setObjectName("title")
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.addWidget(title)

        subtitle = QLabel("Control de finanzas personales")
        subtitle.setObjectName("subtitle")
        subtitle.setAlignment(Qt.AlignmentFlag.AlignCenter)
        header.addWidget(subtitle)
        layout.addLayout(header)

        self.tabs = QTabWidget()
        self.tab_login = QWidget()
        self.tab_register = QWidget()

        self._setup_login_tab()
        self._setup_register_tab()

        self.tabs.addTab(self.tab_login, "Iniciar Sesión")
        self.tabs.addTab(self.tab_register, "Crear Cuenta")
        layout.addWidget(self.tabs)

        db = SessionLocal()
        try:
            if db.query(User).count() == 0:
                self.tabs.setCurrentIndex(1)
        finally:
            db.close()

    def _setup_login_tab(self):
        vbox = QVBoxLayout(self.tab_login)
        vbox.setSpacing(10)
        vbox.setContentsMargins(4, 16, 4, 4)

        vbox.addWidget(QLabel("Correo Electrónico:"))
        self.login_email = QLineEdit()
        self.login_email.setPlaceholderText("tu@correo.com")
        vbox.addWidget(self.login_email)

        vbox.addWidget(QLabel("Contraseña:"))
        self.login_pwd = QLineEdit()
        self.login_pwd.setEchoMode(QLineEdit.EchoMode.Password)
        self.login_pwd.setPlaceholderText("••••••••")
        self.login_pwd.returnPressed.connect(self._handle_login)
        vbox.addWidget(self.login_pwd)

        self.chk_remember_login = QCheckBox("Recordar sesión")
        self.chk_remember_login.setChecked(True)
        vbox.addWidget(self.chk_remember_login)

        vbox.addSpacing(6)
        btn_login = QPushButton("Entrar")
        btn_login.setObjectName("btn_primary")
        btn_login.setFixedHeight(40)
        btn_login.clicked.connect(self._handle_login)
        vbox.addWidget(btn_login)
        vbox.addStretch()

    def _setup_register_tab(self):
        vbox = QVBoxLayout(self.tab_register)
        vbox.setSpacing(8)
        vbox.setContentsMargins(4, 12, 4, 4)

        vbox.addWidget(QLabel("Nombre:"))
        self.reg_user = QLineEdit()
        self.reg_user.setPlaceholderText("Ej. Alan")
        vbox.addWidget(self.reg_user)

        vbox.addWidget(QLabel("Correo Electrónico:"))
        self.reg_email = QLineEdit()
        self.reg_email.setPlaceholderText("tu@correo.com")
        vbox.addWidget(self.reg_email)

        vbox.addWidget(QLabel("Contraseña:"))
        self.reg_pwd = QLineEdit()
        self.reg_pwd.setEchoMode(QLineEdit.EchoMode.Password)
        self.reg_pwd.setPlaceholderText("Mínimo 4 caracteres")
        vbox.addWidget(self.reg_pwd)

        vbox.addWidget(QLabel("Moneda:"))
        self.reg_currency = QComboBox()
        for cur in list_currencies():
            self.reg_currency.addItem(f"{cur['code']} — {cur['name']}", cur["code"])
        vbox.addWidget(self.reg_currency)

        vbox.addWidget(QLabel("Sueldo Mensual (opcional):"))
        self.reg_income = QDoubleSpinBox()
        self.reg_income.setRange(0, 500_000_000)
        self.reg_income.setDecimals(0)
        self.reg_income.setSingleStep(50_000)
        self.reg_income.setPrefix("$ ")
        vbox.addWidget(self.reg_income)

        self.chk_remember_reg = QCheckBox("Recordar sesión")
        self.chk_remember_reg.setChecked(True)
        vbox.addWidget(self.chk_remember_reg)

        btn_reg = QPushButton("Crear cuenta")
        btn_reg.setObjectName("btn_primary")
        btn_reg.setFixedHeight(40)
        btn_reg.clicked.connect(self._handle_register)
        vbox.addWidget(btn_reg)
        vbox.addStretch()

    def _handle_login(self):
        email = self.login_email.text().strip()
        pwd = self.login_pwd.text().strip()

        if not email or not pwd:
            QMessageBox.warning(self, "Atención", "Ingresa tu correo y contraseña.")
            return

        db = SessionLocal()
        try:
            user = db.query(User).filter(User.email == email.lower()).first()
            if not user or not verify_password(pwd, user.hashed_password):
                QMessageBox.critical(self, "Error", "Correo o contraseña incorrectos.")
                return
            ensure_default_tags(db, user.id)
            if self.chk_remember_login.isChecked():
                save_remembered_session(user)
            db.expunge(user)
            self.authenticated_user = user
            self.accept()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"No se pudo iniciar sesión: {e}")
        finally:
            db.close()

    def _handle_register(self):
        user_name = self.reg_user.text().strip()
        email = self.reg_email.text().strip()
        pwd = self.reg_pwd.text().strip()
        currency = self.reg_currency.currentData() or "CLP"
        monthly_income = self.reg_income.value()

        if not user_name or not email or not pwd:
            QMessageBox.warning(self, "Atención", "Completa los campos obligatorios.")
            return
        if len(pwd) < 4:
            QMessageBox.warning(self, "Atención", "Mínimo 4 caracteres.")
            return

        db = SessionLocal()
        try:
            data = UserRegister(
                username=user_name,
                email=email,
                password=pwd,
                currency_code=currency,
                monthly_income=monthly_income,
            )
            token_resp = register_user(db, data)
            user = db.query(User).filter(User.id == token_resp.user.id).first()
            if self.chk_remember_reg.isChecked():
                save_remembered_session(user)
            db.expunge(user)
            self.authenticated_user = user
            QMessageBox.information(self, "Listo", "Cuenta creada correctamente.")
            self.accept()
        except Exception as e:
            QMessageBox.critical(self, "Error", f"No se pudo crear la cuenta: {e}")
        finally:
            db.close()
