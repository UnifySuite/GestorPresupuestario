"""
Transaction service: ingest, classify (Ingreso / Egreso / Neutro / Transferencia interna),
tag management (max 3 tags), edit, delete, transfer, and history queries.
"""
from datetime import date, datetime
from sqlalchemy import or_
from sqlalchemy.orm import Session, joinedload

from core.config import settings
from core.exceptions import HTTPException, status
from models.models import Account, Budget, CategorizationRule, CategoryTag, Transaction, User
from schemas.schemas import (
    TransactionClassify,
    TransactionCreate,
    TransactionUpdate,
    TransferCreate,
)
from services.account_service import recalculate_balance

TX_TYPE_LABELS: dict[str, str] = {
    "INCOME": "Ingreso",
    "EXPENSE": "Egreso",
    "NEUTRAL": "Neutro",
    "TRANSFER": "Entre mis tarjetas",
}


def get_tx_type_label(tx_type: str) -> str:
    return TX_TYPE_LABELS.get(tx_type, tx_type)


def _resolve_tags(db: Session, user_id: int, tag_ids: list[int]) -> list[CategoryTag]:
    """Validate and return up to MAX_CATEGORIES_PER_TRANSACTION tags owned by user."""
    if not tag_ids:
        return []
    unique_ids = list(dict.fromkeys(int(t) for t in tag_ids if t is not None))
    if len(unique_ids) > settings.MAX_CATEGORIES_PER_TRANSACTION:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Solo puedes asignar máximo {settings.MAX_CATEGORIES_PER_TRANSACTION} categorías por movimiento.",
        )
    tags = (
        db.query(CategoryTag)
        .filter(CategoryTag.user_id == user_id, CategoryTag.id.in_(unique_ids))
        .all()
    )
    tag_map = {t.id: t for t in tags}
    return [tag_map[tid] for tid in unique_ids if tid in tag_map]


def _try_auto_classify(db: Session, user_id: int, description: str) -> tuple[str | None, int | None]:
    """Match description against user's active categorization rules."""
    rules = (
        db.query(CategorizationRule)
        .filter(
            CategorizationRule.user_id == user_id,
            CategorizationRule.is_active == True,
        )
        .order_by(CategorizationRule.priority.desc())
        .all()
    )
    desc_lower = description.lower()
    for rule in rules:
        if rule.keyword.lower() in desc_lower:
            return rule.category, rule.id
    return None, None


def _find_budget(db: Session, user_id: int, category: str, tx_date: date) -> int | None:
    """Find the matching budget row for a group and month."""
    budget = (
        db.query(Budget)
        .filter(
            Budget.user_id == user_id,
            Budget.category == category,
            Budget.year == tx_date.year,
            Budget.month == tx_date.month,
        )
        .first()
    )
    return budget.id if budget else None


def _resolve_occurred_at(tx_date: date, explicit_dt: datetime | None = None) -> datetime:
    """Compute a clean local naive timestamp for balance-anchor comparison."""
    if explicit_dt is not None:
        dt = explicit_dt.astimezone().replace(tzinfo=None) if explicit_dt.tzinfo is not None else explicit_dt
        return dt.replace(microsecond=0)
    if tx_date == date.today():
        return datetime.now().replace(microsecond=0)
    return datetime(tx_date.year, tx_date.month, tx_date.day, 12, 0, 0)


def ingest_transaction(
    db: Session,
    user: User,
    data: TransactionCreate,
    force_pending: bool = False,
) -> Transaction:
    """
    Create a transaction.
    - When `force_pending=True` (e.g., from email sync), keeps status='PENDING' so the user
      classifies it in Movimientos Actuales.
    - When `data.status` is explicitly passed (e.g., manual creation with chosen tags/group),
      respects it.
    """
    account = (
        db.query(Account)
        .filter(Account.id == data.account_id, Account.user_id == user.id)
        .first()
    )
    if not account:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tarjeta o cuenta no encontrada.")

    tx_date = data.transaction_date or date.today()
    occurred_at = _resolve_occurred_at(tx_date, data.occurred_at)
    tx_type = (data.type or "EXPENSE").upper()
    tags = _resolve_tags(db, user.id, data.tag_ids)

    category = data.category
    rule_id = None

    if force_pending:
        tx_status = "PENDING"
        # Suggest a group if rule matches, but stay PENDING for user review
        if tx_type == "EXPENSE" and not category:
            category, rule_id = _try_auto_classify(db, user.id, data.description)
    elif data.status:
        tx_status = data.status.upper()
        if tx_type == "EXPENSE" and not category and tags:
            category = tags[0].default_group
    else:
        tx_status = "PENDING"
        if tx_type == "EXPENSE":
            if category:
                tx_status = "CLASSIFIED"
            elif tags:
                category = tags[0].default_group
                tx_status = "CLASSIFIED"
            else:
                category, rule_id = _try_auto_classify(db, user.id, data.description)
                if category:
                    tx_status = "CLASSIFIED"
        elif tx_type in ("INCOME", "NEUTRAL"):
            tx_status = "CLASSIFIED"

    budget_id = None
    if category and tx_type == "EXPENSE":
        budget_id = _find_budget(db, user.id, category, tx_date)

    tx = Transaction(
        account_id=data.account_id,
        type=tx_type,
        status=tx_status,
        category=category,
        amount=abs(float(data.amount)),
        description=data.description.strip(),
        raw_description=(data.raw_description or data.description).strip(),
        source_email=data.source_email,
        source_message_id=data.source_message_id,
        notes=(data.notes or "").strip() or None,
        rule_id=rule_id,
        budget_id=budget_id,
        transaction_date=tx_date,
        occurred_at=occurred_at,
    )
    tx.tags = tags
    db.add(tx)
    db.commit()
    db.refresh(tx)

    recalculate_balance(db, data.account_id)
    return tx


def classify_transaction(
    db: Session,
    user: User,
    transaction_id: int,
    data: TransactionClassify,
) -> Transaction:
    """
    Classify a movement from Movimientos Actuales:
    - INCOME: marks as ingreso (+balance, counts in income)
    - EXPENSE: marks as egreso (-balance, counts in expense + budget group)
    - NEUTRAL: marks as neutro (0 balance & 0 analytics impact)
    - TRANSFER: converts into a paired internal transfer between two of the user's cards
      (reduces source card balance, increases destination card balance, 0 income/expense impact).
    """
    tx = (
        db.query(Transaction)
        .join(Account)
        .filter(Transaction.id == transaction_id, Account.user_id == user.id)
        .first()
    )
    if not tx:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Movimiento no encontrado.")

    affected_accounts: set[int] = {tx.account_id}
    tags = _resolve_tags(db, user.id, data.tag_ids)

    # Optional card reassignment
    if data.account_id and data.account_id != tx.account_id:
        new_acc = (
            db.query(Account)
            .filter(Account.id == data.account_id, Account.user_id == user.id)
            .first()
        )
        if not new_acc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tarjeta no encontrada.")
        tx.account_id = new_acc.id
        affected_accounts.add(new_acc.id)

    if data.description and data.description.strip():
        tx.description = data.description.strip()

    chosen_type = data.tx_type.upper()
    tx.tags = tags

    if chosen_type == "TRANSFER":
        if not data.target_account_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Selecciona la otra tarjeta para completar la transferencia interna.",
            )
        if data.target_account_id == tx.account_id:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="La tarjeta de origen y destino deben ser distintas.",
            )
        other_acc = (
            db.query(Account)
            .filter(Account.id == data.target_account_id, Account.user_id == user.id)
            .first()
        )
        if not other_acc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tarjeta destino no encontrada.")

        base_amount = abs(float(tx.amount))
        cur_acc = db.query(Account).filter(Account.id == tx.account_id).first()

        # Clean up previous linked counterpart if any
        if tx.linked_transaction_id:
            old_linked = db.query(Transaction).filter(Transaction.id == tx.linked_transaction_id).first()
            if old_linked:
                affected_accounts.add(old_linked.account_id)
                old_linked.linked_transaction_id = None
                db.delete(old_linked)
                db.flush()

        direction = (data.transfer_direction or "OUT").upper()
        base_desc = tx.raw_description or tx.description

        tx.type = "TRANSFER"
        tx.status = "TRANSFER"
        tx.category = "TRANSFER"
        tx.budget_id = None

        if direction == "IN":
            # Current card received money from other_acc
            tx.amount = base_amount
            tx.description = f"{base_desc} ← {other_acc.name}"
            counter_amount = -base_amount
            counter_desc = f"{base_desc} → {cur_acc.name}"
        else:
            # Current card sent money to other_acc
            tx.amount = -base_amount
            tx.description = f"{base_desc} → {other_acc.name}"
            counter_amount = base_amount
            counter_desc = f"{base_desc} ← {cur_acc.name}"

        counterpart = Transaction(
            account_id=other_acc.id,
            type="TRANSFER",
            status="TRANSFER",
            category="TRANSFER",
            amount=counter_amount,
            description=counter_desc,
            raw_description=base_desc,
            source_email=tx.source_email,
            linked_transaction_id=tx.id,
            transaction_date=tx.transaction_date,
            occurred_at=tx.occurred_at,
        )
        counterpart.tags = list(tags)
        db.add(counterpart)
        db.flush()
        tx.linked_transaction_id = counterpart.id
        affected_accounts.add(other_acc.id)

    elif chosen_type == "EXPENSE":
        tx.type = "EXPENSE"
        tx.status = "CLASSIFIED"
        tx.amount = abs(float(tx.amount))
        group = (data.budget_group or "").upper()
        if group not in ("FIXED", "PERSONAL", "SAVINGS"):
            group = tags[0].default_group if tags else "PERSONAL"
        tx.category = group
        tx.budget_id = _find_budget(db, user.id, group, tx.transaction_date)

    elif chosen_type == "INCOME":
        tx.type = "INCOME"
        tx.status = "CLASSIFIED"
        tx.amount = abs(float(tx.amount))
        tx.category = None
        tx.budget_id = None

    else:  # NEUTRAL
        tx.type = "NEUTRAL"
        tx.status = "CLASSIFIED"
        tx.amount = abs(float(tx.amount))
        tx.category = "NEUTRAL"
        tx.budget_id = None

    db.commit()
    db.refresh(tx)

    for acc_id in affected_accounts:
        recalculate_balance(db, acc_id)

    return tx


def update_transaction(
    db: Session,
    user: User,
    transaction_id: int,
    data: TransactionUpdate,
) -> Transaction:
    """Update an existing movement (description, amount, card, type, tags, group, date)."""
    tx = (
        db.query(Transaction)
        .join(Account)
        .filter(Transaction.id == transaction_id, Account.user_id == user.id)
        .first()
    )
    if not tx:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Movimiento no encontrado.")

    affected_accounts: set[int] = {tx.account_id}

    if data.account_id is not None and data.account_id != tx.account_id:
        new_acc = (
            db.query(Account)
            .filter(Account.id == data.account_id, Account.user_id == user.id)
            .first()
        )
        if not new_acc:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tarjeta no encontrada.")
        tx.account_id = new_acc.id
        affected_accounts.add(new_acc.id)

    if data.description is not None and data.description.strip():
        tx.description = data.description.strip()
    if data.occurred_at is not None:
        tx.occurred_at = _resolve_occurred_at(tx.transaction_date, data.occurred_at)
    if data.transaction_date is not None:
        if data.transaction_date != tx.transaction_date and data.occurred_at is None:
            tx.occurred_at = _resolve_occurred_at(data.transaction_date)
        tx.transaction_date = data.transaction_date
    if data.notes is not None:
        tx.notes = data.notes.strip() or None

    if data.tag_ids is not None:
        tx.tags = _resolve_tags(db, user.id, data.tag_ids)

    if data.type is not None and tx.type != "TRANSFER":
        tx.type = data.type.upper()

    if data.amount is not None:
        val = abs(float(data.amount))
        if tx.type == "TRANSFER":
            sign = -1.0 if tx.amount < 0 else 1.0
            tx.amount = sign * val
            if tx.linked_transaction_id:
                linked = db.query(Transaction).filter(Transaction.id == tx.linked_transaction_id).first()
                if linked:
                    linked.amount = -sign * val
                    affected_accounts.add(linked.account_id)
        else:
            tx.amount = val

    if tx.type == "EXPENSE":
        if data.category is not None:
            group = data.category.upper()
            tx.category = group if group in ("FIXED", "PERSONAL", "SAVINGS") else "PERSONAL"
        elif not tx.category and tx.tags:
            tx.category = tx.tags[0].default_group
        if tx.category:
            tx.budget_id = _find_budget(db, user.id, tx.category, tx.transaction_date)
    elif tx.type == "INCOME":
        tx.category = None
        tx.budget_id = None
    elif tx.type == "NEUTRAL":
        tx.category = "NEUTRAL"
        tx.budget_id = None

    db.commit()
    db.refresh(tx)

    for acc_id in affected_accounts:
        recalculate_balance(db, acc_id)

    return tx


def delete_transaction(db: Session, user: User, transaction_id: int) -> None:
    """Delete a transaction (and its linked counterpart if it is an internal transfer)."""
    tx = (
        db.query(Transaction)
        .join(Account)
        .filter(Transaction.id == transaction_id, Account.user_id == user.id)
        .first()
    )
    if not tx:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Movimiento no encontrado.")

    affected_accounts: set[int] = {tx.account_id}
    if tx.linked_transaction_id:
        linked = db.query(Transaction).filter(Transaction.id == tx.linked_transaction_id).first()
        if linked:
            affected_accounts.add(linked.account_id)
            linked.linked_transaction_id = None
            tx.linked_transaction_id = None
            db.flush()
            db.delete(linked)

    db.delete(tx)
    db.commit()

    for acc_id in affected_accounts:
        recalculate_balance(db, acc_id)


def create_transfer(db: Session, user: User, data: TransferCreate) -> tuple[Transaction, Transaction]:
    """
    Create an internal transfer between two of the user's cards/accounts.
    Source card gets -amount (egreso for that card), destination gets +amount (ingreso for that card).
    Analytics impact = $0 income and $0 expense.
    """
    from_account = (
        db.query(Account)
        .filter(Account.id == data.from_account_id, Account.user_id == user.id)
        .first()
    )
    to_account = (
        db.query(Account)
        .filter(Account.id == data.to_account_id, Account.user_id == user.id)
        .first()
    )
    if not from_account or not to_account:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tarjeta o cuenta no encontrada.")

    if from_account.id == to_account.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No puedes transferir a la misma tarjeta.",
        )

    tx_date = data.transaction_date or date.today()
    occurred_at = _resolve_occurred_at(tx_date, data.occurred_at)
    base_desc = (data.description or "Transferencia entre mis tarjetas").strip()
    tags = _resolve_tags(db, user.id, data.tag_ids)

    # Auto-attach "Transferencia" tag if user didn't pick one
    if not tags:
        default_tf_tag = (
            db.query(CategoryTag)
            .filter(CategoryTag.user_id == user.id, CategoryTag.name.ilike("Transferencia"))
            .first()
        )
        if default_tf_tag:
            tags = [default_tf_tag]

    tx_out = Transaction(
        account_id=from_account.id,
        type="TRANSFER",
        status="TRANSFER",
        category="TRANSFER",
        amount=-abs(float(data.amount)),
        description=f"{base_desc} → {to_account.name}",
        raw_description=base_desc,
        transaction_date=tx_date,
        occurred_at=occurred_at,
    )
    tx_out.tags = list(tags)
    db.add(tx_out)
    db.flush()

    tx_in = Transaction(
        account_id=to_account.id,
        type="TRANSFER",
        status="TRANSFER",
        category="TRANSFER",
        amount=abs(float(data.amount)),
        description=f"{base_desc} ← {from_account.name}",
        raw_description=base_desc,
        linked_transaction_id=tx_out.id,
        transaction_date=tx_date,
        occurred_at=occurred_at,
    )
    tx_in.tags = list(tags)
    db.add(tx_in)
    db.flush()

    tx_out.linked_transaction_id = tx_in.id

    db.commit()
    db.refresh(tx_out)
    db.refresh(tx_in)

    recalculate_balance(db, from_account.id)
    recalculate_balance(db, to_account.id)

    return tx_out, tx_in


def reassign_transaction_account(db: Session, user: User, transaction_id: int, new_account_id: int) -> Transaction:
    """Reassign a transaction to another card and recalculate both balances."""
    return update_transaction(db, user, transaction_id, TransactionUpdate(account_id=new_account_id))


def get_transactions(
    db: Session,
    user_id: int,
    status_filter: str | None = None,
    exclude_pending: bool = False,
    category_filter: str | None = None,
    type_filter: str | None = None,
    account_id: int | None = None,
    tag_id: int | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    search: str | None = None,
    limit: int = 500,
    offset: int = 0,
) -> list[Transaction]:
    """Query transactions with flexible filters and eager-loaded account & tags."""
    query = (
        db.query(Transaction)
        .options(joinedload(Transaction.account), joinedload(Transaction.tags))
        .join(Account)
        .filter(Account.user_id == user_id)
    )
    if status_filter:
        query = query.filter(Transaction.status == status_filter)
    if exclude_pending:
        query = query.filter(Transaction.status != "PENDING")
    if category_filter:
        query = query.filter(Transaction.category == category_filter)
    if type_filter:
        query = query.filter(Transaction.type == type_filter)
    if account_id:
        query = query.filter(Transaction.account_id == account_id)
    if tag_id:
        query = query.filter(Transaction.tags.any(CategoryTag.id == tag_id))
    if date_from:
        query = query.filter(Transaction.transaction_date >= date_from)
    if date_to:
        query = query.filter(Transaction.transaction_date <= date_to)
    if search and search.strip():
        like_term = f"%{search.strip()}%"
        query = query.filter(
            or_(
                Transaction.description.ilike(like_term),
                Transaction.raw_description.ilike(like_term),
                Transaction.notes.ilike(like_term),
                Transaction.source_email.ilike(like_term),
            )
        )

    return (
        query
        .order_by(Transaction.transaction_date.desc(), Transaction.created_at.desc())
        .offset(offset)
        .limit(limit)
        .all()
    )


def get_pending_transactions(db: Session, user_id: int) -> list[Transaction]:
    """Get all movements waiting to be classified."""
    return get_transactions(db, user_id, status_filter="PENDING", limit=500)


def get_transaction_count(db: Session, user_id: int, status_filter: str | None = None) -> int:
    """Count transactions, optionally filtered by status."""
    query = (
        db.query(Transaction)
        .join(Account)
        .filter(Account.user_id == user_id)
    )
    if status_filter:
        query = query.filter(Transaction.status == status_filter)
    return query.count()
