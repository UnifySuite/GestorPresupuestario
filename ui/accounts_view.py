"""
Accounts / Cards Management View — Structure 5.
Visual physical-style gradient card gallery with Pie Inicial, Saldo válido desde,
quick transfer, and click-to-edit support.
"""
from datetime import datetime
from typing import Callable

from PyQt6.QtCore import QDateTime, Qt
from PyQt6.QtWidgets import (
    QComboBox,
    QDateTimeEdit,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QGridLayout,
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

from core.currencies import format_money
from db.database import SessionLocal
from models.models import Account, User
from schemas.schemas import AccountCreate, AccountUpdate
from services import account_service
from services.account_service import ACCOUNT_TYPE_LABELS, KNOWN_INSTITUTIONS, get_account_type_label
from ui.styles import get_palette


def _card_gradient(acc: Account) -> tuple[str, str]:
    """Return a clean two-stop bank gradient for each visual card."""
    key = f"{acc.institution or ''} {acc.name or ''}".lower()
    if "mercadopago" in key or "mercado pago" in key:
        return ("#0EA5E9", "#0369A1")
    if "bancoestado" in key or "rut" in key:
        return ("#F59E0B", "#B45309")
    if "chile" in key:
        return ("#2563EB", "#1E3A8A")
    if "coopeuch" in key:
        return ("#10B981", "#047857")
    if "santander" in key:
        return ("#EF4444", "#991B1B")
    if "falabella" in key or "cmr" in key:
        return ("#16A34A", "#14532D")
    if "bci" in key or "mach" in key:
        return ("#7C3AED", "#4C1D95")
    if "tenpo" in key:
        return ("#0D9488", "#115E59")
    if "scotiabank" in key:
        return ("#DC2626", "#7F1D1D")
    return ("#334155", "#1E293B")


class AccountDialog(QDialog):
    def __init__(self, acc: Account | None = None, parent=None):
        super().__init__(parent)
        self.acc = acc
        self.setWindowTitle("Editar Tarjeta" if acc else "Nueva Tarjeta")
        self.resize(450, 480)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(22, 20, 22, 20)

        layout.addWidget(QLabel("Nombre:"))
        self.txt_name = QLineEdit()
        self.txt_name.setPlaceholderText("Ej. CuentaRUT, MercadoPago")
        if acc:
            self.txt_name.setText(acc.name)
        layout.addWidget(self.txt_name)

        h_row = QHBoxLayout()
        v_inst = QVBoxLayout()
        v_inst.addWidget(QLabel("Banco / Entidad:"))
        self.cb_inst = QComboBox()
        self.cb_inst.setEditable(True)
        for inst in KNOWN_INSTITUTIONS:
            self.cb_inst.addItem(inst)
        if acc and acc.institution:
            self.cb_inst.setCurrentText(acc.institution)
        v_inst.addWidget(self.cb_inst)

        v_type = QVBoxLayout()
        v_type.addWidget(QLabel("Tipo:"))
        self.cb_type = QComboBox()
        for code, label in ACCOUNT_TYPE_LABELS.items():
            self.cb_type.addItem(label, code)
        if acc:
            idx = self.cb_type.findData(acc.type)
            if idx >= 0:
                self.cb_type.setCurrentIndex(idx)
        v_type.addWidget(self.cb_type)

        h_row.addLayout(v_inst)
        h_row.addLayout(v_type)
        layout.addLayout(h_row)

        layout.addWidget(QLabel("Pie / Saldo Inicial:"))
        self.spn_initial = QDoubleSpinBox()
        self.spn_initial.setRange(-500_000_000, 500_000_000)
        self.spn_initial.setDecimals(0)
        self.spn_initial.setSingleStep(10_000)
        self.spn_initial.setPrefix("$ ")
        if acc:
            self.spn_initial.setValue(acc.initial_balance)
        layout.addWidget(self.spn_initial)

        anchor_hdr = QHBoxLayout()
        anchor_hdr.addWidget(QLabel("Saldo válido desde:"))
        btn_help = QPushButton("?")
        btn_help.setObjectName("btn_help")
        btn_help.setToolTip("¿Para qué sirve esta fecha?")
        btn_help.clicked.connect(self._show_anchor_help)
        anchor_hdr.addWidget(btn_help)
        anchor_hdr.addStretch()
        layout.addLayout(anchor_hdr)

        h_anchor = QHBoxLayout()
        self.dt_anchor = QDateTimeEdit()
        self.dt_anchor.setCalendarPopup(True)
        self.dt_anchor.setDisplayFormat("dd/MM/yyyy HH:mm")
        if acc and acc.balance_anchor_at:
            a = acc.balance_anchor_at
            self.dt_anchor.setDateTime(QDateTime(a.year, a.month, a.day, a.hour, a.minute, a.second))
        else:
            self.dt_anchor.setDateTime(QDateTime.currentDateTime())
        h_anchor.addWidget(self.dt_anchor, 1)

        btn_now = QPushButton("Ahora")
        btn_now.clicked.connect(lambda: self.dt_anchor.setDateTime(QDateTime.currentDateTime()))
        h_anchor.addWidget(btn_now)
        layout.addLayout(h_anchor)

        det_frame = QFrame()
        det_frame.setObjectName("inner_panel")
        det_lay = QVBoxLayout(det_frame)
        det_lay.setContentsMargins(12, 10, 12, 10)
        det_lay.setSpacing(6)
        det_lay.addWidget(QLabel("<b>Detección en correos (opcional)</b>"))

        h_det = QHBoxLayout()
        v_l4 = QVBoxLayout()
        v_l4.addWidget(QLabel("Últimos 4 dígitos:"))
        self.txt_last4 = QLineEdit()
        self.txt_last4.setMaxLength(4)
        self.txt_last4.setPlaceholderText("4821")
        if acc and acc.last4:
            self.txt_last4.setText(acc.last4)
        v_l4.addWidget(self.txt_last4)

        v_kw = QVBoxLayout()
        v_kw.addWidget(QLabel("Palabras clave:"))
        self.txt_keywords = QLineEdit()
        self.txt_keywords.setPlaceholderText("cuentarut, bancoestado")
        if acc and acc.email_keywords:
            self.txt_keywords.setText(acc.email_keywords)
        v_kw.addWidget(self.txt_keywords)

        h_det.addLayout(v_l4, 1)
        h_det.addLayout(v_kw, 2)
        det_lay.addLayout(h_det)
        layout.addWidget(det_frame)

        layout.addStretch()

        btns = QHBoxLayout()
        btn_cancel = QPushButton("Cancelar")
        btn_cancel.clicked.connect(self.reject)
        btn_save = QPushButton("Guardar")
        btn_save.setObjectName("btn_primary")
        btn_save.clicked.connect(self._save)
        btns.addStretch()
        btns.addWidget(btn_cancel)
        btns.addWidget(btn_save)
        layout.addLayout(btns)

    def _show_anchor_help(self):
        QMessageBox.information(
            self,
            "Saldo válido desde",
            "Indica la fecha y hora exacta en que corresponde tu Pie / Saldo Inicial.\n\n"
            "- Movimientos anteriores: quedan en tu Histórico y Resumen, pero NO alteran el saldo actual.\n"
            "- Movimientos posteriores: SÍ actualizan tu saldo actual.",
        )

    def _save(self):
        if not self.txt_name.text().strip():
            QMessageBox.warning(self, "Atención", "Ingresa un nombre.")
            return
        self.accept()

    def get_data(self) -> dict:
        qdt = self.dt_anchor.dateTime()
        anchor_py = datetime(
            qdt.date().year(),
            qdt.date().month(),
            qdt.date().day(),
            qdt.time().hour(),
            qdt.time().minute(),
            0,
        )
        return {
            "name": self.txt_name.text().strip(),
            "type": self.cb_type.currentData(),
            "institution": self.cb_inst.currentText().strip() or None,
            "last4": self.txt_last4.text().strip() or None,
            "email_keywords": self.txt_keywords.text().strip() or None,
            "initial_balance": self.spn_initial.value(),
            "balance_anchor_at": anchor_py,
        }


class AccountsView(QWidget):
    def __init__(self, user: User, notify_cb: Callable[[str], None] | None = None, parent=None):
        super().__init__(parent)
        self.user = user
        self.notify_cb = notify_cb

        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 4, 2, 0)
        layout.setSpacing(14)

        h_head = QHBoxLayout()
        v_t = QVBoxLayout()
        lbl_head = QLabel("Tarjetas y Cuentas")
        lbl_head.setObjectName("title")
        lbl_sub = QLabel("Pie inicial, fecha de corte y saldo real.")
        lbl_sub.setObjectName("subtitle")
        lbl_sub.setWordWrap(True)
        v_t.addWidget(lbl_head)
        v_t.addWidget(lbl_sub)
        h_head.addLayout(v_t, 1)
        layout.addLayout(h_head)

        act_row = QHBoxLayout()
        act_row.setSpacing(8)
        act_row.addStretch()

        btn_transfer = QPushButton("Transferir entre tarjetas")
        btn_transfer.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        btn_transfer.clicked.connect(self._handle_transfer)
        act_row.addWidget(btn_transfer)

        btn_add = QPushButton("+ Nueva Tarjeta")
        btn_add.setObjectName("btn_primary")
        btn_add.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        btn_add.clicked.connect(self._handle_add)
        act_row.addWidget(btn_add)
        layout.addLayout(act_row)

        self.h_kpis = QHBoxLayout()
        self.h_kpis.setSpacing(12)
        layout.addLayout(self.h_kpis)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.cards_widget = QWidget()
        self.cards_grid = QGridLayout(self.cards_widget)
        self.cards_grid.setContentsMargins(0, 2, 4, 12)
        self.cards_grid.setSpacing(14)
        scroll.setWidget(self.cards_widget)
        layout.addWidget(scroll, 1)

        self.refresh()

    def _clear_layout(self, lay):
        while lay.count():
            item = lay.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _make_kpi(self, label: str, value: str, color: str) -> QFrame:
        f = QFrame()
        f.setObjectName("card")
        vl = QVBoxLayout(f)
        vl.setContentsMargins(16, 12, 16, 12)
        vl.setSpacing(4)
        l_lbl = QLabel(label)
        l_lbl.setObjectName("metric_lbl")
        l_val = QLabel(value)
        l_val.setStyleSheet(f"font-size: 20px; font-weight: 800; color: {color};")
        vl.addWidget(l_lbl)
        vl.addWidget(l_val)
        return f

    def refresh(self):
        self._clear_layout(self.h_kpis)
        self._clear_layout(self.cards_grid)
        pal = get_palette()

        db = SessionLocal()
        try:
            accounts = account_service.get_accounts(db, self.user.id)
            code = self.user.currency_code or "CLP"

            liquid = sum(a.current_balance for a in accounts if a.type in ("checking", "vista", "rut", "wallet", "cash"))
            savings_total = sum(a.current_balance for a in accounts if a.type == "savings")
            total_all = sum(a.current_balance for a in accounts)

            self.h_kpis.addWidget(self._make_kpi("DISPONIBLE", format_money(liquid, code), pal["accent"]))
            self.h_kpis.addWidget(self._make_kpi("AHORRO", format_money(savings_total, code), pal["green"]))
            self.h_kpis.addWidget(self._make_kpi("PATRIMONIO", format_money(total_all, code), pal["text"]))

            if not accounts:
                empty = QFrame()
                empty.setObjectName("card")
                el = QVBoxLayout(empty)
                el.setContentsMargins(24, 40, 24, 40)
                lbl = QLabel("Agrega tu primera tarjeta o cuenta con su pie inicial.")
                lbl.setObjectName("subtitle")
                lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                el.addWidget(lbl)
                self.cards_grid.addWidget(empty, 0, 0, 1, 2)
            else:
                for idx, acc in enumerate(accounts):
                    c1, c2 = _card_gradient(acc)
                    v_card = QFrame()
                    v_card.setObjectName("bank_card")
                    v_card.setMinimumHeight(175)
                    v_card.setStyleSheet(
                        f"QFrame#bank_card {{ background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {c1}, stop:1 {c2}); "
                        f"border-radius: 16px; border: 1px solid rgba(255,255,255,0.18); }} "
                        f"QFrame#bank_card QLabel {{ background: transparent; border: none; }}"
                    )
                    cl = QVBoxLayout(v_card)
                    cl.setContentsMargins(20, 18, 20, 16)
                    cl.setSpacing(6)

                    top = QHBoxLayout()
                    l_type = QLabel(get_account_type_label(acc.type))
                    l_type.setStyleSheet("color: rgba(255,255,255,0.85); font-size: 11px; font-weight: 700; text-transform: uppercase;")
                    right_id = f"•••• {acc.last4}" if acc.last4 else (acc.institution or "")
                    l_inst = QLabel(right_id)
                    l_inst.setStyleSheet("color: rgba(255,255,255,0.85); font-size: 12px; font-weight: 600;")
                    top.addWidget(l_type)
                    top.addStretch()
                    top.addWidget(l_inst)
                    cl.addLayout(top)

                    cl.addSpacing(6)
                    l_name = QLabel(acc.name)
                    l_name.setStyleSheet("color: #FFFFFF; font-size: 16px; font-weight: 700;")
                    cl.addWidget(l_name)

                    l_bal = QLabel(format_money(acc.current_balance, code))
                    l_bal.setStyleSheet("color: #FFFFFF; font-size: 30px; font-weight: 800;")
                    cl.addWidget(l_bal)

                    cl.addStretch()

                    bot = QHBoxLayout()
                    anchor_txt = acc.balance_anchor_at.strftime("%d/%m/%Y %H:%M") if acc.balance_anchor_at else "—"
                    l_meta = QLabel(f"Pie: {format_money(acc.initial_balance, code)} · Desde {anchor_txt}")
                    l_meta.setStyleSheet("color: rgba(255,255,255,0.82); font-size: 11px;")
                    bot.addWidget(l_meta)
                    bot.addStretch()

                    acc_id = acc.id
                    glass_btn_qss = (
                        "QPushButton { background: rgba(0,0,0,0.22); color: #FFFFFF; "
                        "border: 1px solid rgba(255,255,255,0.28); border-radius: 7px; padding: 4px 10px; font-size: 11px; } "
                        "QPushButton:hover { background: rgba(0,0,0,0.38); }"
                    )
                    btn_ed = QPushButton("Editar")
                    btn_ed.setStyleSheet(glass_btn_qss)
                    btn_ed.setCursor(Qt.CursorShape.PointingHandCursor)
                    btn_ed.clicked.connect(lambda _, a_id=acc_id: self._handle_edit(a_id))
                    bot.addWidget(btn_ed)

                    btn_del = QPushButton("Quitar")
                    btn_del.setStyleSheet(glass_btn_qss)
                    btn_del.setCursor(Qt.CursorShape.PointingHandCursor)
                    btn_del.clicked.connect(lambda _, a_id=acc_id: self._handle_delete(a_id))
                    bot.addWidget(btn_del)
                    cl.addLayout(bot)

                    self.cards_grid.addWidget(v_card, idx // 2, idx % 2)

                self.cards_grid.setRowStretch((len(accounts) // 2) + 1, 1)
        finally:
            db.close()

    def _handle_add(self):
        dlg = AccountDialog(parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            db = SessionLocal()
            try:
                account_service.create_account(db, self.user, AccountCreate(**data))
            except Exception as e:
                QMessageBox.critical(self, "Error", str(e))
            finally:
                db.close()
            if self.notify_cb:
                self.notify_cb("Tarjeta agregada")
            self.refresh()

    def _handle_edit(self, acc_id: int):
        db = SessionLocal()
        try:
            acc = account_service.get_account(db, self.user.id, acc_id)
            db.expunge(acc)
        except Exception as e:
            QMessageBox.critical(self, "Error", str(e))
            return
        finally:
            db.close()

        dlg = AccountDialog(acc=acc, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            db = SessionLocal()
            try:
                account_service.update_account(db, self.user.id, acc_id, AccountUpdate(**data))
            except Exception as e:
                QMessageBox.critical(self, "Error", str(e))
            finally:
                db.close()
            if self.notify_cb:
                self.notify_cb("Tarjeta actualizada")
            self.refresh()

    def _handle_delete(self, acc_id: int):
        reply = QMessageBox.question(
            self, "Eliminar tarjeta", "¿Eliminar esta tarjeta y sus movimientos?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            db = SessionLocal()
            try:
                account_service.delete_account(db, self.user.id, acc_id)
            except Exception as e:
                QMessageBox.critical(self, "Error", str(e))
            finally:
                db.close()
            if self.notify_cb:
                self.notify_cb("Tarjeta eliminada")
            self.refresh()

    def _handle_transfer(self):
        from ui.transactions_view import InternalTransferDialog

        db = SessionLocal()
        try:
            accounts = account_service.get_accounts(db, self.user.id)
        finally:
            db.close()
        if len(accounts) < 2:
            QMessageBox.information(self, "Atención", "Necesitas al menos 2 tarjetas.")
            return
        dlg = InternalTransferDialog(self.user, accounts, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            if self.notify_cb:
                self.notify_cb("Transferencia registrada")
            self.refresh()
