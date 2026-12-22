"""
Per-account data export & import service:
- Full account backup / restore (.json) scoped strictly to the signed-in user
- Human-readable Excel workbook (.xlsx, multi-sheet)
- Spreadsheet-ready CSV (.csv, UTF-8 with BOM for Spanish Excel compatibility)
"""
import csv
import json
from datetime import date, datetime
from pathlib import Path
from typing import Any

from sqlalchemy.orm import Session, joinedload

from core.exceptions import HTTPException, status
from models.models import (
    Account,
    Budget,
    CategorizationRule,
    CategoryTag,
    Installment,
    PlannedExpense,
    Transaction,
    User,
)
from services.account_service import recalculate_balance

BACKUP_SCHEMA_VERSION = 1

_TYPE_LABELS = {
    "INCOME": "Ingreso",
    "EXPENSE": "Egreso",
    "NEUTRAL": "Neutro",
    "TRANSFER": "Entre tarjetas",
}

_STATUS_LABELS = {
    "PENDING": "Pendiente",
    "CLASSIFIED": "Clasificado",
    "TRANSFER": "Transferencia",
}

_GROUP_LABELS = {
    "FIXED": "Gasto Fijo",
    "PERSONAL": "Gasto Personal",
    "SAVINGS": "Ahorro",
    "TRANSFER": "Transferencia",
    "DEPOSIT": "Depósito",
}


def _iso_date(val: date | None) -> str | None:
    return val.isoformat() if val else None


def _iso_dt(val: datetime | None) -> str | None:
    return val.replace(microsecond=0).isoformat(sep=" ") if val else None


def _parse_date(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(str(raw).strip()[:10])
    except ValueError:
        return None


def _parse_dt(raw: str | None) -> datetime | None:
    if not raw:
        return None
    try:
        return datetime.fromisoformat(str(raw).strip()).replace(microsecond=0)
    except ValueError:
        return None


def _get_user_or_404(db: Session, user_id: int) -> User:
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Perfil no encontrado.")
    return user


# ---------------------------------------------------------------------------
# 1. Full Account Backup Export (.json)
# ---------------------------------------------------------------------------
def export_user_backup_json(db: Session, user_id: int, file_path: str | Path) -> dict[str, int]:
    """Export all financial data for one user into a portable JSON backup file."""
    user = _get_user_or_404(db, user_id)

    accounts = db.query(Account).filter(Account.user_id == user.id).order_by(Account.id.asc()).all()
    account_ids = [a.id for a in accounts]

    tags = db.query(CategoryTag).filter(CategoryTag.user_id == user.id).order_by(CategoryTag.id.asc()).all()

    transactions: list[Transaction] = []
    if account_ids:
        transactions = (
            db.query(Transaction)
            .options(joinedload(Transaction.tags))
            .filter(Transaction.account_id.in_(account_ids))
            .order_by(Transaction.id.asc())
            .all()
        )

    planned = (
        db.query(PlannedExpense)
        .filter(PlannedExpense.user_id == user.id)
        .order_by(PlannedExpense.id.asc())
        .all()
    )
    installments = (
        db.query(Installment)
        .filter(Installment.user_id == user.id)
        .order_by(Installment.id.asc())
        .all()
    )
    budgets = db.query(Budget).filter(Budget.user_id == user.id).order_by(Budget.id.asc()).all()
    rules = (
        db.query(CategorizationRule)
        .filter(CategorizationRule.user_id == user.id)
        .order_by(CategorizationRule.id.asc())
        .all()
    )

    payload: dict[str, Any] = {
        "schema_version": BACKUP_SCHEMA_VERSION,
        "app": "Gestor Presupuestario",
        "exported_at": datetime.now().replace(microsecond=0).isoformat(sep=" "),
        "profile": {
            "username": user.username,
            "currency_code": user.currency_code,
            "locale": user.locale,
            "monthly_income": float(user.monthly_income or 0.0),
        },
        "accounts": [
            {
                "id": a.id,
                "name": a.name,
                "type": a.type,
                "institution": a.institution,
                "last4": a.last4,
                "email_keywords": a.email_keywords,
                "initial_balance": float(a.initial_balance or 0.0),
                "balance_anchor_at": _iso_dt(a.balance_anchor_at),
                "current_balance": float(a.current_balance or 0.0),
                "currency_code": a.currency_code,
                "color": a.color,
            }
            for a in accounts
        ],
        "category_tags": [
            {
                "id": t.id,
                "name": t.name,
                "default_group": t.default_group,
                "color": t.color,
                "is_default": bool(t.is_default),
            }
            for t in tags
        ],
        "transactions": [
            {
                "id": tx.id,
                "account_id": tx.account_id,
                "type": tx.type,
                "status": tx.status,
                "category": tx.category,
                "amount": float(tx.amount or 0.0),
                "description": tx.description,
                "raw_description": tx.raw_description,
                "source_email": tx.source_email,
                "source_message_id": tx.source_message_id,
                "notes": tx.notes,
                "linked_transaction_id": tx.linked_transaction_id,
                "transaction_date": _iso_date(tx.transaction_date),
                "occurred_at": _iso_dt(tx.occurred_at),
                "tag_ids": [tg.id for tg in tx.tags],
            }
            for tx in transactions
        ],
        "planned_expenses": [
            {
                "account_id": p.account_id,
                "name": p.name,
                "group": p.group,
                "estimated_amount": float(p.estimated_amount or 0.0),
                "due_day": p.due_day,
                "due_date": _iso_date(p.due_date),
                "last_paid_month": p.last_paid_month,
                "is_active": bool(p.is_active),
                "notes": p.notes,
            }
            for p in planned
        ],
        "installments": [
            {
                "account_id": ins.account_id,
                "description": ins.description,
                "creditor": ins.creditor,
                "total_amount": float(ins.total_amount or 0.0),
                "installment_amount": float(ins.installment_amount or 0.0),
                "total_installments": int(ins.total_installments or 1),
                "paid_installments": int(ins.paid_installments or 0),
                "start_date": _iso_date(ins.start_date),
                "payment_day": ins.payment_day,
                "next_due_date": _iso_date(ins.next_due_date),
                "category": ins.category,
                "notes": ins.notes,
                "status": ins.status,
            }
            for ins in installments
        ],
        "budgets": [
            {
                "category": b.category,
                "monthly_limit": float(b.monthly_limit or 0.0),
                "annual_limit": float(b.annual_limit) if b.annual_limit is not None else None,
                "year": int(b.year),
                "month": int(b.month),
            }
            for b in budgets
        ],
        "rules": [
            {
                "keyword": r.keyword,
                "category": r.category,
                "is_active": bool(r.is_active),
                "priority": int(r.priority or 0),
            }
            for r in rules
        ],
    }

    target = Path(file_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")

    return {
        "accounts": len(accounts),
        "transactions": len(transactions),
        "category_tags": len(tags),
        "planned_expenses": len(planned),
        "installments": len(installments),
    }


# ---------------------------------------------------------------------------
# 2. Full Account Backup Import (.json)
# ---------------------------------------------------------------------------
def import_user_backup_json(db: Session, user_id: int, file_path: str | Path) -> dict[str, int]:
    """
    Restore a JSON backup into the specified user's account.
    Replaces financial data for this account while preserving credentials (PIN, recovery code, IMAP).
    """
    user = _get_user_or_404(db, user_id)

    try:
        raw = Path(file_path).read_text(encoding="utf-8")
        data = json.loads(raw)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Archivo de respaldo inválido: {exc}",
        )

    if not isinstance(data, dict) or "schema_version" not in data or "accounts" not in data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El archivo no corresponde a un respaldo de Gestor Presupuestario.",
        )

    if int(data.get("schema_version", 0)) > BACKUP_SCHEMA_VERSION:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Este respaldo fue creado con una versión más reciente de la aplicación.",
        )

    # Clear existing financial data for THIS user only (preserve login, PIN, recovery code & IMAP)
    old_acc_ids = [r[0] for r in db.query(Account.id).filter(Account.user_id == user.id).all()]
    if old_acc_ids:
        (
            db.query(Transaction)
            .filter(Transaction.account_id.in_(old_acc_ids))
            .update({Transaction.linked_transaction_id: None}, synchronize_session="fetch")
        )
        db.flush()
        db.query(Transaction).filter(Transaction.account_id.in_(old_acc_ids)).delete(synchronize_session=False)

    db.query(PlannedExpense).filter(PlannedExpense.user_id == user.id).delete(synchronize_session=False)
    db.query(Installment).filter(Installment.user_id == user.id).delete(synchronize_session=False)
    db.query(Budget).filter(Budget.user_id == user.id).delete(synchronize_session=False)
    db.query(CategorizationRule).filter(CategorizationRule.user_id == user.id).delete(synchronize_session=False)
    db.query(CategoryTag).filter(CategoryTag.user_id == user.id).delete(synchronize_session=False)
    db.query(Account).filter(Account.user_id == user.id).delete(synchronize_session=False)
    db.flush()

    # Update profile preferences if present
    prof = data.get("profile") or {}
    if prof.get("currency_code"):
        user.currency_code = str(prof["currency_code"]).upper()[:3]
    if prof.get("locale"):
        user.locale = str(prof["locale"])[:10]
    if "monthly_income" in prof:
        user.monthly_income = max(0.0, float(prof.get("monthly_income") or 0.0))

    # Recreate accounts
    acc_map: dict[int, int] = {}
    new_accounts: list[Account] = []
    for item in data.get("accounts") or []:
        acc = Account(
            user_id=user.id,
            name=str(item.get("name") or "Cuenta"),
            type=str(item.get("type") or "checking"),
            institution=item.get("institution"),
            last4=item.get("last4"),
            email_keywords=item.get("email_keywords"),
            initial_balance=float(item.get("initial_balance") or 0.0),
            balance_anchor_at=_parse_dt(item.get("balance_anchor_at")) or datetime.now().replace(microsecond=0),
            current_balance=float(item.get("current_balance") or 0.0),
            currency_code=str(item.get("currency_code") or user.currency_code).upper()[:3],
            color=item.get("color") or "#6366f1",
            icon="",
        )
        db.add(acc)
        db.flush()
        if item.get("id") is not None:
            acc_map[int(item["id"])] = acc.id
        new_accounts.append(acc)

    # Recreate category tags
    tag_map: dict[int, CategoryTag] = {}
    seen_tag_names: set[str] = set()
    for item in data.get("category_tags") or []:
        tname = str(item.get("name") or "").strip()
        if not tname or tname.lower() in seen_tag_names:
            continue
        seen_tag_names.add(tname.lower())
        tag = CategoryTag(
            user_id=user.id,
            name=tname[:60],
            default_group=str(item.get("default_group") or "PERSONAL"),
            color=item.get("color") or "#6366f1",
            icon="",
            is_default=bool(item.get("is_default", False)),
        )
        db.add(tag)
        db.flush()
        if item.get("id") is not None:
            tag_map[int(item["id"])] = tag

    # Recreate transactions (pass 1: insert, pass 2: restore linked_transaction_id)
    tx_map: dict[int, Transaction] = {}
    pending_links: list[tuple[Transaction, int]] = []
    tx_count = 0
    for item in data.get("transactions") or []:
        old_acc_id = item.get("account_id")
        new_acc_id = acc_map.get(int(old_acc_id)) if old_acc_id is not None else None
        if not new_acc_id:
            continue
        tx_date = _parse_date(item.get("transaction_date")) or date.today()
        occ = _parse_dt(item.get("occurred_at")) or datetime(tx_date.year, tx_date.month, tx_date.day)
        tx = Transaction(
            account_id=new_acc_id,
            type=str(item.get("type") or "EXPENSE"),
            status=str(item.get("status") or "PENDING"),
            category=item.get("category"),
            amount=float(item.get("amount") or 0.0),
            description=str(item.get("description") or "Movimiento"),
            raw_description=item.get("raw_description"),
            source_email=item.get("source_email"),
            source_message_id=item.get("source_message_id"),
            notes=item.get("notes"),
            transaction_date=tx_date,
            occurred_at=occ,
        )
        for old_tid in (item.get("tag_ids") or [])[:3]:
            tg = tag_map.get(int(old_tid))
            if tg is not None:
                tx.tags.append(tg)
        db.add(tx)
        db.flush()
        tx_count += 1
        if item.get("id") is not None:
            tx_map[int(item["id"])] = tx
        if item.get("linked_transaction_id") is not None:
            pending_links.append((tx, int(item["linked_transaction_id"])))

    for tx, old_linked_id in pending_links:
        linked = tx_map.get(old_linked_id)
        if linked is not None:
            tx.linked_transaction_id = linked.id

    # Recreate planned expenses
    planned_count = 0
    for item in data.get("planned_expenses") or []:
        old_acc_id = item.get("account_id")
        pe = PlannedExpense(
            user_id=user.id,
            account_id=acc_map.get(int(old_acc_id)) if old_acc_id is not None else None,
            name=str(item.get("name") or "Gasto")[:120],
            group=str(item.get("group") or "FIXED"),
            estimated_amount=float(item.get("estimated_amount") or 0.0),
            due_day=item.get("due_day"),
            due_date=_parse_date(item.get("due_date")),
            last_paid_month=item.get("last_paid_month"),
            is_active=bool(item.get("is_active", True)),
            notes=item.get("notes"),
        )
        db.add(pe)
        planned_count += 1

    # Recreate installments / debts
    inst_count = 0
    for item in data.get("installments") or []:
        old_acc_id = item.get("account_id")
        ins = Installment(
            user_id=user.id,
            account_id=acc_map.get(int(old_acc_id)) if old_acc_id is not None else None,
            description=str(item.get("description") or "Deuda"),
            creditor=item.get("creditor"),
            total_amount=float(item.get("total_amount") or 0.0),
            installment_amount=float(item.get("installment_amount") or 0.0),
            total_installments=max(1, int(item.get("total_installments") or 1)),
            paid_installments=max(0, int(item.get("paid_installments") or 0)),
            start_date=_parse_date(item.get("start_date")) or date.today(),
            payment_day=item.get("payment_day"),
            next_due_date=_parse_date(item.get("next_due_date")),
            category=str(item.get("category") or "PERSONAL"),
            notes=item.get("notes"),
            status=str(item.get("status") or "ACTIVE"),
        )
        db.add(ins)
        inst_count += 1

    # Recreate budgets & rules
    for item in data.get("budgets") or []:
        db.add(
            Budget(
                user_id=user.id,
                category=str(item.get("category") or "FIXED"),
                monthly_limit=float(item.get("monthly_limit") or 0.0),
                annual_limit=float(item["annual_limit"]) if item.get("annual_limit") is not None else None,
                year=int(item.get("year") or date.today().year),
                month=int(item.get("month") or date.today().month),
            )
        )

    for item in data.get("rules") or []:
        db.add(
            CategorizationRule(
                user_id=user.id,
                keyword=str(item.get("keyword") or ""),
                category=str(item.get("category") or "PERSONAL"),
                is_active=bool(item.get("is_active", True)),
                priority=int(item.get("priority") or 0),
            )
        )

    db.commit()

    # Recalculate balances accurately using balance_anchor_at
    for acc in new_accounts:
        recalculate_balance(db, acc.id)

    return {
        "accounts": len(new_accounts),
        "transactions": tx_count,
        "category_tags": len(seen_tag_names),
        "planned_expenses": planned_count,
        "installments": inst_count,
    }


# ---------------------------------------------------------------------------
# 3. Export Movements to CSV (.csv)
# ---------------------------------------------------------------------------
def export_user_csv(db: Session, user_id: int, file_path: str | Path) -> int:
    """Export all movements of the user to a UTF-8-BOM CSV file."""
    user = _get_user_or_404(db, user_id)
    accounts = {
        a.id: a.name
        for a in db.query(Account).filter(Account.user_id == user.id).all()
    }
    transactions: list[Transaction] = []
    if accounts:
        transactions = (
            db.query(Transaction)
            .options(joinedload(Transaction.tags))
            .filter(Transaction.account_id.in_(list(accounts.keys())))
            .order_by(Transaction.transaction_date.desc(), Transaction.id.desc())
            .all()
        )

    target = Path(file_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f)
        writer.writerow([
            "Fecha",
            "Hora",
            "Tarjeta",
            "Tipo",
            "Estado",
            "Bloque",
            "Categorías",
            "Descripción",
            "Monto",
            "Notas",
            "Correo origen",
        ])
        for tx in transactions:
            time_str = tx.occurred_at.strftime("%H:%M") if tx.occurred_at else ""
            tags_str = ", ".join(t.name for t in tx.tags)
            writer.writerow([
                tx.transaction_date.isoformat() if tx.transaction_date else "",
                time_str,
                accounts.get(tx.account_id, ""),
                _TYPE_LABELS.get(tx.type, tx.type),
                _STATUS_LABELS.get(tx.status, tx.status),
                _GROUP_LABELS.get(tx.category or "", tx.category or ""),
                tags_str,
                tx.description or "",
                round(float(tx.amount or 0.0), 2),
                tx.notes or "",
                tx.source_email or "",
            ])
    return len(transactions)


# ---------------------------------------------------------------------------
# 4. Export Full Report to Excel (.xlsx)
# ---------------------------------------------------------------------------
def export_user_excel(db: Session, user_id: int, file_path: str | Path) -> dict[str, int]:
    """Export a clean multi-sheet Excel workbook (.xlsx) for the user's account."""
    try:
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill
        from openpyxl.utils import get_column_letter
    except ImportError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Falta la librería openpyxl para exportar a Excel: {exc}",
        )

    user = _get_user_or_404(db, user_id)
    accounts = db.query(Account).filter(Account.user_id == user.id).order_by(Account.id.asc()).all()
    acc_names = {a.id: a.name for a in accounts}

    transactions: list[Transaction] = []
    if accounts:
        transactions = (
            db.query(Transaction)
            .options(joinedload(Transaction.tags))
            .filter(Transaction.account_id.in_(list(acc_names.keys())))
            .order_by(Transaction.transaction_date.desc(), Transaction.id.desc())
            .all()
        )

    planned = (
        db.query(PlannedExpense)
        .filter(PlannedExpense.user_id == user.id)
        .order_by(PlannedExpense.group.asc(), PlannedExpense.name.asc())
        .all()
    )
    installments = (
        db.query(Installment)
        .filter(Installment.user_id == user.id)
        .order_by(Installment.status.asc(), Installment.id.desc())
        .all()
    )
    tags = db.query(CategoryTag).filter(CategoryTag.user_id == user.id).order_by(CategoryTag.name.asc()).all()

    wb = Workbook()
    header_fill = PatternFill(start_color="2563EB", end_color="2563EB", fill_type="solid")
    header_font = Font(bold=True, color="FFFFFF", size=11)
    bold_font = Font(bold=True, size=11)

    def _style_sheet(ws, headers: list[str], rows: list[list[Any]], money_cols: set[int] | None = None):
        ws.append(headers)
        for col_idx in range(1, len(headers) + 1):
            cell = ws.cell(row=1, column=col_idx)
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="left", vertical="center")
        for r in rows:
            ws.append(r)
        if money_cols:
            for row_idx in range(2, len(rows) + 2):
                for c_idx in money_cols:
                    ws.cell(row=row_idx, column=c_idx).number_format = "#,##0"
        ws.freeze_panes = "A2"
        for col_idx in range(1, len(headers) + 1):
            col_letter = get_column_letter(col_idx)
            max_len = max(
                len(str(ws.cell(row=r_i, column=col_idx).value or ""))
                for r_i in range(1, len(rows) + 2)
            )
            ws.column_dimensions[col_letter].width = min(max(max_len + 4, 12), 42)

    # Sheet 1: Resumen
    ws_sum = wb.active
    ws_sum.title = "Resumen"
    total_available = sum(float(a.current_balance or 0.0) for a in accounts if a.type != "savings")
    total_savings = sum(float(a.current_balance or 0.0) for a in accounts if a.type == "savings")
    sum_rows = [
        ["Perfil", user.username],
        ["Moneda", user.currency_code],
        ["Fecha de exportación", datetime.now().strftime("%Y-%m-%d %H:%M")],
        ["Sueldo mensual configurado", round(float(user.monthly_income or 0.0), 2)],
        ["Total disponible", round(total_available, 2)],
        ["Total ahorro", round(total_savings, 2)],
        ["Patrimonio total", round(total_available + total_savings, 2)],
        ["Tarjetas registradas", len(accounts)],
        ["Movimientos registrados", len(transactions)],
        ["Deudas activas", sum(1 for i in installments if i.status == "ACTIVE")],
    ]
    _style_sheet(ws_sum, ["Indicador", "Valor"], sum_rows)
    for r_idx in (5, 6, 7, 8):
        ws_sum.cell(row=r_idx, column=2).number_format = "#,##0"
        ws_sum.cell(row=r_idx, column=1).font = bold_font

    # Sheet 2: Movimientos
    ws_tx = wb.create_sheet("Movimientos")
    tx_rows = [
        [
            tx.transaction_date.isoformat() if tx.transaction_date else "",
            tx.occurred_at.strftime("%H:%M") if tx.occurred_at else "",
            acc_names.get(tx.account_id, ""),
            _TYPE_LABELS.get(tx.type, tx.type),
            _STATUS_LABELS.get(tx.status, tx.status),
            _GROUP_LABELS.get(tx.category or "", tx.category or ""),
            ", ".join(t.name for t in tx.tags),
            tx.description or "",
            round(float(tx.amount or 0.0), 2),
            tx.notes or "",
        ]
        for tx in transactions
    ]
    _style_sheet(
        ws_tx,
        ["Fecha", "Hora", "Tarjeta", "Tipo", "Estado", "Bloque", "Categorías", "Descripción", "Monto", "Notas"],
        tx_rows,
        money_cols={9},
    )

    # Sheet 3: Tarjetas
    ws_acc = wb.create_sheet("Tarjetas")
    acc_rows = [
        [
            a.name,
            a.institution or "",
            a.type,
            round(float(a.initial_balance or 0.0), 2),
            a.balance_anchor_at.strftime("%Y-%m-%d %H:%M") if a.balance_anchor_at else "",
            round(float(a.current_balance or 0.0), 2),
            a.currency_code,
        ]
        for a in accounts
    ]
    _style_sheet(
        ws_acc,
        ["Tarjeta", "Entidad", "Tipo", "Pie inicial", "Saldo válido desde", "Saldo actual", "Moneda"],
        acc_rows,
        money_cols={4, 6},
    )

    # Sheet 4: Plan de Gastos
    ws_plan = wb.create_sheet("Plan de Gastos")
    plan_rows = [
        [
            p.name,
            _GROUP_LABELS.get(p.group, p.group),
            round(float(p.estimated_amount or 0.0), 2),
            p.due_day if p.due_day is not None else "",
            p.last_paid_month or "",
            "Activo" if p.is_active else "Inactivo",
            p.notes or "",
        ]
        for p in planned
    ]
    _style_sheet(
        ws_plan,
        ["Nombre", "Bloque", "Monto estimado", "Día de pago", "Último mes pagado", "Estado", "Notas"],
        plan_rows,
        money_cols={3},
    )

    # Sheet 5: Deudas
    ws_debt = wb.create_sheet("Deudas")
    debt_rows = [
        [
            ins.description,
            ins.creditor or "",
            round(float(ins.total_amount or 0.0), 2),
            round(float(ins.installment_amount or 0.0), 2),
            f"{ins.paid_installments}/{ins.total_installments}",
            ins.payment_day if ins.payment_day is not None else "",
            ins.next_due_date.isoformat() if ins.next_due_date else "",
            "Activa" if ins.status == "ACTIVE" else "Pagada",
            ins.notes or "",
        ]
        for ins in installments
    ]
    _style_sheet(
        ws_debt,
        ["Descripción", "Acreedor", "Costo total", "Cuota", "Progreso", "Día pago", "Próximo pago", "Estado", "Notas"],
        debt_rows,
        money_cols={3, 4},
    )

    # Sheet 6: Categorías
    ws_tags = wb.create_sheet("Categorías")
    tag_rows = [[t.name, _GROUP_LABELS.get(t.default_group, t.default_group)] for t in tags]
    _style_sheet(ws_tags, ["Categoría", "Bloque por defecto"], tag_rows)

    target = Path(file_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    wb.save(str(target))

    return {
        "accounts": len(accounts),
        "transactions": len(transactions),
        "planned_expenses": len(planned),
        "installments": len(installments),
    }
