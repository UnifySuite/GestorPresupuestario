"""
Installment / Debt service: CRUD operations, payment dates, progress calculations,
and optional automatic expense registration on installment payment.
"""
from datetime import date
from dateutil.relativedelta import relativedelta
from sqlalchemy.orm import Session, joinedload

from core.exceptions import HTTPException
from models.models import Account, CategoryTag, Installment, User
from schemas.schemas import (
    InstallmentCreate,
    InstallmentSummary,
    InstallmentUpdate,
    TransactionCreate,
)
from services import transaction_service


def _enrich_installment(inst: Installment) -> dict:
    """Enrich debt/installment ORM object with calculated fields."""
    remaining_inst = max(0, inst.total_installments - inst.paid_installments)
    paid_amt = min(inst.total_amount, inst.paid_installments * inst.installment_amount)
    remaining_amt = max(0.0, inst.total_amount - paid_amt)
    pct = (inst.paid_installments / inst.total_installments * 100.0) if inst.total_installments > 0 else 100.0

    return {
        "id": inst.id,
        "user_id": inst.user_id,
        "account_id": inst.account_id,
        "account_name": inst.account.name if inst.account else None,
        "account_color": inst.account.color if inst.account else None,
        "description": inst.description,
        "creditor": inst.creditor,
        "total_amount": inst.total_amount,
        "installment_amount": inst.installment_amount,
        "total_installments": inst.total_installments,
        "paid_installments": inst.paid_installments,
        "remaining_installments": remaining_inst,
        "paid_amount": round(paid_amt, 2),
        "remaining_amount": round(remaining_amt, 2),
        "progress_pct": round(min(100.0, pct), 1),
        "start_date": inst.start_date,
        "payment_day": inst.payment_day,
        "next_due_date": inst.next_due_date,
        "category": inst.category,
        "notes": inst.notes,
        "status": inst.status,
        "created_at": inst.created_at,
        "updated_at": inst.updated_at,
    }


def create_installment(db: Session, user: User, data: InstallmentCreate) -> dict:
    """Create a new debt / installment tracker."""
    if data.account_id:
        acc = (
            db.query(Account)
            .filter(Account.id == data.account_id, Account.user_id == user.id)
            .first()
        )
        if not acc:
            raise HTTPException(status_code=404, detail="Tarjeta no encontrada.")

    inst_amount = data.installment_amount
    if not inst_amount or inst_amount <= 0:
        inst_amount = round(data.total_amount / data.total_installments, 2)

    paid = min(data.paid_installments, data.total_installments)
    status_val = "COMPLETED" if paid >= data.total_installments else "ACTIVE"
    start_dt = data.start_date or date.today()

    next_due = data.next_due_date
    if next_due is None and data.payment_day and status_val == "ACTIVE":
        today = date.today()
        day = min(data.payment_day, 28)
        candidate = date(today.year, today.month, day)
        if candidate < today:
            candidate = candidate + relativedelta(months=1)
        next_due = candidate

    installment = Installment(
        user_id=user.id,
        account_id=data.account_id,
        description=data.description.strip(),
        creditor=(data.creditor or "").strip() or None,
        total_amount=float(data.total_amount),
        installment_amount=float(inst_amount),
        total_installments=int(data.total_installments),
        paid_installments=int(paid),
        start_date=start_dt,
        payment_day=data.payment_day,
        next_due_date=next_due,
        category=(data.category or "PERSONAL").upper(),
        notes=(data.notes or "").strip() or None,
        status=status_val,
    )
    db.add(installment)
    db.commit()
    db.refresh(installment)
    return _enrich_installment(installment)


def get_installments(db: Session, user_id: int, status_filter: str | None = None) -> list[dict]:
    query = (
        db.query(Installment)
        .options(joinedload(Installment.account))
        .filter(Installment.user_id == user_id)
    )
    if status_filter:
        query = query.filter(Installment.status == status_filter.upper())
    installments = query.order_by(
        Installment.status.asc(),
        Installment.next_due_date.asc().nullslast(),
        Installment.created_at.desc(),
    ).all()
    return [_enrich_installment(i) for i in installments]


def get_installment(db: Session, user_id: int, installment_id: int) -> dict:
    inst = (
        db.query(Installment)
        .options(joinedload(Installment.account))
        .filter(Installment.id == installment_id, Installment.user_id == user_id)
        .first()
    )
    if not inst:
        raise HTTPException(status_code=404, detail="Deuda no encontrada.")
    return _enrich_installment(inst)


def update_installment(db: Session, user_id: int, installment_id: int, data: InstallmentUpdate) -> dict:
    inst = (
        db.query(Installment)
        .filter(Installment.id == installment_id, Installment.user_id == user_id)
        .first()
    )
    if not inst:
        raise HTTPException(status_code=404, detail="Deuda no encontrada.")

    if data.account_id is not None:
        if data.account_id > 0:
            acc = db.query(Account).filter(Account.id == data.account_id, Account.user_id == user_id).first()
            if not acc:
                raise HTTPException(status_code=404, detail="Tarjeta no encontrada.")
            inst.account_id = data.account_id
        else:
            inst.account_id = None

    if data.description is not None:
        inst.description = data.description.strip()
    if data.creditor is not None:
        inst.creditor = data.creditor.strip() or None
    if data.total_amount is not None:
        inst.total_amount = float(data.total_amount)
    if data.total_installments is not None:
        inst.total_installments = int(data.total_installments)
    if data.installment_amount is not None:
        inst.installment_amount = float(data.installment_amount)
    elif data.total_amount is not None or data.total_installments is not None:
        inst.installment_amount = round(inst.total_amount / max(1, inst.total_installments), 2)

    if data.paid_installments is not None:
        inst.paid_installments = max(0, min(int(data.paid_installments), inst.total_installments))

    if data.start_date is not None:
        inst.start_date = data.start_date
    if data.payment_day is not None:
        inst.payment_day = data.payment_day if data.payment_day > 0 else None
    if data.next_due_date is not None:
        inst.next_due_date = data.next_due_date
    if data.category is not None:
        inst.category = data.category.upper()
    if data.notes is not None:
        inst.notes = data.notes.strip() or None

    if data.status is not None:
        inst.status = data.status.upper()
    else:
        inst.status = "COMPLETED" if inst.paid_installments >= inst.total_installments else "ACTIVE"

    db.commit()
    db.refresh(inst)
    return _enrich_installment(inst)


def increment_installment(
    db: Session,
    user_id: int,
    installment_id: int,
    record_expense: bool = False,
    account_id: int | None = None,
) -> dict:
    """
    Register 1 paid installment. Advances next_due_date by 1 month.
    If record_expense=True and a card/account is available, also records the classified EXPENSE.
    """
    inst = (
        db.query(Installment)
        .filter(Installment.id == installment_id, Installment.user_id == user_id)
        .first()
    )
    if not inst:
        raise HTTPException(status_code=404, detail="Deuda no encontrada.")

    if inst.paid_installments < inst.total_installments:
        inst.paid_installments += 1
        if inst.paid_installments >= inst.total_installments:
            inst.status = "COMPLETED"
            inst.next_due_date = None
        elif inst.next_due_date:
            inst.next_due_date = inst.next_due_date + relativedelta(months=1)
        db.commit()
        db.refresh(inst)

        target_acc_id = account_id or inst.account_id
        if record_expense and target_acc_id:
            user = db.query(User).filter(User.id == user_id).first()
            if user:
                debt_tag = (
                    db.query(CategoryTag)
                    .filter(CategoryTag.user_id == user_id, CategoryTag.name.ilike("%Deuda%"))
                    .first()
                )
                tx_data = TransactionCreate(
                    account_id=target_acc_id,
                    type="EXPENSE",
                    amount=inst.installment_amount,
                    description=f"Cuota {inst.paid_installments}/{inst.total_installments} - {inst.description}",
                    transaction_date=date.today(),
                    status="CLASSIFIED",
                    category=inst.category or "FIXED",
                    tag_ids=[debt_tag.id] if debt_tag else [],
                )
                transaction_service.ingest_transaction(db, user, tx_data)

    return _enrich_installment(inst)


def delete_installment(db: Session, user_id: int, installment_id: int) -> None:
    inst = (
        db.query(Installment)
        .filter(Installment.id == installment_id, Installment.user_id == user_id)
        .first()
    )
    if not inst:
        raise HTTPException(status_code=404, detail="Deuda no encontrada.")
    db.delete(inst)
    db.commit()


def get_installment_summary(db: Session, user_id: int) -> InstallmentSummary:
    items = db.query(Installment).filter(Installment.user_id == user_id).all()

    total_active_debt = 0.0
    total_paid_debt = 0.0
    monthly_commitment = 0.0
    active_count = 0
    completed_count = 0

    for item in items:
        paid_amt = min(item.total_amount, item.paid_installments * item.installment_amount)
        rem_amt = max(0.0, item.total_amount - paid_amt)
        total_paid_debt += paid_amt

        if item.status == "ACTIVE" and item.paid_installments < item.total_installments:
            total_active_debt += rem_amt
            monthly_commitment += item.installment_amount
            active_count += 1
        else:
            completed_count += 1

    return InstallmentSummary(
        total_active_debt=round(total_active_debt, 2),
        total_paid_debt=round(total_paid_debt, 2),
        monthly_commitment=round(monthly_commitment, 2),
        active_count=active_count,
        completed_count=completed_count,
    )
