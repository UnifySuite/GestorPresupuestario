"""
Dashboard View (PyQt6): Brief, readable financial summary, KPIs,
Gasto Fijo / Gasto Personal / Ahorro allocation, card balances, and upcoming payments.
"""
from datetime import date
from typing import Callable

from PyQt6.QtCore import Qt, QRectF
from PyQt6.QtGui import QColor, QFont, QPainter
from PyQt6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)
from sqlalchemy import extract, func

from core.currencies import format_money
from db.database import SessionLocal
from models.models import Account, Transaction, User
from services.account_service import get_account_type_label, get_accounts
from services.auth_service import update_monthly_income
from services.budget_service import get_budget_summary
from services.installment_service import get_installment_summary, get_installments
from services.planned_expense_service import current_month_key, get_planned_expenses
from services.transaction_service import get_transaction_count

__all__ = ["DashboardView", "format_money"]


class AllocationBarChart(QWidget):
    """Stacked bar showing Gasto Fijo / Gasto Personal / Ahorro / Libre."""

    def __init__(self, segments: list[tuple[str, float, str]], parent=None):
        super().__init__(parent)
        self.segments = segments
        self.setMinimumHeight(34)
        self.setMaximumHeight(34)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = self.width()
        bar_y = 6
        bar_h = 20
        radius = 8

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor("#202030"))
        painter.drawRoundedRect(QRectF(0, bar_y, w, bar_h), radius, radius)

        total = sum(max(0.0, v) for _, v, _ in self.segments)
        if total <= 0:
            painter.setPen(QColor("#64748b"))
            painter.setFont(QFont("Segoe UI", 9))
            painter.drawText(QRectF(0, bar_y, w, bar_h), Qt.AlignmentFlag.AlignCenter, "Sin egresos este mes")
            return

        x = 0.0
        non_zero = [(lbl, v, col) for lbl, v, col in self.segments if v > 0]
        for idx, (_, val, color_hex) in enumerate(non_zero):
            seg_w = (val / total) * w
            if idx == len(non_zero) - 1:
                seg_w = max(0.0, w - x)
            painter.setBrush(QColor(color_hex))
            painter.drawRoundedRect(QRectF(x, bar_y, max(4.0, seg_w), bar_h), 4, 4)
            x += seg_w


class MetricCard(QFrame):
    def __init__(
        self,
        label: str,
        value: str,
        subtext: str,
        color: str = "#818cf8",
        action_text: str | None = None,
        action_cb: Callable | None = None,
    ):
        super().__init__()
        self.setObjectName("card")
        self.setMinimumHeight(114)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 14, 16, 14)
        layout.setSpacing(6)

        top_row = QHBoxLayout()
        lbl_title = QLabel(label)
        lbl_title.setObjectName("metric_lbl")
        top_row.addWidget(lbl_title)
        top_row.addStretch()
        if action_text and action_cb:
            btn = QPushButton(action_text)
            btn.setStyleSheet("padding: 3px 9px; font-size: 11px;")
            btn.clicked.connect(action_cb)
            top_row.addWidget(btn)
        layout.addLayout(top_row)

        val_lbl = QLabel(value)
        val_lbl.setObjectName("metric_val")
        val_lbl.setStyleSheet(f"color: {color};")
        layout.addWidget(val_lbl)

        sub_lbl = QLabel(subtext)
        sub_lbl.setObjectName("subtitle")
        sub_lbl.setWordWrap(True)
        layout.addWidget(sub_lbl)


class DashboardView(QWidget):
    def __init__(self, user: User, navigate_cb: Callable[[int], None] | None = None, parent=None):
        super().__init__(parent)
        self.user = user
        self.navigate_cb = navigate_cb

        outer = QVBoxLayout(self)
        outer.setContentsMargins(24, 20, 24, 20)
        outer.setSpacing(14)

        h_top = QHBoxLayout()
        title_box = QVBoxLayout()
        lbl_head = QLabel("Dashboard")
        lbl_head.setObjectName("title")
        lbl_sub = QLabel("Resumen del mes.")
        lbl_sub.setObjectName("subtitle")
        title_box.addWidget(lbl_head)
        title_box.addWidget(lbl_sub)
        h_top.addLayout(title_box)
        h_top.addStretch()

        btn_salary = QPushButton("Definir Sueldo")
        btn_salary.clicked.connect(self._edit_salary)
        h_top.addWidget(btn_salary)

        btn_sync = QPushButton("Sincronizar Correos")
        btn_sync.setObjectName("btn_primary")
        btn_sync.clicked.connect(lambda: self._go(6))
        h_top.addWidget(btn_sync)
        outer.addLayout(h_top)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.content_widget = QWidget()
        self.content_layout = QVBoxLayout(self.content_widget)
        self.content_layout.setContentsMargins(0, 4, 4, 16)
        self.content_layout.setSpacing(16)
        scroll.setWidget(self.content_widget)
        outer.addWidget(scroll, 1)

        self.refresh()

    def _go(self, page_index: int):
        if self.navigate_cb:
            self.navigate_cb(page_index)

    def _clear_layout(self, layout):
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
            elif item.layout() is not None:
                self._clear_layout(item.layout())

    def _edit_salary(self):
        current_sal = float(getattr(self.user, "monthly_income", 0.0) or 0.0)
        val, ok = QInputDialog.getDouble(
            self,
            "Sueldo Mensual",
            "Monto mensual:",
            current_sal,
            0.0,
            500_000_000.0,
            0,
        )
        if ok:
            db = SessionLocal()
            try:
                updated = update_monthly_income(db, self.user.id, val)
                db.expunge(updated)
                self.user = updated
            finally:
                db.close()
            self.refresh()

    def refresh(self):
        self._clear_layout(self.content_layout)

        db = SessionLocal()
        try:
            today = date.today()
            fresh_user = db.query(User).filter(User.id == self.user.id).first()
            if fresh_user:
                self.user = fresh_user
            code = self.user.currency_code or "CLP"
            salary = float(self.user.monthly_income or 0.0)

            accounts = get_accounts(db, self.user.id)
            total_balance = sum(float(a.current_balance or 0.0) for a in accounts)
            liquid_balance = sum(
                float(a.current_balance or 0.0)
                for a in accounts
                if a.type in ("checking", "vista", "rut", "wallet", "cash")
            )

            income_month = float(
                db.query(func.coalesce(func.sum(Transaction.amount), 0.0))
                .join(Account)
                .filter(
                    Account.user_id == self.user.id,
                    Transaction.type == "INCOME",
                    Transaction.status == "CLASSIFIED",
                    extract("year", Transaction.transaction_date) == today.year,
                    extract("month", Transaction.transaction_date) == today.month,
                )
                .scalar()
                or 0.0
            )

            expenses_month = float(
                db.query(func.coalesce(func.sum(Transaction.amount), 0.0))
                .join(Account)
                .filter(
                    Account.user_id == self.user.id,
                    Transaction.type == "EXPENSE",
                    Transaction.status == "CLASSIFIED",
                    extract("year", Transaction.transaction_date) == today.year,
                    extract("month", Transaction.transaction_date) == today.month,
                )
                .scalar()
                or 0.0
            )

            pending_count = get_transaction_count(db, self.user.id, status_filter="PENDING")
            inst_summary = get_installment_summary(db, self.user.id)
            budgets = get_budget_summary(db, self.user.id, today.year, today.month)
            planned_items = get_planned_expenses(db, self.user.id, only_active=True)
            active_debts = get_installments(db, self.user.id, status_filter="ACTIVE")

            # Hero Summary
            hero = QFrame()
            hero.setObjectName("hero_card")
            hero_lay = QVBoxLayout(hero)
            hero_lay.setContentsMargins(18, 14, 18, 14)
            hero_lay.setSpacing(4)

            month_names = [
                "", "Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio",
                "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre",
            ]
            lbl_h_title = QLabel(f"{month_names[today.month]} {today.year}")
            lbl_h_title.setStyleSheet("font-size: 16px; font-weight: 700; color: #ffffff;")
            hero_lay.addWidget(lbl_h_title)

            if salary > 0:
                used_pct = round((expenses_month / salary) * 100.0, 1)
                remaining_sal = salary - expenses_month
                if remaining_sal >= 0:
                    summary_text = (
                        f"Sueldo: <b>{format_money(salary, code)}</b> · "
                        f"Usado: <b>{format_money(expenses_month, code)}</b> ({used_pct}%) · "
                        f"Margen: <b>{format_money(remaining_sal, code)}</b>"
                    )
                else:
                    summary_text = (
                        f"Sueldo: <b>{format_money(salary, code)}</b> · "
                        f"Excedido en <b style='color:#f87171'>{format_money(abs(remaining_sal), code)}</b>"
                    )
            else:
                summary_text = "Define tu sueldo mensual para ver porcentajes."

            if pending_count > 0:
                summary_text += f" · <span style='color:#fbbf24'><b>{pending_count}</b> por clasificar</span>"

            lbl_h_body = QLabel(summary_text)
            lbl_h_body.setWordWrap(True)
            lbl_h_body.setStyleSheet("font-size: 13px; color: #cbd5e1;")
            hero_lay.addWidget(lbl_h_body)
            self.content_layout.addWidget(hero)

            # KPI Grid
            grid = QGridLayout()
            grid.setSpacing(14)

            card_liq = MetricCard(
                "Disponible",
                format_money(liquid_balance, code),
                f"Total ({len(accounts)}): {format_money(total_balance, code)}",
                "#818cf8",
                action_text="Tarjetas",
                action_cb=lambda: self._go(5),
            )
            card_inc = MetricCard(
                "Ingresos del mes",
                format_money(income_month, code),
                f"Meta: {format_money(salary, code)}" if salary > 0 else "Ingresos registrados",
                "#4ade80",
            )
            card_exp = MetricCard(
                "Egresos del mes",
                format_money(expenses_month, code),
                f"Cuotas: {format_money(inst_summary.monthly_commitment, code)}/mes" if inst_summary.monthly_commitment > 0 else "Sin cuotas activas",
                "#f87171",
                action_text="Histórico",
                action_cb=lambda: self._go(2),
            )
            card_pend = MetricCard(
                "Por clasificar",
                str(pending_count),
                "Pendientes" if pending_count else "Al día",
                "#fbbf24" if pending_count else "#4ade80",
                action_text="Abrir" if pending_count else None,
                action_cb=(lambda: self._go(1)) if pending_count else None,
            )

            grid.addWidget(card_liq, 0, 0)
            grid.addWidget(card_inc, 0, 1)
            grid.addWidget(card_exp, 0, 2)
            grid.addWidget(card_pend, 0, 3)
            self.content_layout.addLayout(grid)

            # 3-Bucket Allocation
            sec_box = QFrame()
            sec_box.setObjectName("card")
            sec_lay = QVBoxLayout(sec_box)
            sec_lay.setContentsMargins(18, 14, 18, 14)
            sec_lay.setSpacing(12)

            sec_hdr = QHBoxLayout()
            lbl_sec = QLabel("Distribución mensual")
            lbl_sec.setObjectName("section_title")
            sec_hdr.addWidget(lbl_sec)
            sec_hdr.addStretch()
            btn_plan = QPushButton("Plan de Gastos")
            btn_plan.clicked.connect(lambda: self._go(3))
            sec_hdr.addWidget(btn_plan)
            sec_lay.addLayout(sec_hdr)

            b_map = {b.category: b for b in budgets}
            fixed_v = b_map["FIXED"].spent_this_month if "FIXED" in b_map else 0.0
            pers_v = b_map["PERSONAL"].spent_this_month if "PERSONAL" in b_map else 0.0
            sav_v = b_map["SAVINGS"].spent_this_month if "SAVINGS" in b_map else 0.0
            free_v = max(0.0, salary - (fixed_v + pers_v + sav_v)) if salary > 0 else 0.0

            chart_segments = [
                ("Gasto Fijo", fixed_v, "#6366f1"),
                ("Gasto Personal", pers_v, "#f59e0b"),
                ("Ahorro", sav_v, "#10b981"),
            ]
            if free_v > 0:
                chart_segments.append(("Libre", free_v, "#334155"))

            sec_lay.addWidget(AllocationBarChart(chart_segments))

            leg_row = QHBoxLayout()
            leg_row.setSpacing(16)
            for lbl_name, val, col_hex in chart_segments:
                dot = QLabel(
                    f"<span style='color:{col_hex}; font-weight:700;'>■</span> "
                    f"{lbl_name}: <b>{format_money(val, code)}</b>"
                )
                dot.setStyleSheet("font-size: 12px; color: #cbd5e1;")
                leg_row.addWidget(dot)
            leg_row.addStretch()
            sec_lay.addLayout(leg_row)

            cards_row = QHBoxLayout()
            cards_row.setSpacing(12)

            meta_buckets = {
                "FIXED": ("Gasto Fijo", "#6366f1", "Gastado"),
                "PERSONAL": ("Gasto Personal", "#f59e0b", "Gastado"),
                "SAVINGS": ("Ahorro", "#10b981", "Ahorrado"),
            }

            for b in budgets:
                title_b, color_b, verb = meta_buckets.get(b.category, (b.category, "#818cf8", "Usado"))
                bcard = QFrame()
                bcard.setObjectName("inner_panel")
                bl = QVBoxLayout(bcard)
                bl.setContentsMargins(14, 12, 14, 12)
                bl.setSpacing(8)

                r_top = QHBoxLayout()
                lbl_c = QLabel(title_b)
                lbl_c.setStyleSheet(f"font-weight: 700; font-size: 14px; color: {color_b};")
                r_top.addWidget(lbl_c)
                r_top.addStretch()
                if salary > 0:
                    lbl_sp = QLabel(f"{b.salary_pct:.0f}%")
                    lbl_sp.setObjectName("pill_info")
                    r_top.addWidget(lbl_sp)
                bl.addLayout(r_top)

                lbl_amt = QLabel(f"{verb}: {format_money(b.spent_this_month, code)}")
                lbl_amt.setStyleSheet("font-size: 15px; font-weight: 700; color: #ffffff;")
                bl.addWidget(lbl_amt)

                pbar = QProgressBar()
                pbar.setRange(0, 100)
                if b.monthly_limit > 0:
                    real_pct = int(round(b.month_progress_pct))
                    pbar.setValue(min(100, real_pct))
                    pbar.setFormat(f"{real_pct}% de {format_money(b.monthly_limit, code)}")
                    if b.category != "SAVINGS" and real_pct > 100:
                        pbar.setStyleSheet("QProgressBar::chunk { background: #ef4444; }")
                    elif b.category != "SAVINGS" and real_pct >= 85:
                        pbar.setStyleSheet("QProgressBar::chunk { background: #f59e0b; }")
                    else:
                        pbar.setStyleSheet(f"QProgressBar::chunk {{ background: {color_b}; }}")
                else:
                    pbar.setValue(0)
                    pbar.setFormat("Sin meta")
                bl.addWidget(pbar)

                if b.monthly_limit <= 0:
                    status_msg = "Sin presupuesto asignado."
                elif b.category == "SAVINGS":
                    diff = b.monthly_limit - b.spent_this_month
                    status_msg = "Meta cumplida." if diff <= 0 else f"Faltan {format_money(diff, code)}."
                else:
                    diff = b.monthly_limit - b.spent_this_month
                    if diff < 0:
                        status_msg = f"Excedido: {format_money(abs(diff), code)}."
                    else:
                        status_msg = f"Disponible: {format_money(diff, code)}."

                lbl_st = QLabel(status_msg)
                lbl_st.setObjectName("subtitle")
                bl.addWidget(lbl_st)

                cards_row.addWidget(bcard)

            sec_lay.addLayout(cards_row)
            self.content_layout.addWidget(sec_box)

            # Bottom 2 Columns
            bottom_row = QHBoxLayout()
            bottom_row.setSpacing(14)

            cards_panel = QFrame()
            cards_panel.setObjectName("card")
            cp_lay = QVBoxLayout(cards_panel)
            cp_lay.setContentsMargins(16, 14, 16, 14)
            cp_lay.setSpacing(8)

            cp_hdr = QHBoxLayout()
            lbl_cp = QLabel("Saldo por tarjeta")
            lbl_cp.setObjectName("section_title")
            cp_hdr.addWidget(lbl_cp)
            cp_hdr.addStretch()
            btn_acc = QPushButton("Administrar")
            btn_acc.clicked.connect(lambda: self._go(5))
            cp_hdr.addWidget(btn_acc)
            cp_lay.addLayout(cp_hdr)

            if not accounts:
                lbl_empty = QLabel("Sin tarjetas registradas.")
                lbl_empty.setObjectName("subtitle")
                cp_lay.addWidget(lbl_empty)
            else:
                for acc in accounts[:8]:
                    row_f = QFrame()
                    row_f.setObjectName("inner_panel")
                    rl = QHBoxLayout(row_f)
                    rl.setContentsMargins(12, 8, 12, 8)
                    sub_parts = [get_account_type_label(acc.type)]
                    if acc.institution:
                        sub_parts.append(acc.institution)
                    if acc.last4:
                        sub_parts.append(f"•••• {acc.last4}")
                    l_name = QLabel(
                        f"<b>{acc.name}</b><br>"
                        f"<span style='color:#94a3b8; font-size:11px;'>{' · '.join(sub_parts)}</span>"
                    )
                    rl.addWidget(l_name)
                    rl.addStretch()
                    bal_col = "#4ade80" if acc.current_balance >= 0 else "#f87171"
                    l_bal = QLabel(format_money(acc.current_balance, code))
                    l_bal.setStyleSheet(f"font-size: 14px; font-weight: 700; color: {bal_col};")
                    rl.addWidget(l_bal)
                    cp_lay.addWidget(row_f)

            cp_lay.addStretch()
            bottom_row.addWidget(cards_panel, 1)

            up_panel = QFrame()
            up_panel.setObjectName("card")
            up_lay = QVBoxLayout(up_panel)
            up_lay.setContentsMargins(16, 14, 16, 14)
            up_lay.setSpacing(8)

            up_hdr = QHBoxLayout()
            lbl_up = QLabel("Próximos pagos")
            lbl_up.setObjectName("section_title")
            up_hdr.addWidget(lbl_up)
            up_hdr.addStretch()
            btn_debts = QPushButton("Ver Deudas")
            btn_debts.clicked.connect(lambda: self._go(4))
            up_hdr.addWidget(btn_debts)
            up_lay.addLayout(up_hdr)

            mkey = current_month_key(today)
            upcoming: list[tuple[int, str, str, float]] = []

            for p in planned_items:
                if p.last_paid_month == mkey:
                    continue
                day_num = p.due_day or (p.due_date.day if p.due_date else 32)
                when = f"Día {p.due_day}" if p.due_day else (str(p.due_date) if p.due_date else "Sin fecha")
                upcoming.append((day_num, p.name, when, p.estimated_amount))

            for d in active_debts:
                day_num = d["payment_day"] or (d["next_due_date"].day if d["next_due_date"] else 32)
                when = (
                    d["next_due_date"].strftime("%d/%m/%Y")
                    if d["next_due_date"]
                    else (f"Día {d['payment_day']}" if d["payment_day"] else "Sin fecha")
                )
                upcoming.append(
                    (
                        day_num,
                        f"{d['description']} ({d['paid_installments']}/{d['total_installments']})",
                        when,
                        d["installment_amount"],
                    )
                )

            upcoming.sort(key=lambda x: x[0])

            if not upcoming:
                lbl_no_up = QLabel("Sin pagos pendientes este mes.")
                lbl_no_up.setObjectName("subtitle")
                up_lay.addWidget(lbl_no_up)
            else:
                for _, label_u, when_u, amt_u in upcoming[:8]:
                    row_u = QFrame()
                    row_u.setObjectName("inner_panel")
                    ru = QHBoxLayout(row_u)
                    ru.setContentsMargins(12, 8, 12, 8)
                    ru.addWidget(QLabel(f"<b>{label_u}</b><br><span style='color:#94a3b8; font-size:11px;'>{when_u}</span>"))
                    ru.addStretch()
                    l_uamt = QLabel(format_money(amt_u, code))
                    l_uamt.setStyleSheet("font-weight: 700; color: #fbbf24;")
                    ru.addWidget(l_uamt)
                    up_lay.addWidget(row_u)

            up_lay.addStretch()
            bottom_row.addWidget(up_panel, 1)

            self.content_layout.addLayout(bottom_row)
            self.content_layout.addStretch()
        finally:
            db.close()
