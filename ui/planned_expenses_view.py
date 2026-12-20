"""
Planned Expenses & Monthly Salary View (PyQt6).
"""
from datetime import date
from typing import Callable

from PyQt6.QtCore import QDate
from PyQt6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDateEdit,
    QDialog,
    QDoubleSpinBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QSpinBox,
    QTabWidget,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)

from core.currencies import format_money
from db.database import SessionLocal
from models.models import Account, PlannedExpense, User
from schemas.schemas import PlannedExpenseCreate, PlannedExpenseUpdate
from services import account_service, auth_service, planned_expense_service
from services.category_service import BUDGET_GROUP_LABELS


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
    def __init__(self, user: User, on_user_updated: Callable | None = None, parent=None):
        super().__init__(parent)
        self.user = user
        self.on_user_updated = on_user_updated

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(14)

        h_head = QHBoxLayout()
        v_t = QVBoxLayout()
        lbl_head = QLabel("Plan de Gastos")
        lbl_head.setObjectName("title")
        lbl_sub = QLabel("Sueldo mensual y gastos planificados.")
        lbl_sub.setObjectName("subtitle")
        v_t.addWidget(lbl_head)
        v_t.addWidget(lbl_sub)
        h_head.addLayout(v_t)
        h_head.addStretch()

        btn_add = QPushButton("+ Agregar")
        btn_add.setObjectName("btn_primary")
        btn_add.clicked.connect(self._handle_add)
        h_head.addWidget(btn_add)
        layout.addLayout(h_head)

        sal_card = QFrame()
        sal_card.setObjectName("hero_card")
        sal_lay = QHBoxLayout(sal_card)
        sal_lay.setContentsMargins(18, 12, 18, 12)
        sal_lay.setSpacing(14)

        l_stitle = QLabel("Sueldo / Ganancia Mensual")
        l_stitle.setStyleSheet("font-size: 14px; font-weight: 700; color: #ffffff;")
        sal_lay.addWidget(l_stitle)
        sal_lay.addStretch()

        self.spn_salary = QDoubleSpinBox()
        self.spn_salary.setRange(0, 500_000_000)
        self.spn_salary.setDecimals(0)
        self.spn_salary.setSingleStep(50_000)
        self.spn_salary.setPrefix("$ ")
        self.spn_salary.setFixedWidth(180)
        sal_lay.addWidget(self.spn_salary)

        btn_save_sal = QPushButton("Guardar Sueldo")
        btn_save_sal.setObjectName("btn_success")
        btn_save_sal.clicked.connect(self._save_salary)
        sal_lay.addWidget(btn_save_sal)
        layout.addWidget(sal_card)

        self.h_kpis = QHBoxLayout()
        self.h_kpis.setSpacing(12)
        layout.addLayout(self.h_kpis)

        self.tabs = QTabWidget()
        self.tables: dict[str, QTableWidget] = {}
        tab_defs = [
            ("FIXED", "Gastos Fijos"),
            ("PERSONAL", "Gastos Personales"),
            ("SAVINGS", "Ahorro"),
            ("ALL", "Todos"),
        ]
        for key, label in tab_defs:
            tbl = self._build_table()
            self.tables[key] = tbl
            self.tabs.addTab(tbl, label)
        layout.addWidget(self.tabs, 1)

        self.refresh()

    def _build_table(self) -> QTableWidget:
        tbl = QTableWidget()
        tbl.setColumnCount(7)
        tbl.setHorizontalHeaderLabels([
            "Nombre",
            "Bloque",
            "Monto",
            "Fecha de pago",
            "Tarjeta",
            "Estado",
            "Acciones",
        ])
        tbl.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        tbl.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        tbl.verticalHeader().setVisible(False)
        tbl.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        tbl.setAlternatingRowColors(True)
        return tbl

    def _clear_kpis(self):
        while self.h_kpis.count():
            item = self.h_kpis.takeAt(0)
            if item.widget():
                item.widget().deleteLater()

    def _make_kpi(self, title: str, val: str, sub: str, color: str) -> QFrame:
        f = QFrame()
        f.setObjectName("card")
        vl = QVBoxLayout(f)
        vl.setContentsMargins(14, 10, 14, 10)
        l1 = QLabel(title)
        l1.setObjectName("metric_lbl")
        l2 = QLabel(val)
        l2.setStyleSheet(f"font-size: 19px; font-weight: 700; color: {color};")
        l3 = QLabel(sub)
        l3.setObjectName("subtitle")
        vl.addWidget(l1)
        vl.addWidget(l2)
        vl.addWidget(l3)
        return f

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
        self.refresh()
        QMessageBox.information(self, "Guardado", "Sueldo mensual actualizado.")

    def refresh(self):
        self._clear_kpis()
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

            def _pct(amount: float) -> str:
                if salary <= 0:
                    return "Sin sueldo definido"
                return f"{(amount / salary * 100):.1f}%"

            self.h_kpis.addWidget(self._make_kpi("GASTOS FIJOS", format_money(totals["FIXED"], code), _pct(totals["FIXED"]), "#818cf8"))
            self.h_kpis.addWidget(self._make_kpi("GASTOS PERSONALES", format_money(totals["PERSONAL"], code), _pct(totals["PERSONAL"]), "#fbbf24"))
            self.h_kpis.addWidget(self._make_kpi("AHORRO", format_money(totals["SAVINGS"], code), _pct(totals["SAVINGS"]), "#4ade80"))

            free_margin = salary - totals["TOTAL"] if salary > 0 else 0.0
            free_color = "#38bdf8" if free_margin >= 0 else "#f87171"
            free_sub = "Sin asignar" if (salary > 0 and free_margin >= 0) else ("Excede sueldo" if salary > 0 else "Total")
            self.h_kpis.addWidget(
                self._make_kpi(
                    "MARGEN LIBRE" if salary > 0 else "TOTAL",
                    format_money(free_margin if salary > 0 else totals["TOTAL"], code),
                    free_sub,
                    free_color,
                )
            )

            for key, tbl in self.tables.items():
                filtered = items if key == "ALL" else [i for i in items if i.group == key]
                tbl.setRowCount(len(filtered))
                for row, item in enumerate(filtered):
                    tbl.setRowHeight(row, 44)
                    title_txt = item.name if not item.notes else f"{item.name} ({item.notes})"
                    tbl.setItem(row, 0, QTableWidgetItem(title_txt))
                    tbl.setItem(row, 1, QTableWidgetItem(BUDGET_GROUP_LABELS.get(item.group, item.group)))
                    tbl.setItem(row, 2, QTableWidgetItem(format_money(item.estimated_amount, code)))

                    if item.due_day:
                        when_txt = f"Día {item.due_day}"
                    elif item.due_date:
                        when_txt = item.due_date.strftime("%d/%m/%Y")
                    else:
                        when_txt = "—"
                    tbl.setItem(row, 3, QTableWidgetItem(when_txt))
                    tbl.setItem(row, 4, QTableWidgetItem(item.account.name if item.account else "—"))

                    is_paid = item.last_paid_month == mkey
                    w_st = QWidget()
                    hs = QHBoxLayout(w_st)
                    hs.setContentsMargins(4, 2, 4, 2)
                    btn_paid = QPushButton("Pagado" if is_paid else "Pendiente")
                    btn_paid.setObjectName("btn_success" if is_paid else "btn_warning")
                    btn_paid.setStyleSheet("padding: 3px 10px; font-size: 11px;")
                    item_id = item.id
                    btn_paid.clicked.connect(lambda _, pid=item_id: self._toggle_paid(pid))
                    hs.addWidget(btn_paid)
                    tbl.setCellWidget(row, 5, w_st)

                    w_act = QWidget()
                    ha = QHBoxLayout(w_act)
                    ha.setContentsMargins(4, 2, 4, 2)
                    ha.setSpacing(6)
                    btn_ed = QPushButton("Editar")
                    btn_ed.setStyleSheet("padding: 4px 8px; font-size: 11px;")
                    btn_ed.clicked.connect(lambda _, pid=item_id: self._handle_edit(pid))
                    ha.addWidget(btn_ed)

                    btn_del = QPushButton("Eliminar")
                    btn_del.setObjectName("btn_danger")
                    btn_del.setStyleSheet("padding: 4px 8px; font-size: 11px;")
                    btn_del.clicked.connect(lambda _, pid=item_id: self._handle_delete(pid))
                    ha.addWidget(btn_del)
                    tbl.setCellWidget(row, 6, w_act)
        finally:
            db.close()

    def _current_tab_group(self) -> str:
        idx = self.tabs.currentIndex()
        return ("FIXED", "PERSONAL", "SAVINGS", "FIXED")[min(idx, 3)]

    def _handle_add(self):
        db = SessionLocal()
        try:
            accounts = account_service.get_accounts(db, self.user.id)
        finally:
            db.close()

        dlg = PlannedExpenseDialog(accounts, default_group=self._current_tab_group(), parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            db = SessionLocal()
            try:
                planned_expense_service.create_planned_expense(db, self.user, PlannedExpenseCreate(**data))
            except Exception as e:
                QMessageBox.critical(self, "Error", str(e))
            finally:
                db.close()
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
            self,
            "Eliminar",
            "¿Eliminar este gasto?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            db = SessionLocal()
            try:
                planned_expense_service.delete_planned_expense(db, self.user.id, item_id)
            finally:
                db.close()
            self.refresh()
