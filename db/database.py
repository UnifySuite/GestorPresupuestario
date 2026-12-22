"""
SQLAlchemy database engine, session factory, declarative base, and lightweight SQLite migrations.
"""
from datetime import datetime, timezone

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from core.config import settings

# Ensure the data directory exists for SQLite
settings.DATA_DIR.mkdir(parents=True, exist_ok=True)

engine = create_engine(
    settings.DATABASE_URL,
    connect_args={"check_same_thread": False},  # SQLite-specific
    echo=False,
)


@event.listens_for(engine, "connect")
def _set_sqlite_pragma(dbapi_connection, _connection_record):
    cursor = dbapi_connection.cursor()
    cursor.execute("PRAGMA foreign_keys=ON")
    cursor.close()


SessionLocal = sessionmaker(autocommit=False, autoflush=False, expire_on_commit=False, bind=engine)


class Base(DeclarativeBase):
    """Declarative base for all ORM models."""
    pass


def get_db():
    """Yield a database session."""
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _utc_str_to_local_str(raw: str | None) -> str:
    """Convert an existing SQLite UTC timestamp string into local naive ISO string."""
    if raw:
        try:
            dt = datetime.fromisoformat(str(raw).strip())
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            local_dt = dt.astimezone().replace(tzinfo=None, microsecond=0)
            return local_dt.strftime("%Y-%m-%d %H:%M:%S")
        except Exception:
            pass
    return datetime.now().replace(microsecond=0).strftime("%Y-%m-%d %H:%M:%S")


def run_migrations() -> None:
    """Apply idempotent SQLite schema upgrades without losing user data."""
    migrated = False
    with engine.begin() as conn:
        # 1. accounts.balance_anchor_at
        acc_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(accounts)")).fetchall()}
        if acc_cols and "balance_anchor_at" not in acc_cols:
            conn.execute(text("ALTER TABLE accounts ADD COLUMN balance_anchor_at DATETIME"))
            rows = conn.execute(text("SELECT id, created_at FROM accounts")).fetchall()
            for acc_id, created_at in rows:
                anchor_str = _utc_str_to_local_str(created_at)
                conn.execute(
                    text("UPDATE accounts SET balance_anchor_at = :anchor WHERE id = :id"),
                    {"anchor": anchor_str, "id": acc_id},
                )
            migrated = True

        # 2. transactions.occurred_at
        tx_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(transactions)")).fetchall()}
        if tx_cols and "occurred_at" not in tx_cols:
            conn.execute(text("ALTER TABLE transactions ADD COLUMN occurred_at DATETIME"))
            conn.execute(
                text(
                    "UPDATE transactions "
                    "SET occurred_at = transaction_date || ' 00:00:00' "
                    "WHERE occurred_at IS NULL AND transaction_date IS NOT NULL"
                )
            )
            migrated = True

        # 3. users.show_in_login and users.recovery_code_hash
        user_cols = {row[1] for row in conn.execute(text("PRAGMA table_info(users)")).fetchall()}
        if user_cols and "show_in_login" not in user_cols:
            conn.execute(text("ALTER TABLE users ADD COLUMN show_in_login BOOLEAN NOT NULL DEFAULT 1"))
        if user_cols and "recovery_code_hash" not in user_cols:
            conn.execute(text("ALTER TABLE users ADD COLUMN recovery_code_hash VARCHAR"))

    if migrated:
        # Recalculate balances under the new balance_anchor_at rule
        from services.account_service import recalculate_balance

        db = SessionLocal()
        try:
            acc_ids = [r[0] for r in db.execute(text("SELECT id FROM accounts")).fetchall()]
            for aid in acc_ids:
                recalculate_balance(db, aid)
        finally:
            db.close()


def create_tables():
    """Create all tables defined by ORM models and run incremental migrations."""
    Base.metadata.create_all(bind=engine)
    run_migrations()
