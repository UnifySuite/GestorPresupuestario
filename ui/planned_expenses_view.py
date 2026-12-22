"""
Planned Expenses & Monthly Salary View — Structure 5.
Top salary card + segmented pill switcher (Gastos Fijos / Gastos Personales / Ahorro)
+ clean row-cards with 1-click Pagado/Pendiente toggle.
"""
from datetime import date
from typing import Callable

from PyQt6.QtCore import QDate, Qt
from PyQt6.QtWidgets import (
    QButtonGroup,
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
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from core.currencies import format_money
from db.database import SessionLocal
from models.models import Account, PlannedExpense, User
from schemas.schemas import PlannedExpenseCreate, PlannedExpenseUpdate
from services import account_service, auth_service, planned_expense_service
from services.category_service import BUDGET_GROUP_LABELS
from ui.styles import get_palette


class PlannedExpenseDialog(QDialog):
    def __init__(
        self,
        accounts: list[Account],
        default_group: str = "FIXED",
        item: PlannedExpense | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.item = item
        self.setWindowTitle("Editar Gasto" if item else "Nuevo Gasto Planificado")
        self.resize(430, 440)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        layout.setContentsMargins(22, 20, 22, 20)

        layout.addWidget(QLabel("Nombre:"))
        self.txt_name = QLineEdit()
        self.txt_name.setPlaceholderText("Ej. Arriendo, Internet, Ahorro")
        if item:
            self.txt_name.setText(item.name)
        layout.addWidget(self.txt_name)

        h_row = QHBoxLayout()
        v1 = QVBoxLayout()
        v1.addWidget(QLabel("Bloque:"))
        self.cb_group = QComboBox()
        for code in ("FIXED", "PERSONAL", "SAVINGS"):
            self.cb_group.addItem(BUDGET_GROUP_LABELS[code], code)
        target_grp = item.group if item else default_group
        idx = self.cb_group.findData(target_grp)
        if idx >= 0:
            self.cb_group.setCurrentIndex(idx)
        v1.addWidget(self.cb_group)

        v2 = QVBoxLayout()
        v2.addWidget(QLabel("Monto mensual:"))
        self.spn_amount = QDoubleSpinBox()
        self.spn_amount.setRange(0, 500_000_000)
        self.spn_amount.setDecimals(0)
        self.spn_amount.setSingleStep(5_000)
        self.spn_amount.setPrefix("$ ")
        if item:
            self.spn_amount.setValue(item.estimated_amount)
        v2.addWidget(self.spn_amount)

        h_row.addLayout(v1)
        h_row.addLayout(v2)
        layout.addLayout(h_row)

        pay_frame = QFrame()
        pay_frame.setObjectName("inner_panel")
        pay_lay = QVBoxLayout(pay_frame)
        pay_lay.setContentsMargins(12, 10, 12, 10)
        pay_lay.setSpacing(8)
        pay_lay.addWidget(QLabel("<b>Fecha de pago (opcional)</b>"))

        h_pay = QHBoxLayout()
        self.chk_day = QCheckBox("Día del mes:")
        self.spn_day = QSpinBox()
        self.spn_day.setRange(1, 31)
        self.spn_day.setValue(item.due_day if (item and item.due_day) else 5)
        self.chk_day.setChecked(bool(item and item.due_day))
        self.spn_day.setEnabled(self.chk_day.isChecked())
        self.chk_day.toggled.connect(self.spn_day.setEnabled)
        h_pay.addWidget(self.chk_day)
        h_pay.addWidget(self.spn_day)
        h_pay.addStretch()
        pay_lay.addLayout(h_pay)

        h_date = QHBoxLayout()
        self.chk_date = QCheckBox("Fecha específica:")
        self.date_due = QDateEdit()
        self.date_due.setCalendarPopup(True)
        if item and item.due_date:
            self.date_due.setDate(QDate(item.due_date.year, item.due_date.month, item.due_date.day))
            self.chk_date.setChecked(True)
        else:
            self.date_due.setDate(QDate.currentDate())
            self.chk_date.setChecked(False)
        self.date_due.setEnabled(self.chk_date.isChecked())
        self.chk_date.toggled.connect(self.date_due.setEnabled)
        h_date.addWidget(self.chk_date)
        h_date.addWidget(self.date_due)
        h_date.addStretch()
        pay_lay.addLayout(h_date)
        layout.addWidget(pay_frame)

        layout.addWidget(QLabel("Tarjeta (opcional):"))
        self.cb_acc = QComboBox()
        self.cb_acc.addItem("(Sin especificar)", None)
        for acc in accounts:
            self.cb_acc.addItem(acc.name, acc.id)
        if item and item.account_id:
            a_idx = self.cb_acc.findData(item.account_id)
            if a_idx >= 0:
                self.cb_acc.setCurrentIndex(a_idx)
        layout.addWidget(self.cb_acc)

        layout.addWidget(QLabel("Nota (opcional):"))
        self.txt_notes = QLineEdit()
        if item and item.notes:
            self.txt_notes.setText(item.notes)
        layout.addWidget(self.txt_notes)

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

    def _save(self):
        if not self.txt_name.text().strip():
            QMessageBox.warning(self, "Atención", "Ingresa un nombre.")
            return
        self.accept()

    def get_data(self) -> dict:
        due_day = self.spn_day.value() if self.chk_day.isChecked() else None
        due_date = None
        if self.chk_date.isChecked():
            qd = self.date_due.date()
            due_date = date(qd.year(), qd.month(), qd.day())
        return {
            "name": self.txt_name.text().strip(),
            "group": self.cb_group.currentData(),
            "estimated_amount": self.spn_amount.value(),
            "due_day": due_day,
            "due_date": due_date,
            "account_id": self.cb_acc.currentData(),
            "notes": self.txt_notes.text().strip() or None,
        }


class PlannedExpensesView(QWidget):
    def __init__(
        self,
        user: User,
        on_user_updated: Callable | None = None,
        notify_cb: Callable[[str], None] | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.user = user
        self.on_user_updated = on_user_updated
        self.notify_cb = notify_cb
        self._active_group = "FIXED"

        layout = QVBoxLayout(self)
        layout.setContentsMargins(2, 4, 2, 0)
        layout.setSpacing(14)

        # Top Salary Hero Card
        sal_card = QFrame()
        sal_card.setObjectName("hero_card")
        sal_lay = QHBoxLayout(sal_card)
        sal_lay.setContentsMargins(20, 16, 20, 16)
        sal_lay.setSpacing(14)

        sal_left = QVBoxLayout()
        sal_left.setSpacing(3)
        l_cap = QLabel("SUELDO / GANANCIA MENSUAL")
        l_cap.setObjectName("metric_lbl")
        self.lbl_sal_summary = QLabel("Total planificado: $0")
        self.lbl_sal_summary.setObjectName("subtitle")
        sal_left.addWidget(l_cap)
        sal_left.addWidget(self.lbl_sal_summary)
        sal_lay.addLayout(sal_left, 1)

        self.spn_salary = QDoubleSpinBox()
        self.spn_salary.setRange(0, 500_000_000)
        self.spn_salary.setDecimals(0)
        self.spn_salary.setSingleStep(50_000)
        self.spn_salary.setPrefix("$ ")
        self.spn_salary.setFixedWidth(180)
        sal_lay.addWidget(self.spn_salary)

        btn_save_sal = QPushButton("Guardar sueldo")
        btn_save_sal.setObjectName("btn_primary")
        btn_save_sal.clicked.connect(self._save_salary)
        sal_lay.addWidget(btn_save_sal)
        layout.addWidget(sal_card)

        # Segmented Group Switcher + Add Button
        ctrl_row = QHBoxLayout()
        seg_bar = QFrame()
        seg_bar.setObjectName("seg_bar")
        seg_lay = QHBoxLayout(seg_bar)
        seg_lay.setContentsMargins(4, 4, 4, 4)
        seg_lay.setSpacing(3)

        self._seg_group = QButtonGroup(self)
        self._seg_buttons: dict[str, QPushButton] = {}
        for gcode, label in [
            ("FIXED", "Gastos Fijos"),
            ("PERSONAL", "Gastos Personales"),
            ("SAVINGS", "Ahorro"),
        ]:
            b = QPushButton(label)
            b.setObjectName("seg_btn")
            b.setCheckable(True)
            b.setChecked(gcode == self._active_group)
            b.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(lambda _, g=gcode: self._set_group(g))
            self._seg_group.addButton(b)
            seg_lay.addWidget(b)
            self._seg_buttons[gcode] = b

        ctrl_row.addWidget(seg_bar)
        ctrl_row.addStretch()

        btn_add = QPushButton("+ Agregar")
        btn_add.setObjectName("btn_primary")
        btn_add.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
        btn_add.clicked.connect(self._handle_add)
        ctrl_row.addWidget(btn_add)
        layout.addLayout(ctrl_row)

        # Scrollable Row-Cards
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.list_widget = QWidget()
        self.list_layout = QVBoxLayout(self.list_widget)
        self.list_layout.setContentsMargins(0, 2, 4, 12)
        self.list_layout.setSpacing(10)
        scroll.setWidget(self.list_widget)
        layout.addWidget(scroll, 1)

        self.refresh()

    def _set_group(self, g: str):
        self._active_group = g
        self.refresh()

    def _clear_list(self):
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _save_salary(self):
        db = SessionLocal()
        try:
            updated = auth_service.update_monthly_income(db, self.user.id, self.spn_salary.value())
            db.expunge(updated)
            self.user = updated
        finally:
            db.close()
        if self.on_user_updated:
            self.on_user_updated()
        if self.notify_cb:
            self.notify_cb("Sueldo mensual actualizado")
        self.refresh()

    def refresh(self):
        self._clear_list()
        pal = get_palette()

        db = SessionLocal()
        try:
            fresh_user = auth_service.get_user_by_id(db, self.user.id)
            if fresh_user:
                db.expunge(fresh_user)
                self.user = fresh_user

            code = self.user.currency_code or "CLP"
            salary = float(self.user.monthly_income or 0.0)
            self.spn_salary.setValue(salary)

            items = planned_expense_service.get_planned_expenses(db, self.user.id)
            totals = planned_expense_service.get_planned_totals(db, self.user.id)
            mkey = planned_expense_service.current_month_key()

            free_margin = salary - totals["TOTAL"]
            if salary > 0:
                m_col = pal["accent"] if free_margin >= 0 else pal["red"]
                self.lbl_sal_summary.setText(
                    f"Planificado: <b>{format_money(totals['TOTAL'], code)}</b>  ·  "
                    f"Margen libre: <b style='color:{m_col}'>{format_money(free_margin, code)}</b>"
                )
            else:
                self.lbl_sal_summary.setText(f"Planificado: <b>{format_money(totals['TOTAL'], code)}</b>")

            self._seg_buttons["FIXED"].setText(f"Fijos ({format_money(totals['FIXED'], code)})")
            self._seg_buttons["PERSONAL"].setText(f"Personales ({format_money(totals['PERSONAL'], code)})")
            self._seg_buttons["SAVINGS"].setText(f"Ahorro ({format_money(totals['SAVINGS'], code)})")

            filtered = [i for i in items if i.group == self._active_group]
            if not filtered:
                empty = QFrame()
                empty.setObjectName("card")
                el = QVBoxLayout(empty)
                el.setContentsMargins(24, 34, 24, 34)
                lbl = QLabel(f"Sin elementos en {BUDGET_GROUP_LABELS[self._active_group]}.")
                lbl.setObjectName("subtitle")
                lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
                el.addWidget(lbl)
                self.list_layout.addWidget(empty)
            else:
                for item in filtered:
                    rc = QFrame()
                    rc.setObjectName("card")
                    rl = QHBoxLayout(rc)
                    rl.setContentsMargins(18, 14, 18, 14)
                    rl.setSpacing(12)

                    left = QVBoxLayout()
                    left.setSpacing(3)
                    l_name = QLabel(f"<b>{item.name}</b>")
                    l_name.setStyleSheet("font-size: 15px;")
                    left.addWidget(l_name)

                    parts = []
                    if item.due_day:
                        parts.append(f"Pago día {item.due_day}")
                    elif item.due_date:
                        parts.append(item.due_date.strftime("%d/%m/%Y"))
                    else:
                        parts.append("Sin fecha fija")
                    if item.account:
                        parts.append(item.account.name)
                    if item.notes:
                        parts.append(item.notes)
                    l_sub = QLabel(" · ".join(parts))
                    l_sub.setObjectName("subtitle")
                    left.addWidget(l_sub)
                    rl.addLayout(left, 1)

                    l_amt = QLabel(format_money(item.estimated_amount, code))
                    l_amt.setStyleSheet("font-size: 16px; font-weight: 800;")
                    rl.addWidget(l_amt)

                    is_paid = item.last_paid_month == mkey
                    item_id = item.id
                    btn_paid = QPushButton("Pagado" if is_paid else "Pendiente")
                    btn_paid.setObjectName("btn_success" if is_paid else "btn_warning")
                    btn_paid.setStyleSheet("padding: 5px 12px; font-size: 11px;")
                    btn_paid.clicked.connect(lambda _, pid=item_id: self._toggle_paid(pid))
                    rl.addWidget(btn_paid)

                    btn_ed = QPushButton("Editar")
                    btn_ed.setStyleSheet("padding: 5px 10px; font-size: 11px;")
                    btn_ed.clicked.connect(lambda _, pid=item_id: self._handle_edit(pid))
                    rl.addWidget(btn_ed)

                    btn_del = QPushButton("Quitar")
                    btn_del.setObjectName("btn_danger")
                    btn_del.setStyleSheet("padding: 5px 10px; font-size: 11px;")
                    btn_del.clicked.connect(lambda _, pid=item_id: self._handle_delete(pid))
                    rl.addWidget(btn_del)

                    self.list_layout.addWidget(rc)

            self.list_layout.addStretch()
        finally:
            db.close()

    def _handle_add(self):
        db = SessionLocal()
        try:
            accounts = account_service.get_accounts(db, self.user.id)
        finally:
            db.close()

        dlg = PlannedExpenseDialog(accounts, default_group=self._active_group, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            db = SessionLocal()
            try:
                planned_expense_service.create_planned_expense(db, self.user, PlannedExpenseCreate(**data))
            except Exception as e:
                QMessageBox.critical(self, "Error", str(e))
            finally:
                db.close()
            if self.notify_cb:
                self.notify_cb("Agregado al plan")
            self.refresh()

    def _handle_edit(self, item_id: int):
        db = SessionLocal()
        try:
            accounts = account_service.get_accounts(db, self.user.id)
            item = db.query(PlannedExpense).filter(PlannedExpense.id == item_id, PlannedExpense.user_id == self.user.id).first()
            if not item:
                return
            db.expunge(item)
        finally:
            db.close()

        dlg = PlannedExpenseDialog(accounts, item=item, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            db = SessionLocal()
            try:
                planned_expense_service.update_planned_expense(db, self.user.id, item_id, PlannedExpenseUpdate(**data))
            except Exception as e:
                QMessageBox.critical(self, "Error", str(e))
            finally:
                db.close()
            if self.notify_cb:
                self.notify_cb("Gasto actualizado")
            self.refresh()

    def _toggle_paid(self, item_id: int):
        db = SessionLocal()
        try:
            planned_expense_service.toggle_paid_this_month(db, self.user.id, item_id)
        finally:
            db.close()
        self.refresh()

    def _handle_delete(self, item_id: int):
        reply = QMessageBox.question(
            self, "Eliminar", "¿Eliminar este gasto?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            db = SessionLocal()
            try:
                planned_expense_service.delete_planned_expense(db, self.user.id, item_id)
            finally:
                db.close()
            if self.notify_cb:
                self.notify_cb("Eliminado del plan")
            self.refresh()
