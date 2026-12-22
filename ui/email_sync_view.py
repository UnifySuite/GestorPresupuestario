"""
Multi-Account Email Synchronization View — Structure 5.
Centered Sync Hero + clean row-cards (up to 10 accounts) + '?' help buttons.
"""
from typing import Callable

from PyQt6.QtCore import QThread, Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core.config import settings
from db.database import SessionLocal
from models.models import EmailAccount, User
from schemas.email_integration import EmailAccountCreate, EmailAccountUpdate
from services import email_service
from services.email_service import IMAP_PRESETS, SYNC_PERIODS
from ui.styles import get_palette


def _make_help_button(tooltip: str, click_cb: Callable) -> QPushButton:
    btn = QPushButton("?")
    btn.setObjectName("btn_help")
    btn.setToolTip(tooltip)
    btn.setCursor(Qt.CursorShape.PointingHandCursor)
    btn.clicked.connect(click_cb)
    return btn


class EmailSyncWorker(QThread):
    progress = pyqtSignal(str, int, int)
    finished_sync = pyqtSignal(object)

    def __init__(self, user_id: int, days: int):
        super().__init__()
        self.user_id = user_id
        self.days = days
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def run(self):
        db = SessionLocal()
        try:
            user = db.query(User).filter(User.id == self.user_id).first()
            if not user:
                return
            result = email_service.sync_email_accounts(
                db,
                user,
                days=self.days,
                progress_callback=lambda msg, cur, tot: self.progress.emit(msg, cur, tot),
                cancel_check=lambda: self._cancelled,
            )
            self.finished_sync.emit(result)
        finally:
            db.close()


class EmailAccountDialog(QDialog):
    def __init__(self, acc: EmailAccount | None = None, parent=None):
        super().__init__(parent)
        self.acc = acc
        self.setWindowTitle("Editar Correo" if acc else "Vincular Correo")
        self.resize(450, 440)

        lay = QVBoxLayout(self)
        lay.setSpacing(10)
        lay.setContentsMargins(22, 18, 22, 18)

        lay.addWidget(QLabel("Nombre / Etiqueta:"))
        self.txt_label = QLineEdit()
        self.txt_label.setPlaceholderText("Ej. Bancos, Steam")
        if acc:
            self.txt_label.setText(acc.label)
        lay.addWidget(self.txt_label)

        lay.addWidget(QLabel("Proveedor:"))
        self.cb_provider = QComboBox()
        for name in IMAP_PRESETS:
            self.cb_provider.addItem(name)
        self.cb_provider.currentTextChanged.connect(self._on_provider_change)
        lay.addWidget(self.cb_provider)

        lay.addWidget(QLabel("Correo Electrónico:"))
        self.txt_email = QLineEdit()
        self.txt_email.setPlaceholderText("ejemplo@gmail.com")
        if acc:
            self.txt_email.setText(acc.email_address)
        lay.addWidget(self.txt_email)

        pwd_hdr = QHBoxLayout()
        pwd_lbl = "Contraseña de Aplicación (vacío = mantener):" if acc else "Contraseña de Aplicación:"
        pwd_hdr.addWidget(QLabel(pwd_lbl))
        pwd_hdr.addWidget(_make_help_button("¿Qué es la contraseña de aplicación?", self._show_password_help))
        pwd_hdr.addStretch()
        lay.addLayout(pwd_hdr)

        self.txt_pwd = QLineEdit()
        self.txt_pwd.setEchoMode(QLineEdit.EchoMode.Password)
        self.txt_pwd.setPlaceholderText("xxxx xxxx xxxx xxxx")
        lay.addWidget(self.txt_pwd)

        h_srv = QHBoxLayout()
        v1 = QVBoxLayout()
        srv_hdr = QHBoxLayout()
        srv_hdr.addWidget(QLabel("Servidor IMAP:"))
        srv_hdr.addWidget(_make_help_button("¿Qué es el servidor IMAP?", self._show_imap_help))
        srv_hdr.addStretch()
        v1.addLayout(srv_hdr)
        self.txt_server = QLineEdit(acc.imap_server if acc else "imap.gmail.com")
        v1.addWidget(self.txt_server)

        v2 = QVBoxLayout()
        port_hdr = QHBoxLayout()
        port_hdr.addWidget(QLabel("Puerto:"))
        port_hdr.addWidget(_make_help_button("¿Qué es el puerto?", self._show_port_help))
        port_hdr.addStretch()
        v2.addLayout(port_hdr)
        self.spn_port = QSpinBox()
        self.spn_port.setRange(1, 65535)
        self.spn_port.setValue(acc.imap_port if acc else 993)
        v2.addWidget(self.spn_port)

        h_srv.addLayout(v1, 3)
        h_srv.addLayout(v2, 1)
        lay.addLayout(h_srv)

        if acc:
            matched_preset = "Personalizado"
            for pname, (srv, port) in IMAP_PRESETS.items():
                if srv == acc.imap_server and port == acc.imap_port:
                    matched_preset = pname
                    break
            self.cb_provider.setCurrentText(matched_preset)

        self.chk_active = QCheckBox("Incluir en sincronización")
        self.chk_active.setChecked(acc.is_active if acc else True)
        lay.addWidget(self.chk_active)

        self.lbl_test = QLabel("")
        self.lbl_test.setWordWrap(True)
        lay.addWidget(self.lbl_test)

        btns = QHBoxLayout()
        btn_test = QPushButton("Probar conexión")
        btn_test.clicked.connect(self._test_conn)
        btns.addWidget(btn_test)
        btns.addStretch()

        btn_cancel = QPushButton("Cancelar")
        btn_cancel.clicked.connect(self.reject)
        btn_save = QPushButton("Guardar")
        btn_save.setObjectName("btn_primary")
        btn_save.clicked.connect(self._save)
        btns.addWidget(btn_cancel)
        btns.addWidget(btn_save)
        lay.addLayout(btns)

    def _show_password_help(self):
        QMessageBox.information(
            self,
            "Contraseña de Aplicación",
            "No es tu clave normal del correo.\n\n"
            "Es una clave especial de 16 letras que creas en tu cuenta "
            "(Google, Outlook, etc.) para dar permiso solo de lectura.\n\n"
            "En Gmail:\n"
            "1. Cuenta de Google > Seguridad\n"
            "2. Activa Verificación en 2 pasos\n"
            "3. Busca 'Contraseñas de aplicaciones'\n"
            "4. Crea una y pega el código aquí.",
        )

    def _show_imap_help(self):
        QMessageBox.information(
            self,
            "¿Qué es el Servidor IMAP?",
            "Es la dirección que usa la app para leer tus correos de forma segura.\n\n"
            "No necesitas cambiarlo: se llena solo al elegir tu proveedor "
            "(ej. imap.gmail.com para Gmail).",
        )

    def _show_port_help(self):
        QMessageBox.information(
            self,
            "¿Qué es el Puerto?",
            "Es el número de conexión segura hacia tu correo.\n\n"
            "Casi siempre es 993 (valor por defecto). No necesitas cambiarlo.",
        )

    def _on_provider_change(self, name: str):
        srv, port = IMAP_PRESETS.get(name, ("", 993))
        if srv:
            self.txt_server.setText(srv)
            self.spn_port.setValue(port)

    def _test_conn(self):
        email_addr = self.txt_email.text().strip()
        pwd = self.txt_pwd.text().strip()
        srv = self.txt_server.text().strip()
        port = self.spn_port.value()

        if not email_addr or not srv:
            QMessageBox.warning(self, "Atención", "Completa el correo y servidor.")
            return
        if not pwd:
            if self.acc:
                pwd = email_service.decrypt_password(self.acc.encrypted_password)
            else:
                QMessageBox.warning(self, "Atención", "Ingresa la contraseña de aplicación.")
                return

        pal = get_palette()
        self.lbl_test.setText("Probando conexión...")
        self.lbl_test.setStyleSheet(f"color: {pal['amber']};")
        self.repaint()

        ok, msg = email_service.test_email_connection(email_addr, srv, port, pwd)
        self.lbl_test.setText(msg)
        self.lbl_test.setStyleSheet(f"color: {pal['green']};" if ok else f"color: {pal['red']};")

    def _save(self):
        if not self.txt_label.text().strip():
            QMessageBox.warning(self, "Atención", "Ingresa un nombre.")
            return
        if not self.txt_email.text().strip() or "@" not in self.txt_email.text():
            QMessageBox.warning(self, "Atención", "Ingresa un correo válido.")
            return
        if not self.acc and not self.txt_pwd.text().strip():
            QMessageBox.warning(self, "Atención", "Ingresa la contraseña de aplicación.")
            return
        if not self.txt_server.text().strip():
            QMessageBox.warning(self, "Atención", "Ingresa el servidor IMAP.")
            return
        self.accept()

    def get_data(self) -> dict:
        return {
            "label": self.txt_label.text().strip(),
            "email_address": self.txt_email.text().strip().lower(),
            "imap_server": self.txt_server.text().strip(),
            "imap_port": self.spn_port.value(),
            "app_password": self.txt_pwd.text().strip() or None,
            "is_active": self.chk_active.isChecked(),
        }


class EmailSyncView(QWidget):
    def __init__(
        self,
        user: User,
        on_sync_completed: Callable | None = None,
        navigate_cb: Callable[[int], None] | None = None,
        notify_cb: Callable[[str], None] | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.user = user
        self.on_sync_completed = on_sync_completed
        self.navigate_cb = navigate_cb
        self.notify_cb = notify_cb
        self.worker: EmailSyncWorker | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 4, 2, 0)
        layout.setSpacing(14)

        # Sync Hero Card
        sync_card = QFrame()
        sync_card.setObjectName("hero_card")
        sc_lay = QVBoxLayout(sync_card)
        sc_lay.setContentsMargins(20, 16, 20, 16)
        sc_lay.setSpacing(10)

        top_row = QHBoxLayout()
        v_t = QVBoxLayout()
        self.lbl_head = QLabel(f"Correos (0 / {settings.MAX_EMAIL_ACCOUNTS})")
        self.lbl_head.setObjectName("title")
        lbl_sub = QLabel("Detecta avisos de bancos, tarjetas y tiendas automáticamente.")
        lbl_sub.setObjectName("subtitle")
        lbl_sub.setWordWrap(True)
        v_t.addWidget(self.lbl_head)
        v_t.addWidget(lbl_sub)
        top_row.addLayout(v_t, 1)
        sc_lay.addLayout(top_row)

        ctrl_row = QHBoxLayout()
        ctrl_row.setSpacing(8)
        self.cb_period = QComboBox()
        self.cb_period.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        for label, days in SYNC_PERIODS:
            self.cb_period.addItem(label, days)
        ctrl_row.addWidget(self.cb_period)

        self.btn_sync = QPushButton("Sincronizar ahora")
        self.btn_sync.setObjectName("btn_primary")
        self.btn_sync.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.btn_sync.clicked.connect(self._start_sync)
        ctrl_row.addWidget(self.btn_sync)

        self.btn_cancel_sync = QPushButton("Detener")
        self.btn_cancel_sync.setObjectName("btn_danger")
        self.btn_cancel_sync.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.btn_cancel_sync.setVisible(False)
        self.btn_cancel_sync.clicked.connect(self._cancel_sync)
        ctrl_row.addWidget(self.btn_cancel_sync)

        self.btn_go_classify = QPushButton("Ir a Clasificar")
        self.btn_go_classify.setObjectName("btn_success")
        self.btn_go_classify.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        self.btn_go_classify.setVisible(False)
        self.btn_go_classify.clicked.connect(lambda: self.navigate_cb(0) if self.navigate_cb else None)
        ctrl_row.addWidget(self.btn_go_classify)
        ctrl_row.addStretch()
        sc_lay.addLayout(ctrl_row)

        self.progress_bar = QProgressBar()
        self.progress_bar.setVisible(False)
        sc_lay.addWidget(self.progress_bar)

        self.lbl_sync_status = QLabel("Listo para sincronizar.")
        self.lbl_sync_status.setObjectName("subtitle")
        self.lbl_sync_status.setWordWrap(True)
        sc_lay.addWidget(self.lbl_sync_status)
        layout.addWidget(sync_card)

        # Linked Email Cards
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.list_widget = QWidget()
        self.list_layout = QVBoxLayout(self.list_widget)
        self.list_layout.setContentsMargins(0, 2, 4, 10)
        self.list_layout.setSpacing(10)
        scroll.setWidget(self.list_widget)
        layout.addWidget(scroll, 1)

        # Bottom Help & Add Bar
        foot = QFrame()
        foot.setObjectName("card")
        fl = QHBoxLayout(foot)
        fl.setContentsMargins(16, 12, 16, 12)
        fl.addWidget(QLabel("<b>¿Dudas con IMAP o Contraseña de Aplicación?</b>"))
        fl.addWidget(_make_help_button("Ayuda rápida", self._show_general_help))
        fl.addStretch()
        self.btn_add = QPushButton("+ Vincular correo")
        self.btn_add.setObjectName("btn_primary")
        self.btn_add.clicked.connect(self._handle_add)
        fl.addWidget(self.btn_add)
        layout.addWidget(foot)

        self.refresh()

    def _show_general_help(self):
        QMessageBox.information(
            self,
            "Ayuda sobre Correos e IMAP",
            "IMAP es el sistema seguro que usa la app para leer avisos de bancos o tiendas (se completa solo al elegir Gmail u Outlook).\n\n"
            "La Contraseña de Aplicación es una clave de 16 letras que creas en Seguridad de tu cuenta Google (no es tu contraseña normal).",
        )

    def _clear_list(self):
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def refresh(self):
        self._clear_list()
        db = SessionLocal()
        try:
            accounts = email_service.get_email_accounts(db, self.user.id)
            self.lbl_head.setText(f"Correos ({len(accounts)} / {settings.MAX_EMAIL_ACCOUNTS})")
            self.btn_add.setEnabled(len(accounts) < settings.MAX_EMAIL_ACCOUNTS)

            if not accounts:
                empty = QFrame()
                empty.setObjectName("card")
                el = QVBoxLayout(empty)
                el.setContentsMargins(24, 34, 24, 34)
                lbl = QLabel("Vincula tu primer correo para importar movimientos automáticamente.")
                lbl.setObjectName("subtitle")
                lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                el.addWidget(lbl)
                self.list_layout.addWidget(empty)
            else:
                for acc in accounts:
                    rc = QFrame()
                    rc.setObjectName("card")
                    rl = QHBoxLayout(rc)
                    rl.setContentsMargins(18, 14, 18, 14)
                    rl.setSpacing(12)

                    left = QVBoxLayout()
                    left.setSpacing(3)
                    t_row = QHBoxLayout()
                    t_row.setSpacing(8)
                    l_name = QLabel(f"<b>{acc.label}</b>")
                    l_name.setStyleSheet("font-size: 14px;")
                    l_st = QLabel("Activo" if acc.is_active else "Pausado")
                    l_st.setObjectName("pill_success" if acc.is_active else "pill_info")
                    t_row.addWidget(l_name)
                    t_row.addWidget(l_st)
                    t_row.addStretch()
                    left.addLayout(t_row)

                    last_txt = acc.last_sync_at.strftime("%d/%m/%Y %H:%M") if acc.last_sync_at else "Nunca"
                    l_sub = QLabel(f"{acc.email_address} · {acc.imap_server}:{acc.imap_port} · Última sincro: {last_txt}")
                    l_sub.setObjectName("subtitle")
                    left.addWidget(l_sub)
                    rl.addLayout(left, 1)

                    eid = acc.id
                    active_now = acc.is_active

                    btn_tog = QPushButton("Pausar" if active_now else "Activar")
                    btn_tog.setStyleSheet("padding: 5px 10px; font-size: 11px;")
                    btn_tog.clicked.connect(lambda _, x=eid, a=active_now: self._toggle_active(x, not a))
                    rl.addWidget(btn_tog)

                    btn_ed = QPushButton("Editar")
                    btn_ed.setStyleSheet("padding: 5px 10px; font-size: 11px;")
                    btn_ed.clicked.connect(lambda _, x=eid: self._handle_edit(x))
                    rl.addWidget(btn_ed)

                    btn_del = QPushButton("Quitar")
                    btn_del.setObjectName("btn_danger")
                    btn_del.setStyleSheet("padding: 5px 10px; font-size: 11px;")
                    btn_del.clicked.connect(lambda _, x=eid: self._handle_delete(x))
                    rl.addWidget(btn_del)

                    self.list_layout.addWidget(rc)

            self.list_layout.addStretch()
        finally:
            db.close()

    def _handle_add(self):
        dlg = EmailAccountDialog(parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            db = SessionLocal()
            try:
                email_service.create_email_account(db, self.user.id, EmailAccountCreate(**data))
            except Exception as e:
                QMessageBox.critical(self, "Error", str(e))
            finally:
                db.close()
            if self.notify_cb:
                self.notify_cb("Correo vinculado")
            self.refresh()

    def _handle_edit(self, email_id: int):
        db = SessionLocal()
        try:
            acc = db.query(EmailAccount).filter(EmailAccount.id == email_id, EmailAccount.user_id == self.user.id).first()
            if not acc:
                return
            db.expunge(acc)
        finally:
            db.close()

        dlg = EmailAccountDialog(acc=acc, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            db = SessionLocal()
            try:
                email_service.update_email_account(db, self.user.id, email_id, EmailAccountUpdate(**data))
            except Exception as e:
                QMessageBox.critical(self, "Error", str(e))
            finally:
                db.close()
            if self.notify_cb:
                self.notify_cb("Correo actualizado")
            self.refresh()

    def _toggle_active(self, email_id: int, new_state: bool):
        db = SessionLocal()
        try:
            email_service.update_email_account(db, self.user.id, email_id, EmailAccountUpdate(is_active=new_state))
        finally:
            db.close()
        self.refresh()

    def _handle_delete(self, email_id: int):
        reply = QMessageBox.question(
            self, "Quitar correo", "¿Desvincular este correo?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            db = SessionLocal()
            try:
                email_service.delete_email_account(db, self.user.id, email_id)
            finally:
                db.close()
            if self.notify_cb:
                self.notify_cb("Correo desvinculado")
            self.refresh()

    def _start_sync(self):
        if self.worker and self.worker.isRunning():
            return

        pal = get_palette()
        days = int(self.cb_period.currentData() or 7)
        self.btn_sync.setEnabled(False)
        self.btn_cancel_sync.setVisible(True)
        self.btn_go_classify.setVisible(False)
        self.progress_bar.setVisible(True)
        self.progress_bar.setRange(0, 0)
        self.lbl_sync_status.setText("Sincronizando...")
        self.lbl_sync_status.setStyleSheet(f"color: {pal['amber']};")

        self.worker = EmailSyncWorker(self.user.id, days=days)
        self.worker.progress.connect(self._on_progress)
        self.worker.finished_sync.connect(self._on_finished)
        self.worker.start()

    def _cancel_sync(self):
        if self.worker and self.worker.isRunning():
            self.worker.cancel()
            self.lbl_sync_status.setText("Deteniendo...")

    def _on_progress(self, msg: str, current: int, total: int):
        self.progress_bar.setRange(0, max(1, total))
        self.progress_bar.setValue(min(current, max(1, total)))
        self.lbl_sync_status.setText(msg)

    def _on_finished(self, result):
        pal = get_palette()
        self.btn_sync.setEnabled(True)
        self.btn_cancel_sync.setVisible(False)
        self.progress_bar.setVisible(False)

        if result.success:
            self.lbl_sync_status.setText(result.message)
            self.lbl_sync_status.setStyleSheet(f"color: {pal['green']};")
            if result.transactions_added > 0:
                self.btn_go_classify.setVisible(True)
            if self.notify_cb:
                self.notify_cb(f"{result.transactions_added} movimientos nuevos")
        else:
            self.lbl_sync_status.setText(result.message)
            self.lbl_sync_status.setStyleSheet(f"color: {pal['red']};")

        self.refresh()
        if self.on_sync_completed:
            self.on_sync_completed()
