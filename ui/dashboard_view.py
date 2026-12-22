"""
Dashboard View (Resumen) — Structure 5.
Centered Hero Balance, 3 animated bucket cards (Fijo / Personal / Ahorro),
AnimatedDonutChart, card balances, and upcoming payments.
"""
from datetime import date
from typing import Callable

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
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
from ui.animations import AnimatedDonutChart, AnimatedProgressBar
from ui.styles import get_palette

__all__ = ["DashboardView", "format_money"]


class DashboardView(QWidget):
    def __init__(
        self,
        user: User,
        navigate_cb: Callable[[int], None] | None = None,
        notify_cb: Callable[[str], None] | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self.user = user
        self.navigate_cb = navigate_cb
        self.notify_cb = notify_cb

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.content_widget = QWidget()
        self.content_layout = QVBoxLayout(self.content_widget)
        self.content_layout.setContentsMargins(2, 6, 6, 16)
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
            if self.notify_cb:
                self.notify_cb("Sueldo mensual actualizado")
            self.refresh()

    def refresh(self):
        self._clear_layout(self.content_layout)
        pal = get_palette()

        db = SessionLocal()
        try:
            today = date.today()
            fresh_user = db.query(User).filter(User.id == self.user.id).first()
            if fresh_user:
                db.expunge(fresh_user)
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

            # ── 1. Centered Hero Balance Card ───────────────────────────────
            hero = QFrame()
            hero.setObjectName("hero_card")
            hl = QVBoxLayout(hero)
            hl.setContentsMargins(26, 22, 26, 22)
            hl.setSpacing(8)
            hl.setAlignment(Qt.AlignmentFlag.AlignCenter)

            lbl_h_cap = QLabel("DISPONIBLE EN TUS TARJETAS")
            lbl_h_cap.setObjectName("metric_lbl")
            lbl_h_cap.setAlignment(Qt.AlignmentFlag.AlignCenter)
            hl.addWidget(lbl_h_cap)

            lbl_h_val = QLabel(format_money(liquid_balance, code))
            lbl_h_val.setObjectName("hero_val")
            lbl_h_val.setAlignment(Qt.AlignmentFlag.AlignCenter)
            hl.addWidget(lbl_h_val)

            if salary > 0:
                margin = salary - expenses_month
                m_col = pal["green"] if margin >= 0 else pal["red"]
                meta_txt = (
                    f"Sueldo {format_money(salary, code)}  ·  "
                    f"Egresos {format_money(expenses_month, code)}  ·  "
                    f"Margen libre <b style='color:{m_col}'>{format_money(margin, code)}</b>"
                )
            else:
                meta_txt = (
                    f"Patrimonio total {format_money(total_balance, code)}  ·  "
                    f"Ingresos {format_money(income_month, code)}  ·  "
                    f"Egresos {format_money(expenses_month, code)}"
                )

            lbl_meta = QLabel(meta_txt)
            lbl_meta.setObjectName("subtitle")
            lbl_meta.setAlignment(Qt.AlignmentFlag.AlignCenter)
            lbl_meta.setWordWrap(True)
            hl.addWidget(lbl_meta)

            h_btns = QHBoxLayout()
            h_btns.setSpacing(8)
            h_btns.addStretch()

            btn_sal = QPushButton("Definir Sueldo")
            btn_sal.clicked.connect(self._edit_salary)
            h_btns.addWidget(btn_sal)

            if pending_count > 0:
                btn_cls = QPushButton(f"Clasificar pendientes ({pending_count})")
                btn_cls.setObjectName("btn_primary")
                btn_cls.setMinimumWidth(btn_cls.sizeHint().width())
                btn_cls.clicked.connect(lambda: self._go(0))
                h_btns.addWidget(btn_cls)
            else:
                btn_sync = QPushButton("Sincronizar correos")
                btn_sync.setObjectName("btn_primary")
                btn_sync.clicked.connect(lambda: self._go(6))
                h_btns.addWidget(btn_sync)

            h_btns.addStretch()
            hl.addSpacing(4)
            hl.addLayout(h_btns)
            self.content_layout.addWidget(hero)

            # ── 2. Three Animated Bucket Cards (Fijo / Personal / Ahorro) ───
            row_buckets = QHBoxLayout()
            row_buckets.setSpacing(14)

            meta_buckets = {
                "FIXED": ("Gasto Fijo", pal["accent"], "Gastado"),
                "PERSONAL": ("Gasto Personal", pal["amber"], "Gastado"),
                "SAVINGS": ("Ahorro", pal["green"], "Ahorrado"),
            }

            for b in budgets:
                title_b, color_b, verb = meta_buckets.get(b.category, (b.category, pal["accent"], "Usado"))
                bcard = QFrame()
                bcard.setObjectName("card")
                bl = QVBoxLayout(bcard)
                bl.setContentsMargins(18, 16, 18, 16)
                bl.setSpacing(9)

                r_top = QHBoxLayout()
                lbl_c = QLabel(title_b)
                lbl_c.setStyleSheet("font-size: 13px; font-weight: 700;")
                r_top.addWidget(lbl_c)
                r_top.addStretch()
                pct_label = f"{b.salary_pct:.0f}%" if salary > 0 else (f"{b.month_progress_pct:.0f}%" if b.monthly_limit > 0 else "—")
                lbl_pct = QLabel(pct_label)
                lbl_pct.setStyleSheet(f"font-size: 12px; font-weight: 700; color: {color_b};")
                r_top.addWidget(lbl_pct)
                bl.addLayout(r_top)

                lbl_amt = QLabel(format_money(b.spent_this_month, code))
                lbl_amt.setStyleSheet("font-size: 22px; font-weight: 800;")
                bl.addWidget(lbl_amt)

                bar_pct = b.month_progress_pct if b.monthly_limit > 0 else (b.salary_pct if salary > 0 else 0.0)
                bar_col = color_b
                if b.category != "SAVINGS" and b.monthly_limit > 0 and b.month_progress_pct > 100:
                    bar_col = pal["red"]
                bl.addWidget(AnimatedProgressBar(target_pct=min(100.0, bar_pct), color=bar_col, height=9))

                if b.monthly_limit <= 0:
                    sub_txt = "Sin meta en Plan de Gastos"
                elif b.category == "SAVINGS":
                    diff = b.monthly_limit - b.spent_this_month
                    sub_txt = "Meta cumplida" if diff <= 0 else f"Faltan {format_money(diff, code)} de {format_money(b.monthly_limit, code)}"
                else:
                    diff = b.monthly_limit - b.spent_this_month
                    sub_txt = (
                        f"Excedido: {format_money(abs(diff), code)}"
                        if diff < 0
                        else f"Plan: {format_money(b.monthly_limit, code)} · Libre: {format_money(diff, code)}"
                    )

                lbl_st = QLabel(sub_txt)
                lbl_st.setObjectName("subtitle")
                bl.addWidget(lbl_st)

                row_buckets.addWidget(bcard)

            self.content_layout.addLayout(row_buckets)

            # ── 3. Bottom 2-Column Section: Donut + Cards & Upcoming ────────
            bottom = QHBoxLayout()
            bottom.setSpacing(14)

            # Left: Donut + Monthly numbers
            donut_card = QFrame()
            donut_card.setObjectName("card")
            dl = QVBoxLayout(donut_card)
            dl.setContentsMargins(18, 16, 18, 16)
            dl.setSpacing(12)

            d_hdr = QHBoxLayout()
            lbl_d = QLabel("Balance del mes")
            lbl_d.setObjectName("section_title")
            d_hdr.addWidget(lbl_d)
            d_hdr.addStretch()
            btn_plan = QPushButton("Plan de Gastos")
            btn_plan.setStyleSheet("padding: 4px 10px; font-size: 11px;")
            btn_plan.clicked.connect(lambda: self._go(3))
            d_hdr.addWidget(btn_plan)
            dl.addLayout(d_hdr)

            b_map = {b.category: b for b in budgets}
            fixed_v = b_map["FIXED"].spent_this_month if "FIXED" in b_map else 0.0
            pers_v = b_map["PERSONAL"].spent_this_month if "PERSONAL" in b_map else 0.0
            sav_v = b_map["SAVINGS"].spent_this_month if "SAVINGS" in b_map else 0.0
            free_v = max(0.0, salary - (fixed_v + pers_v + sav_v)) if salary > 0 else 0.0

            segments = [
                ("Fijo", fixed_v, pal["accent"]),
                ("Personal", pers_v, pal["amber"]),
                ("Ahorro", sav_v, pal["green"]),
            ]
            if free_v > 0:
                segments.append(("Libre", free_v, pal["border_strong"]))

            used_pct_str = f"{int(round(expenses_month / salary * 100))}%" if salary > 0 else format_money(expenses_month, code)
            center_sub = "del sueldo" if salary > 0 else "egresos"

            d_body = QHBoxLayout()
            d_body.setSpacing(18)
            donut = AnimatedDonutChart(segments, center_title=used_pct_str, center_sub=center_sub, size=144)
            d_body.addWidget(donut)

            d_stats = QVBoxLayout()
            d_stats.setSpacing(8)
            d_stats.addStretch()
            for lbl_n, val_n, col_n in [
                ("Ingresos del mes", format_money(income_month, code), pal["green"]),
                ("Egresos del mes", format_money(expenses_month, code), pal["red"]),
                ("Cuotas de deudas", f"{format_money(inst_summary.monthly_commitment, code)}/mes", pal["amber"]),
                ("Deuda pendiente", format_money(inst_summary.total_active_debt, code), pal["muted"]),
            ]:
                r_s = QHBoxLayout()
                l_k = QLabel(lbl_n)
                l_k.setObjectName("subtitle")
                l_v = QLabel(val_n)
                l_v.setStyleSheet(f"font-size: 13px; font-weight: 700; color: {col_n};")
                r_s.addWidget(l_k)
                r_s.addStretch()
                r_s.addWidget(l_v)
                d_stats.addLayout(r_s)
            d_stats.addStretch()
            d_body.addLayout(d_stats, 1)
            dl.addLayout(d_body)
            bottom.addWidget(donut_card, 1)

            # Right: Cards + Upcoming Payments
            right_col = QVBoxLayout()
            right_col.setSpacing(14)

            cards_box = QFrame()
            cards_box.setObjectName("card")
            cl = QVBoxLayout(cards_box)
            cl.setContentsMargins(18, 14, 18, 14)
            cl.setSpacing(8)

            c_hdr = QHBoxLayout()
            lbl_c = QLabel("Tarjetas")
            lbl_c.setObjectName("section_title")
            c_hdr.addWidget(lbl_c)
            c_hdr.addStretch()
            btn_c = QPushButton("Administrar")
            btn_c.setStyleSheet("padding: 4px 10px; font-size: 11px;")
            btn_c.clicked.connect(lambda: self._go(5))
            c_hdr.addWidget(btn_c)
            cl.addLayout(c_hdr)

            if not accounts:
                l_e = QLabel("Sin tarjetas registradas.")
                l_e.setObjectName("subtitle")
                cl.addWidget(l_e)
            else:
                for acc in accounts[:4]:
                    rf = QFrame()
                    rf.setObjectName("inner_panel")
                    rl = QHBoxLayout(rf)
                    rl.setContentsMargins(12, 8, 12, 8)
                    rl.addWidget(QLabel(f"<b>{acc.name}</b> <span style='color:{pal['muted']}; font-size:11px;'>({get_account_type_label(acc.type)})</span>"))
                    rl.addStretch()
                    bcol = pal["green"] if acc.current_balance >= 0 else pal["red"]
                    lb = QLabel(format_money(acc.current_balance, code))
                    lb.setStyleSheet(f"font-weight: 700; color: {bcol};")
                    rl.addWidget(lb)
                    cl.addWidget(rf)
            right_col.addWidget(cards_box)

            up_box = QFrame()
            up_box.setObjectName("card")
            ul = QVBoxLayout(up_box)
            ul.setContentsMargins(18, 14, 18, 14)
            ul.setSpacing(8)

            u_hdr = QHBoxLayout()
            lbl_u = QLabel("Próximos pagos")
            lbl_u.setObjectName("section_title")
            u_hdr.addWidget(lbl_u)
            u_hdr.addStretch()
            btn_u = QPushButton("Deudas")
            btn_u.setStyleSheet("padding: 4px 10px; font-size: 11px;")
            btn_u.clicked.connect(lambda: self._go(4))
            u_hdr.addWidget(btn_u)
            ul.addLayout(u_hdr)

            mkey = current_month_key(today)
            upcoming: list[tuple[int, str, str, float]] = []
            for p in planned_items:
                if p.last_paid_month == mkey:
                    continue
                dnum = p.due_day or (p.due_date.day if p.due_date else 32)
                when = f"Día {p.due_day}" if p.due_day else (p.due_date.strftime("%d/%m") if p.due_date else "Sin fecha")
                upcoming.append((dnum, p.name, when, p.estimated_amount))
            for d in active_debts:
                dnum = d["payment_day"] or (d["next_due_date"].day if d["next_due_date"] else 32)
                when = d["next_due_date"].strftime("%d/%m") if d["next_due_date"] else (f"Día {d['payment_day']}" if d["payment_day"] else "Sin fecha")
                upcoming.append((dnum, f"{d['description']} ({d['paid_installments']}/{d['total_installments']})", when, d["installment_amount"]))
            upcoming.sort(key=lambda x: x[0])

            if not upcoming:
                l_nu = QLabel("Sin pagos pendientes este mes.")
                l_nu.setObjectName("subtitle")
                ul.addWidget(l_nu)
            else:
                for _, name_u, when_u, amt_u in upcoming[:4]:
                    ru = QFrame()
                    ru.setObjectName("inner_panel")
                    rul = QHBoxLayout(ru)
                    rul.setContentsMargins(12, 7, 12, 7)
                    rul.addWidget(QLabel(f"<b>{name_u}</b> <span style='color:{pal['muted']}; font-size:11px;'>· {when_u}</span>"))
                    rul.addStretch()
                    la = QLabel(format_money(amt_u, code))
                    la.setStyleSheet(f"font-weight: 700; color: {pal['amber']};")
                    rul.addWidget(la)
                    ul.addWidget(ru)
            right_col.addWidget(up_box)

            bottom.addLayout(right_col, 1)
            self.content_layout.addLayout(bottom)
            self.content_layout.addStretch()
        finally:
            db.close()
