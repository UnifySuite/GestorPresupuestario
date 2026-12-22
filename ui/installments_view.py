"""
Debts & Installments View — Structure 5.
Clean debt cards with AnimatedProgressBar, payment day/date, and 1-click cuota payment.
"""
from datetime import date
from typing import Callable

from PyQt6.QtCore import QDate, Qt
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QRadioButton,
    QScrollArea,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core.currencies import format_money
from db.database import SessionLocal
from models.models import Account, User
from schemas.schemas import InstallmentCreate, InstallmentUpdate
from services import account_service, installment_service
from services.category_service import BUDGET_GROUP_LABELS
from ui.animations import AnimatedProgressBar
from ui.styles import get_palette


class InstallmentFormDialog(QDialog):
    def __init__(self, user: User, accounts: list[Account], inst_data: dict | None = None, parent=None):
        super().__init__(parent)
        self.user = user
        self.accounts = accounts
        self.inst_data = inst_data
        self.setWindowTitle("Editar Deuda" if inst_data else "Nueva Deuda")
        self.resize(490, 580)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(22, 18, 22, 18)

        h_top = QHBoxLayout()
        v_d = QVBoxLayout()
        v_d.addWidget(QLabel("Nombre:"))
        self.txt_desc = QLineEdit()
        self.txt_desc.setPlaceholderText("Ej. Notebook, Crédito")
        if inst_data:
            self.txt_desc.setText(inst_data.get("description", ""))
        v_d.addWidget(self.txt_desc)

        v_c = QVBoxLayout()
        v_c.addWidget(QLabel("Acreedor (opcional):"))
        self.txt_creditor = QLineEdit()
        self.txt_creditor.setPlaceholderText("Ej. Banco, Tienda")
        if inst_data and inst_data.get("creditor"):
            self.txt_creditor.setText(inst_data["creditor"])
        v_c.addWidget(self.txt_creditor)
        h_top.addLayout(v_d, 2)
        h_top.addLayout(v_c, 1)
        layout.addLayout(h_top)

        h_nums = QHBoxLayout()
        v1 = QVBoxLayout()
        v1.addWidget(QLabel("Costo Total:"))
        self.spn_total = QDoubleSpinBox()
        self.spn_total.setRange(0, 500_000_000)
        self.spn_total.setDecimals(0)
        self.spn_total.setSingleStep(10_000)
        self.spn_total.setPrefix("$ ")
        self.spn_total.setValue(inst_data.get("total_amount", 0.0) if inst_data else 0.0)
        self.spn_total.valueChanged.connect(self._auto_calc_cuota)
        v1.addWidget(self.spn_total)

        v2 = QVBoxLayout()
        v2.addWidget(QLabel("Cuotas Totales:"))
        self.spn_cuotas = QSpinBox()
        self.spn_cuotas.setRange(1, 240)
        self.spn_cuotas.setValue(inst_data.get("total_installments", 12) if inst_data else 12)
        self.spn_cuotas.valueChanged.connect(self._auto_calc_cuota)
        v2.addWidget(self.spn_cuotas)

        v3 = QVBoxLayout()
        v3.addWidget(QLabel("Valor Cuota:"))
        self.spn_cuota_amt = QDoubleSpinBox()
        self.spn_cuota_amt.setRange(0, 500_000_000)
        self.spn_cuota_amt.setDecimals(0)
        self.spn_cuota_amt.setPrefix("$ ")
        self.spn_cuota_amt.setValue(inst_data.get("installment_amount", 0.0) if inst_data else 0.0)
        self.spn_cuota_amt.valueChanged.connect(self._resync_paid_from_mode)
        v3.addWidget(self.spn_cuota_amt)

        h_nums.addLayout(v1)
        h_nums.addLayout(v2)
        h_nums.addLayout(v3)
        layout.addLayout(h_nums)

        pay_frame = QFrame()
        pay_frame.setObjectName("inner_panel")
        pay_lay = QVBoxLayout(pay_frame)
        pay_lay.setContentsMargins(12, 10, 12, 10)
        pay_lay.setSpacing(8)
        pay_lay.addWidget(QLabel("<b>Fechas</b>"))

        h_dates = QHBoxLayout()
        vd1 = QVBoxLayout()
        vd1.addWidget(QLabel("Inicio:"))
        self.date_start = QDateEdit()
        self.date_start.setCalendarPopup(True)
        if inst_data and inst_data.get("start_date"):
            sd = inst_data["start_date"]
            self.date_start.setDate(QDate(sd.year, sd.month, sd.day))
        else:
            self.date_start.setDate(QDate.currentDate())
        vd1.addWidget(self.date_start)

        vd2 = QVBoxLayout()
        self.chk_pay_day = QCheckBox("Día mensual:")
        self.spn_pay_day = QSpinBox()
        self.spn_pay_day.setRange(1, 31)
        self.spn_pay_day.setValue(inst_data.get("payment_day") or 5 if inst_data else 5)
        self.chk_pay_day.setChecked(bool(inst_data and inst_data.get("payment_day")))
        self.spn_pay_day.setEnabled(self.chk_pay_day.isChecked())
        self.chk_pay_day.toggled.connect(self.spn_pay_day.setEnabled)
        vd2.addWidget(self.chk_pay_day)
        vd2.addWidget(self.spn_pay_day)

        vd3 = QVBoxLayout()
        self.chk_next_due = QCheckBox("Próximo pago:")
        self.date_next = QDateEdit()
        self.date_next.setCalendarPopup(True)
        if inst_data and inst_data.get("next_due_date"):
            nd = inst_data["next_due_date"]
            self.date_next.setDate(QDate(nd.year, nd.month, nd.day))
            self.chk_next_due.setChecked(True)
        else:
            self.date_next.setDate(QDate.currentDate())
            self.chk_next_due.setChecked(False)
        self.date_next.setEnabled(self.chk_next_due.isChecked())
        self.chk_next_due.toggled.connect(self.date_next.setEnabled)
        vd3.addWidget(self.chk_next_due)
        vd3.addWidget(self.date_next)

        h_dates.addLayout(vd1)
        h_dates.addLayout(vd2)
        h_dates.addLayout(vd3)
        pay_lay.addLayout(h_dates)
        layout.addWidget(pay_frame)

        accum_frame = QFrame()
        accum_frame.setObjectName("inner_panel")
        accum_layout = QVBoxLayout(accum_frame)
        accum_layout.setContentsMargins(12, 10, 12, 10)
        accum_layout.addWidget(QLabel("<b>Avance pagado</b>"))

        btn_group = QHBoxLayout()
        self.rb_months = QRadioButton("Por cuotas")
        self.rb_money = QRadioButton("Por monto ($)")
        self.rb_months.setChecked(True)
        btn_group.addWidget(self.rb_months)
        btn_group.addWidget(self.rb_money)
        accum_layout.addLayout(btn_group)

        self.spn_paid_months = QSpinBox()
        self.spn_paid_months.setRange(0, 240)
        self.spn_paid_months.setValue(inst_data.get("paid_installments", 0) if inst_data else 0)
        accum_layout.addWidget(self.spn_paid_months)

        self.spn_paid_money = QDoubleSpinBox()
        self.spn_paid_money.setRange(0, 500_000_000)
        self.spn_paid_money.setDecimals(0)
        self.spn_paid_money.setPrefix("$ ")
        self.spn_paid_money.setValue(inst_data.get("paid_amount", 0.0) if inst_data else 0.0)
        self.spn_paid_money.setVisible(False)
        self.spn_paid_money.valueChanged.connect(self._sync_paid_money)
        accum_layout.addWidget(self.spn_paid_money)

        self.rb_months.toggled.connect(lambda chk: self.spn_paid_months.setVisible(chk))
        self.rb_money.toggled.connect(lambda chk: self.spn_paid_money.setVisible(chk))
        layout.addWidget(accum_frame)

        h_acc = QHBoxLayout()
        v5 = QVBoxLayout()
        v5.addWidget(QLabel("Tarjeta (opcional):"))
        self.cb_account = QComboBox()
        self.cb_account.addItem("(Sin asignar)", None)
        for acc in self.accounts:
            self.cb_account.addItem(acc.name, acc.id)
        if inst_data and inst_data.get("account_id"):
            idx = self.cb_account.findData(inst_data["account_id"])
            if idx >= 0:
                self.cb_account.setCurrentIndex(idx)
        v5.addWidget(self.cb_account)

        v6 = QVBoxLayout()
        v6.addWidget(QLabel("Bloque:"))
        self.cb_cat = QComboBox()
        for gcode in ("FIXED", "PERSONAL", "SAVINGS"):
            self.cb_cat.addItem(BUDGET_GROUP_LABELS[gcode], gcode)
        if inst_data and inst_data.get("category"):
            idx = self.cb_cat.findData(inst_data["category"])
            if idx >= 0:
                self.cb_cat.setCurrentIndex(idx)
        else:
            self.cb_cat.setCurrentIndex(1)
        v6.addWidget(self.cb_cat)
        h_acc.addLayout(v5)
        h_acc.addLayout(v6)
        layout.addLayout(h_acc)

        layout.addWidget(QLabel("Nota (opcional):"))
        self.txt_notes = QLineEdit()
        if inst_data and inst_data.get("notes"):
            self.txt_notes.setText(inst_data["notes"])
        layout.addWidget(self.txt_notes)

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

    def _auto_calc_cuota(self):
        tot = self.spn_total.value()
        cuotas = max(1, self.spn_cuotas.value())
        if tot > 0:
            self.spn_cuota_amt.blockSignals(True)
            self.spn_cuota_amt.setValue(round(tot / cuotas, 0))
            self.spn_cuota_amt.blockSignals(False)
        self._resync_paid_from_mode()

    def _resync_paid_from_mode(self):
        if self.rb_money.isChecked():
            self._sync_paid_money(self.spn_paid_money.value())

    def _sync_paid_money(self, money: float):
        cuota = self.spn_cuota_amt.value()
        if cuota > 0:
            calc_months = min(self.spn_cuotas.value(), int(round(money / cuota)))
            self.spn_paid_months.setValue(calc_months)

    def _save(self):
        if not self.txt_desc.text().strip():
            QMessageBox.warning(self, "Atención", "Ingresa un nombre.")
            return
        if self.spn_total.value() <= 0:
            QMessageBox.warning(self, "Atención", "El costo total debe ser mayor a 0.")
            return
        self.accept()

    def get_data(self) -> dict:
        qs = self.date_start.date()
        next_due = None
        if self.chk_next_due.isChecked():
            qn = self.date_next.date()
            next_due = date(qn.year(), qn.month(), qn.day())
        return {
            "description": self.txt_desc.text().strip(),
            "creditor": self.txt_creditor.text().strip() or None,
            "total_amount": self.spn_total.value(),
            "installment_amount": self.spn_cuota_amt.value(),
            "total_installments": self.spn_cuotas.value(),
            "paid_installments": min(self.spn_paid_months.value(), self.spn_cuotas.value()),
            "start_date": date(qs.year(), qs.month(), qs.day()),
            "payment_day": self.spn_pay_day.value() if self.chk_pay_day.isChecked() else None,
            "next_due_date": next_due,
            "account_id": self.cb_account.currentData(),
            "category": self.cb_cat.currentData(),
            "notes": self.txt_notes.text().strip() or None,
        }


class InstallmentsView(QWidget):
    def __init__(self, user: User, notify_cb: Callable[[str], None] | None = None, parent=None):
        super().__init__(parent)
        self.user = user
        self.notify_cb = notify_cb

        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 4, 2, 0)
        layout.setSpacing(14)

        h_head = QHBoxLayout()
        v_t = QVBoxLayout()
        lbl_head = QLabel("Deudas")
        lbl_head.setObjectName("title")
        self.lbl_sub = QLabel("Cuotas, fechas de pago y avance.")
        self.lbl_sub.setObjectName("subtitle")
        v_t.addWidget(lbl_head)
        v_t.addWidget(self.lbl_sub)
        h_head.addLayout(v_t, 1)

        btn_add = QPushButton("+ Nueva Deuda")
        btn_add.setObjectName("btn_primary")
        btn_add.clicked.connect(self._handle_add)
        h_head.addWidget(btn_add)
        layout.addLayout(h_head)

        self.h_kpis = QHBoxLayout()
        self.h_kpis.setSpacing(12)
        layout.addLayout(self.h_kpis)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.list_widget = QWidget()
        self.list_layout = QVBoxLayout(self.list_widget)
        self.list_layout.setContentsMargins(0, 2, 4, 12)
        self.list_layout.setSpacing(12)
        scroll.setWidget(self.list_widget)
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
        l1 = QLabel(label)
        l1.setObjectName("metric_lbl")
        l2 = QLabel(value)
        l2.setStyleSheet(f"font-size: 20px; font-weight: 800; color: {color};")
        vl.addWidget(l1)
        vl.addWidget(l2)
        return f

    def refresh(self):
        self._clear_layout(self.h_kpis)
        self._clear_layout(self.list_layout)
        pal = get_palette()

        db = SessionLocal()
        try:
            summary = installment_service.get_installment_summary(db, self.user.id)
            items = installment_service.get_installments(db, self.user.id)
            code = self.user.currency_code or "CLP"

            self.h_kpis.addWidget(self._make_kpi("DEUDA RESTANTE", format_money(summary.total_active_debt, code), pal["red"]))
            self.h_kpis.addWidget(self._make_kpi("CUOTAS ESTE MES", format_money(summary.monthly_commitment, code), pal["amber"]))
            self.h_kpis.addWidget(self._make_kpi("PAGADO", format_money(summary.total_paid_debt, code), pal["green"]))

            if not items:
                empty = QFrame()
                empty.setObjectName("card")
                el = QVBoxLayout(empty)
                el.setContentsMargins(24, 36, 24, 36)
                lbl = QLabel("Sin deudas registradas.")
                lbl.setObjectName("subtitle")
                lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                el.addWidget(lbl)
                self.list_layout.addWidget(empty)
            else:
                for inst in items:
                    is_done = inst["status"] == "COMPLETED" or inst["paid_installments"] >= inst["total_installments"]
                    dc = QFrame()
                    dc.setObjectName("card")
                    dl = QVBoxLayout(dc)
                    dl.setContentsMargins(20, 16, 20, 16)
                    dl.setSpacing(10)

                    # Top row
                    top = QHBoxLayout()
                    left = QVBoxLayout()
                    left.setSpacing(3)

                    title_row = QHBoxLayout()
                    title_row.setSpacing(8)
                    l_name = QLabel(f"<b>{inst['description']}</b>")
                    l_name.setStyleSheet("font-size: 16px;")
                    title_row.addWidget(l_name)
                    if inst.get("creditor"):
                        l_cred = QLabel(inst["creditor"])
                        l_cred.setObjectName("pill_info")
                        title_row.addWidget(l_cred)
                    title_row.addStretch()
                    left.addLayout(title_row)

                    due_parts = [f"Cuota {format_money(inst['installment_amount'], code)}"]
                    if inst.get("next_due_date"):
                        due_parts.append(f"Próximo pago {inst['next_due_date'].strftime('%d/%m/%Y')}")
                    elif inst.get("payment_day"):
                        due_parts.append(f"Día {inst['payment_day']}")
                    if inst.get("account_name"):
                        due_parts.append(inst["account_name"])
                    l_sub = QLabel(" · ".join(due_parts))
                    l_sub.setObjectName("subtitle")
                    left.addWidget(l_sub)
                    top.addLayout(left, 1)

                    if not is_done:
                        btn_pay = QPushButton(f"Pagar cuota {inst['paid_installments'] + 1}/{inst['total_installments']}")
                        btn_pay.setObjectName("btn_success")
                        btn_pay.clicked.connect(lambda _, item=inst: self._handle_pay_next(item))
                        top.addWidget(btn_pay)
                    else:
                        l_done = QLabel("Pagada")
                        l_done.setObjectName("pill_success")
                        top.addWidget(l_done)

                    btn_ed = QPushButton("Editar")
                    btn_ed.setStyleSheet("padding: 6px 10px; font-size: 11px;")
                    btn_ed.clicked.connect(lambda _, item=inst: self._handle_edit(item))
                    top.addWidget(btn_ed)

                    btn_del = QPushButton("Quitar")
                    btn_del.setObjectName("btn_danger")
                    btn_del.setStyleSheet("padding: 6px 10px; font-size: 11px;")
                    btn_del.clicked.connect(lambda _, iid=inst["id"]: self._handle_delete(iid))
                    top.addWidget(btn_del)
                    dl.addLayout(top)

                    # Progress info + animated bar
                    p_meta = QHBoxLayout()
                    l_p1 = QLabel(f"{inst['paid_installments']} de {inst['total_installments']} cuotas ({inst['progress_pct']:.0f}%)")
                    l_p1.setObjectName("subtitle")
                    l_p2 = QLabel(f"<b>Por pagar: {format_money(inst['remaining_amount'], code)}</b> de {format_money(inst['total_amount'], code)}")
                    l_p2.setStyleSheet("font-size: 12px;")
                    p_meta.addWidget(l_p1)
                    p_meta.addStretch()
                    p_meta.addWidget(l_p2)
                    dl.addLayout(p_meta)

                    bar_col = pal["green"] if is_done else pal["accent"]
                    dl.addWidget(AnimatedProgressBar(target_pct=inst["progress_pct"], color=bar_col, height=11))

                    self.list_layout.addWidget(dc)

            self.list_layout.addStretch()
        finally:
            db.close()

    def _handle_add(self):
        db = SessionLocal()
        try:
            accounts = account_service.get_accounts(db, self.user.id)
        finally:
            db.close()
        dlg = InstallmentFormDialog(self.user, accounts, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            db = SessionLocal()
            try:
                installment_service.create_installment(db, self.user, InstallmentCreate(**data))
            except Exception as e:
                QMessageBox.critical(self, "Error", str(e))
            finally:
                db.close()
            if self.notify_cb:
                self.notify_cb("Deuda registrada")
            self.refresh()

    def _handle_edit(self, inst: dict):
        db = SessionLocal()
        try:
            accounts = account_service.get_accounts(db, self.user.id)
        finally:
            db.close()
        dlg = InstallmentFormDialog(self.user, accounts, inst_data=inst, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            db = SessionLocal()
            try:
                installment_service.update_installment(db, self.user.id, inst["id"], InstallmentUpdate(**data))
            except Exception as e:
                QMessageBox.critical(self, "Error", str(e))
            finally:
                db.close()
            if self.notify_cb:
                self.notify_cb("Deuda actualizada")
            self.refresh()

    def _handle_pay_next(self, inst: dict):
        code = self.user.currency_code or "CLP"
        record_expense = False

        if inst.get("account_id"):
            box = QMessageBox(self)
            box.setWindowTitle("Pagar cuota")
            box.setText(
                f"¿Pagar cuota {inst['paid_installments'] + 1}/{inst['total_installments']} "
                f"({format_money(inst['installment_amount'], code)})?"
            )
            btn_both = box.addButton(f"Sí y descontar de {inst.get('account_name')}", QMessageBox.ButtonRole.AcceptRole)
            box.addButton("Solo avanzar cuota", QMessageBox.ButtonRole.YesRole)
            btn_cancel = box.addButton("Cancelar", QMessageBox.ButtonRole.RejectRole)
            box.exec()
            clicked = box.clickedButton()
            if clicked == btn_cancel:
                return
            record_expense = clicked == btn_both
        else:
            reply = QMessageBox.question(
                self, "Pagar cuota",
                f"¿Marcar cuota {inst['paid_installments'] + 1}/{inst['total_installments']} como pagada?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if reply != QMessageBox.StandardButton.Yes:
                return

        db = SessionLocal()
        try:
            installment_service.increment_installment(
                db, self.user.id, inst["id"], record_expense=record_expense, account_id=inst.get("account_id")
            )
        finally:
            db.close()
        if self.notify_cb:
            self.notify_cb(f"Cuota {inst['paid_installments'] + 1}/{inst['total_installments']} pagada")
        self.refresh()

    def _handle_delete(self, inst_id: int):
        reply = QMessageBox.question(
            self, "Eliminar", "¿Eliminar esta deuda?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            db = SessionLocal()
            try:
                installment_service.delete_installment(db, self.user.id, inst_id)
            finally:
                db.close()
            if self.notify_cb:
                self.notify_cb("Deuda eliminada")
            self.refresh()
