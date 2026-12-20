"""
Accounts / Cards Management View (PyQt6).
Includes `Saldo válido desde` (fecha y hora de corte) so historical movements stay in
analytics without double-counting against the current card balance.
"""
from datetime import datetime

from PyQt6.QtCore import QDateTime
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QComboBox,
    QDateTimeEdit,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.currencies import format_money
from db.database import SessionLocal
from models.models import Account, User
from schemas.schemas import AccountCreate, AccountUpdate
from services import account_service
from services.account_service import ACCOUNT_TYPE_LABELS, KNOWN_INSTITUTIONS, get_account_type_label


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

        # Initial balance + anchor timestamp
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
        btn_now.setToolTip("Fijar a este momento")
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
            "- Movimientos anteriores: quedan en tu Histórico y Dashboard, pero NO suman ni restan al saldo actual.\n"
            "- Movimientos posteriores: SÍ actualizan tu saldo actual.\n\n"
            "Así puedes sincronizar correos antiguos sin alterar el dinero que tienes hoy.",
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
    def __init__(self, user: User, parent=None):
        super().__init__(parent)
        self.user = user

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        h_head = QHBoxLayout()
        v_title = QVBoxLayout()
        lbl_head = QLabel("Tarjetas y Cuentas")
        lbl_head.setObjectName("title")
        lbl_sub = QLabel("Pie inicial, fecha de corte y saldos actuales.")
        lbl_sub.setObjectName("subtitle")
        v_title.addWidget(lbl_head)
        v_title.addWidget(lbl_sub)
        h_head.addLayout(v_title)
        h_head.addStretch()

        btn_transfer = QPushButton("Transferir entre tarjetas")
        btn_transfer.clicked.connect(self._handle_transfer)
        h_head.addWidget(btn_transfer)

        btn_add = QPushButton("+ Nueva Tarjeta")
        btn_add.setObjectName("btn_primary")
        btn_add.clicked.connect(self._handle_add)
        h_head.addWidget(btn_add)
        layout.addLayout(h_head)

        self.h_kpis = QHBoxLayout()
        self.h_kpis.setSpacing(12)
        layout.addLayout(self.h_kpis)

        self.table = QTableWidget()
        self.table.setColumnCount(8)
        self.table.setHorizontalHeaderLabels([
            "Tarjeta / Cuenta",
            "Banco / Entidad",
            "Tipo",
            "Pie Inicial",
            "Válido desde",
            "Saldo Actual",
            "Detección",
            "Acciones",
        ])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        self.table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setAlternatingRowColors(True)
        layout.addWidget(self.table, 1)

        self.refresh()

    def _clear_kpis(self):
        while self.h_kpis.count():
            item = self.h_kpis.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _make_kpi(self, label: str, value: str, color: str) -> QFrame:
        f = QFrame()
        f.setObjectName("card")
        vl = QVBoxLayout(f)
        vl.setContentsMargins(16, 12, 16, 12)
        l_lbl = QLabel(label)
        l_lbl.setObjectName("metric_lbl")
        l_val = QLabel(value)
        l_val.setStyleSheet(f"font-size: 20px; font-weight: 700; color: {color};")
        vl.addWidget(l_lbl)
        vl.addWidget(l_val)
        return f

    def refresh(self):
        self._clear_kpis()
        db = SessionLocal()
        try:
            accounts = account_service.get_accounts(db, self.user.id)
            code = self.user.currency_code or "CLP"

            liquid = sum(a.current_balance for a in accounts if a.type in ("checking", "vista", "rut", "wallet", "cash"))
            savings_total = sum(a.current_balance for a in accounts if a.type == "savings")
            total_all = sum(a.current_balance for a in accounts)

            self.h_kpis.addWidget(self._make_kpi("DISPONIBLE", format_money(liquid, code), "#818cf8"))
            self.h_kpis.addWidget(self._make_kpi("AHORRO", format_money(savings_total, code), "#4ade80"))
            self.h_kpis.addWidget(self._make_kpi("TOTAL", format_money(total_all, code), "#38bdf8"))
            self.h_kpis.addWidget(self._make_kpi("TARJETAS", str(len(accounts)), "#fbbf24"))

            self.table.setRowCount(len(accounts))
            for row, acc in enumerate(accounts):
                self.table.setRowHeight(row, 44)
                self.table.setItem(row, 0, QTableWidgetItem(acc.name))
                self.table.setItem(row, 1, QTableWidgetItem(acc.institution or "—"))
                self.table.setItem(row, 2, QTableWidgetItem(get_account_type_label(acc.type)))
                self.table.setItem(row, 3, QTableWidgetItem(format_money(acc.initial_balance, code)))

                anchor_txt = acc.balance_anchor_at.strftime("%d/%m/%Y %H:%M") if acc.balance_anchor_at else "—"
                self.table.setItem(row, 4, QTableWidgetItem(anchor_txt))

                cur_item = QTableWidgetItem(format_money(acc.current_balance, code))
                cur_item.setForeground(QColor("#4ade80") if acc.current_balance >= 0 else QColor("#f87171"))
                self.table.setItem(row, 5, cur_item)

                hints = []
                if acc.last4:
                    hints.append(f"•••• {acc.last4}")
                if acc.email_keywords:
                    hints.append(acc.email_keywords)
                self.table.setItem(row, 6, QTableWidgetItem(" | ".join(hints) if hints else "Por nombre"))

                w_act = QWidget()
                h_act = QHBoxLayout(w_act)
                h_act.setContentsMargins(4, 2, 4, 2)
                h_act.setSpacing(6)

                acc_id = acc.id
                btn_edit = QPushButton("Editar")
                btn_edit.setStyleSheet("padding: 4px 10px; font-size: 11px;")
                btn_edit.clicked.connect(lambda _, a_id=acc_id: self._handle_edit(a_id))
                h_act.addWidget(btn_edit)

                btn_del = QPushButton("Eliminar")
                btn_del.setObjectName("btn_danger")
                btn_del.setStyleSheet("padding: 4px 10px; font-size: 11px;")
                btn_del.clicked.connect(lambda _, a_id=acc_id: self._handle_delete(a_id))
                h_act.addWidget(btn_del)

                self.table.setCellWidget(row, 7, w_act)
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
            self.refresh()

    def _handle_delete(self, acc_id: int):
        reply = QMessageBox.question(
            self,
            "Eliminar tarjeta",
            "¿Eliminar esta tarjeta y sus movimientos?",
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
            self.refresh()
