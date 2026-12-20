"""
Planned Expense service: manage user-defined Gastos Fijos, Gastos Personales, and Ahorro items
(name, cost, optional payment day/date, linked card, monthly paid status).
"""
from datetime import date
from sqlalchemy.orm import Session, joinedload

from core.exceptions import HTTPException, status
from models.models import Account, PlannedExpense, User
from schemas.schemas import PlannedExpenseCreate, PlannedExpenseUpdate


def current_month_key(ref: date | None = None) -> str:
    d = ref or date.today()
    return f"{d.year:04d}-{d.month:02d}"


def create_planned_expense(db: Session, user: User, data: PlannedExpenseCreate) -> PlannedExpense:
    group = (data.group or "FIXED").upper()
    if group not in ("FIXED", "PERSONAL", "SAVINGS"):
        group = "FIXED"

    if data.account_id:
        acc = (
            db.query(Account)
            .filter(Account.id == data.account_id, Account.user_id == user.id)
            .first()
        )
        if not acc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tarjeta no encontrada.")

    item = PlannedExpense(
        user_id=user.id,
        account_id=data.account_id,
        name=data.name.strip(),
        group=group,
        estimated_amount=float(data.estimated_amount or 0.0),
        due_day=data.due_day,
        due_date=data.due_date,
        notes=(data.notes or "").strip() or None,
        is_active=data.is_active,
    )
    db.add(item)
    db.commit()
    db.refresh(item)
    return item


def get_planned_expenses(
    db: Session,
    user_id: int,
    group: str | None = None,
    only_active: bool = False,
) -> list[PlannedExpense]:
    query = (
        db.query(PlannedExpense)
        .options(joinedload(PlannedExpense.account))
        .filter(PlannedExpense.user_id == user_id)
    )
    if group:
        query = query.filter(PlannedExpense.group == group.upper())
    if only_active:
        query = query.filter(PlannedExpense.is_active == True)
    return (
        query
        .order_by(PlannedExpense.due_day.asc().nullslast(), PlannedExpense.name.asc())
        .all()
    )


def update_planned_expense(
    db: Session,
    user_id: int,
    item_id: int,
    data: PlannedExpenseUpdate,
) -> PlannedExpense:
    item = (
        db.query(PlannedExpense)
        .filter(PlannedExpense.id == item_id, PlannedExpense.user_id == user_id)
        .first()
    )
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Gasto planificado no encontrado.")

    if data.name is not None and data.name.strip():
        item.name = data.name.strip()
    if data.group is not None:
        g = data.group.upper()
        if g in ("FIXED", "PERSONAL", "SAVINGS"):
            item.group = g
    if data.estimated_amount is not None:
        item.estimated_amount = float(data.estimated_amount)
    if data.due_day is not None:
        item.due_day = data.due_day if data.due_day > 0 else None
    if data.due_date is not None:
        item.due_date = data.due_date
    if data.account_id is not None:
        if data.account_id > 0:
            acc = db.query(Account).filter(Account.id == data.account_id, Account.user_id == user_id).first()
            if not acc:
                raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tarjeta no encontrada.")
            item.account_id = data.account_id
        else:
            item.account_id = None
    if data.notes is not None:
        item.notes = data.notes.strip() or None
    if data.is_active is not None:
        item.is_active = data.is_active

    db.commit()
    db.refresh(item)
    return item


def toggle_paid_this_month(db: Session, user_id: int, item_id: int) -> PlannedExpense:
    """Toggle whether a planned expense has been paid in the current month."""
    item = (
        db.query(PlannedExpense)
        .filter(PlannedExpense.id == item_id, PlannedExpense.user_id == user_id)
        .first()
    )
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Gasto planificado no encontrado.")

    mkey = current_month_key()
    item.last_paid_month = None if item.last_paid_month == mkey else mkey
    db.commit()
    db.refresh(item)
    return item


def delete_planned_expense(db: Session, user_id: int, item_id: int) -> None:
    item = (
        db.query(PlannedExpense)
        .filter(PlannedExpense.id == item_id, PlannedExpense.user_id == user_id)
        .first()
    )
    if not item:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Gasto planificado no encontrado.")
    db.delete(item)
    db.commit()


def get_planned_totals(db: Session, user_id: int) -> dict[str, float]:
    """Return monthly sum of active planned expenses per group and total."""
    items = get_planned_expenses(db, user_id, only_active=True)
    totals = {"FIXED": 0.0, "PERSONAL": 0.0, "SAVINGS": 0.0, "TOTAL": 0.0}
    for item in items:
        amt = float(item.estimated_amount or 0.0)
        if item.group in totals:
            totals[item.group] += amt
        totals["TOTAL"] += amt
    return {k: round(v, 2) for k, v in totals.items()}
