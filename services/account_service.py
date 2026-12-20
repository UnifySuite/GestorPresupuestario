"""
Account / Card service: CRUD operations and balance recalculation respecting
each card's `balance_anchor_at` cutoff (Propuesta A: movements prior to the anchor
remain in history & analytics without modifying the current card balance).
"""
from datetime import datetime

from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from core.exceptions import HTTPException, status
from models.models import Account, Transaction, User
from schemas.schemas import AccountCreate, AccountUpdate

ACCOUNT_TYPE_LABELS: dict[str, str] = {
    "checking": "Cuenta Corriente",
    "vista": "Cuenta Vista",
    "rut": "Cuenta RUT",
    "savings": "Cuenta de Ahorro",
    "wallet": "Billetera Digital",
    "credit": "Tarjeta de Crédito",
    "cash": "Efectivo",
}

KNOWN_INSTITUTIONS: list[str] = [
    "",
    "BancoEstado",
    "Banco de Chile",
    "MercadoPago",
    "Coopeuch",
    "Santander",
    "BCI / MACH",
    "Falabella / CMR",
    "Scotiabank",
    "Itaú",
    "Tenpo",
    "Banco BICE",
    "Consorcio",
    "Banco Ripley",
    "Lider BCI",
    "Otro",
]


def get_account_type_label(acc_type: str) -> str:
    return ACCOUNT_TYPE_LABELS.get(acc_type, acc_type.capitalize())


def _normalize_local_dt(dt: datetime | None) -> datetime:
    if dt is None:
        return datetime.now().replace(microsecond=0)
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    return dt.replace(microsecond=0)


def affects_account_balance(tx: Transaction, account: Account | None = None) -> bool:
    """
    Return True if the movement occurred on or after the card's `balance_anchor_at`,
    meaning it affects the card's current balance. Return False if it is historical-only.
    """
    acc = account or getattr(tx, "account", None)
    if not acc or not acc.balance_anchor_at:
        return True
    if tx.occurred_at is not None:
        return tx.occurred_at >= acc.balance_anchor_at
    if tx.transaction_date is not None:
        return tx.transaction_date >= acc.balance_anchor_at.date()
    return True


def recalculate_balance(db: Session, account_id: int) -> float:
    """
    Recalculate the current_balance for a card/account based ONLY on movements
    occurring on or after `account.balance_anchor_at`.
    - Movements before `balance_anchor_at` stay in Histórico & Dashboard analytics
      without altering the card's current balance.
    - INCOME: adds to card balance.
    - EXPENSE: subtracts from card balance (includes external transfers).
    - TRANSFER (linked internal transfer): + on destination, - on source.
    - NEUTRAL: 0 impact.
    """
    account = db.query(Account).filter(Account.id == account_id).first()
    if not account:
        return 0.0

    anchor = account.balance_anchor_at
    anchor_filters = []
    if anchor is not None:
        anchor_filters.append(
            or_(
                and_(Transaction.occurred_at.isnot(None), Transaction.occurred_at >= anchor),
                and_(Transaction.occurred_at.is_(None), Transaction.transaction_date >= anchor.date()),
            )
        )

    incomes = (
        db.query(func.coalesce(func.sum(Transaction.amount), 0.0))
        .filter(
            Transaction.account_id == account_id,
            Transaction.type == "INCOME",
            *anchor_filters,
        )
        .scalar()
    )

    expenses = (
        db.query(func.coalesce(func.sum(Transaction.amount), 0.0))
        .filter(
            Transaction.account_id == account_id,
            Transaction.type == "EXPENSE",
            *anchor_filters,
        )
        .scalar()
    )

    linked_transfers = (
        db.query(func.coalesce(func.sum(Transaction.amount), 0.0))
        .filter(
            Transaction.account_id == account_id,
            Transaction.type == "TRANSFER",
            Transaction.linked_transaction_id.isnot(None),
            *anchor_filters,
        )
        .scalar()
    )

    standalone_transfer_outflows = (
        db.query(func.coalesce(func.sum(Transaction.amount), 0.0))
        .filter(
            Transaction.account_id == account_id,
            Transaction.type == "TRANSFER",
            Transaction.linked_transaction_id.is_(None),
            *anchor_filters,
        )
        .scalar()
    )

    new_balance = (
        float(account.initial_balance or 0.0)
        + float(incomes or 0.0)
        - float(expenses or 0.0)
        + float(linked_transfers or 0.0)
        - float(standalone_transfer_outflows or 0.0)
    )

    account.current_balance = round(new_balance, 2)
    db.commit()
    return account.current_balance


def create_account(db: Session, user: User, data: AccountCreate) -> Account:
    """Create a new card/account with its initial balance and validity timestamp."""
    clean_last4 = (data.last4 or "").strip()
    if clean_last4:
        clean_last4 = "".join(ch for ch in clean_last4 if ch.isdigit())[-4:] or None

    anchor_at = _normalize_local_dt(data.balance_anchor_at)

    account = Account(
        user_id=user.id,
        name=data.name.strip(),
        type=data.type,
        institution=(data.institution or "").strip() or None,
        last4=clean_last4,
        email_keywords=(data.email_keywords or "").strip() or None,
        initial_balance=float(data.initial_balance or 0.0),
        balance_anchor_at=anchor_at,
        current_balance=float(data.initial_balance or 0.0),
        currency_code=data.currency_code or user.currency_code,
        icon=data.icon or "",
        color=data.color or "#6366f1",
    )
    db.add(account)
    db.commit()
    db.refresh(account)
    return account


def get_accounts(db: Session, user_id: int) -> list[Account]:
    """Get all cards/accounts for a user."""
    return (
        db.query(Account)
        .filter(Account.user_id == user_id)
        .order_by(Account.created_at.asc())
        .all()
    )


def get_account(db: Session, user_id: int, account_id: int) -> Account:
    """Get a specific card/account by ID, scoped to user."""
    account = (
        db.query(Account)
        .filter(Account.id == account_id, Account.user_id == user_id)
        .first()
    )
    if not account:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tarjeta o cuenta no encontrada.",
        )
    return account


def update_account(db: Session, user_id: int, account_id: int, data: AccountUpdate) -> Account:
    """Update an existing card/account and recalculate balance if pie inicial or anchor changed."""
    account = get_account(db, user_id, account_id)
    needs_recalc = False

    if data.name is not None:
        account.name = data.name.strip()
    if data.type is not None:
        account.type = data.type
    if data.institution is not None:
        account.institution = data.institution.strip() or None
    if data.last4 is not None:
        clean_last4 = "".join(ch for ch in data.last4 if ch.isdigit())[-4:]
        account.last4 = clean_last4 or None
    if data.email_keywords is not None:
        account.email_keywords = data.email_keywords.strip() or None
    if data.icon is not None:
        account.icon = data.icon
    if data.color is not None:
        account.color = data.color
    if data.initial_balance is not None:
        account.initial_balance = float(data.initial_balance)
        needs_recalc = True
    if data.balance_anchor_at is not None:
        account.balance_anchor_at = _normalize_local_dt(data.balance_anchor_at)
        needs_recalc = True

    db.commit()
    db.refresh(account)

    if needs_recalc:
        recalculate_balance(db, account_id)
        db.refresh(account)

    return account


def delete_account(db: Session, user_id: int, account_id: int) -> None:
    """Delete a card/account and all its movements."""
    account = get_account(db, user_id, account_id)
    db.delete(account)
    db.commit()
