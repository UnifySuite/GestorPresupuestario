"""
SQLAlchemy ORM models for Gestor Presupuestario.
"""
from datetime import date, datetime, timezone

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Table,
    UniqueConstraint,
)
from sqlalchemy.orm import relationship

from db.database import Base


def _utcnow():
    return datetime.now(timezone.utc)


def _localnow():
    return datetime.now().replace(microsecond=0)


# ---------------------------------------------------------------------------
# Association table: Transaction <-> CategoryTag (max 3 per transaction)
# ---------------------------------------------------------------------------
transaction_categories = Table(
    "transaction_categories",
    Base.metadata,
    Column("transaction_id", Integer, ForeignKey("transactions.id", ondelete="CASCADE"), primary_key=True),
    Column("category_tag_id", Integer, ForeignKey("category_tags.id", ondelete="CASCADE"), primary_key=True),
)


# ---------------------------------------------------------------------------
# User
# ---------------------------------------------------------------------------
class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    username = Column(String, nullable=False)
    hashed_password = Column(String, nullable=False)
    currency_code = Column(String(3), nullable=False, default="CLP")
    locale = Column(String(10), nullable=False, default="es-CL")
    monthly_income = Column(Float, nullable=False, default=0.0)  # Sueldo o ganancia mensual
    show_in_login = Column(Boolean, nullable=False, default=True)  # Mostrar en la lista rápida de acceso
    recovery_code_hash = Column(String, nullable=True)  # Hash bcrypt del código de recuperación local
    created_at = Column(DateTime, default=_utcnow)

    # Relationships
    accounts = relationship("Account", back_populates="user", cascade="all, delete-orphan")
    budgets = relationship("Budget", back_populates="user", cascade="all, delete-orphan")
    rules = relationship("CategorizationRule", back_populates="user", cascade="all, delete-orphan")
    email_accounts = relationship("EmailAccount", back_populates="user", cascade="all, delete-orphan")
    installments = relationship("Installment", back_populates="user", cascade="all, delete-orphan")
    category_tags = relationship("CategoryTag", back_populates="user", cascade="all, delete-orphan")
    planned_expenses = relationship("PlannedExpense", back_populates="user", cascade="all, delete-orphan")


# ---------------------------------------------------------------------------
# Account / Card (Cuenta y Tarjeta son equivalentes)
# ---------------------------------------------------------------------------
class Account(Base):
    __tablename__ = "accounts"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name = Column(String, nullable=False)
    type = Column(String, nullable=False, default="checking")  # checking|vista|rut|savings|wallet|credit|cash
    institution = Column(String, nullable=True)                # Ej: BancoEstado, MercadoPago, Coopeuch
    last4 = Column(String(4), nullable=True)                   # Últimos 4 dígitos opcionales para detección
    email_keywords = Column(String, nullable=True)             # Palabras clave separadas por coma
    initial_balance = Column(Float, nullable=False, default=0.0)  # Pie / saldo inicial
    balance_anchor_at = Column(DateTime, nullable=False, default=_localnow)  # Fecha/hora desde la cual aplica el saldo inicial
    current_balance = Column(Float, nullable=False, default=0.0)
    currency_code = Column(String(3), nullable=False, default="CLP")
    icon = Column(String, nullable=True, default="")
    color = Column(String, nullable=True, default="#6366f1")
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)

    # Relationships
    user = relationship("User", back_populates="accounts")
    transactions = relationship("Transaction", back_populates="account", cascade="all, delete-orphan")
    installments = relationship("Installment", back_populates="account")
    planned_expenses = relationship("PlannedExpense", back_populates="account")


# ---------------------------------------------------------------------------
# Category Tag (Etiquetas seleccionables: Compra, Juego, Ropa, etc.)
# ---------------------------------------------------------------------------
class CategoryTag(Base):
    __tablename__ = "category_tags"
    __table_args__ = (
        UniqueConstraint("user_id", "name", name="uq_user_category_tag_name"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(60), nullable=False)
    default_group = Column(String(20), nullable=False, default="PERSONAL")  # FIXED | PERSONAL | SAVINGS
    icon = Column(String(10), nullable=True, default="")
    color = Column(String(20), nullable=True, default="#6366f1")
    is_default = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=_utcnow)

    # Relationships
    user = relationship("User", back_populates="category_tags")
    transactions = relationship("Transaction", secondary=transaction_categories, back_populates="tags")


# ---------------------------------------------------------------------------
# Transaction (Movimientos: Ingreso, Egreso, Neutro, Transferencia interna)
# ---------------------------------------------------------------------------
class Transaction(Base):
    __tablename__ = "transactions"

    id = Column(Integer, primary_key=True, index=True)
    account_id = Column(Integer, ForeignKey("accounts.id", ondelete="CASCADE"), nullable=False)
    type = Column(String, nullable=False)            # INCOME | EXPENSE | NEUTRAL | TRANSFER
    status = Column(String, nullable=False, default="PENDING")  # PENDING | CLASSIFIED | TRANSFER
    category = Column(String, nullable=True)          # Bloque presupuesto: FIXED | PERSONAL | SAVINGS | TRANSFER | DEPOSIT | None
    amount = Column(Float, nullable=False)
    description = Column(String, nullable=False)
    raw_description = Column(String, nullable=True)
    source_email = Column(String, nullable=True)      # Correo de origen si vino por sincronización
    source_message_id = Column(String, nullable=True, index=True)  # Para evitar duplicados al re-sincronizar
    notes = Column(String, nullable=True)
    linked_transaction_id = Column(Integer, ForeignKey("transactions.id", ondelete="SET NULL"), nullable=True)
    budget_id = Column(Integer, ForeignKey("budgets.id", ondelete="SET NULL"), nullable=True)
    rule_id = Column(Integer, ForeignKey("categorization_rules.id", ondelete="SET NULL"), nullable=True)
    transaction_date = Column(Date, nullable=False, default=lambda: date.today())
    occurred_at = Column(DateTime, nullable=True, default=_localnow)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)

    # Relationships
    account = relationship("Account", back_populates="transactions")
    budget = relationship("Budget", back_populates="transactions")
    rule = relationship("CategorizationRule", back_populates="transactions")
    linked_transaction = relationship("Transaction", remote_side=[id], foreign_keys=[linked_transaction_id])
    tags = relationship("CategoryTag", secondary=transaction_categories, back_populates="transactions")


# ---------------------------------------------------------------------------
# Planned Expense (Planificación: Gasto Fijo / Gasto Personal / Ahorro)
# ---------------------------------------------------------------------------
class PlannedExpense(Base):
    __tablename__ = "planned_expenses"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    account_id = Column(Integer, ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True)
    name = Column(String(120), nullable=False)
    group = Column(String(20), nullable=False, default="FIXED")  # FIXED | PERSONAL | SAVINGS
    estimated_amount = Column(Float, nullable=False, default=0.0)
    due_day = Column(Integer, nullable=True)       # Día del mes (1-31), opcional
    due_date = Column(Date, nullable=True)         # Fecha específica opcional
    last_paid_month = Column(String(7), nullable=True)  # "YYYY-MM" para marcar pagado en el mes actual
    is_active = Column(Boolean, nullable=False, default=True)
    notes = Column(String(300), nullable=True)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)

    # Relationships
    user = relationship("User", back_populates="planned_expenses")
    account = relationship("Account", back_populates="planned_expenses")


# ---------------------------------------------------------------------------
# Budget (Límites mensuales opcionales por bloque)
# ---------------------------------------------------------------------------
class Budget(Base):
    __tablename__ = "budgets"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    category = Column(String, nullable=False)  # FIXED | PERSONAL | SAVINGS
    monthly_limit = Column(Float, nullable=False, default=0.0)
    annual_limit = Column(Float, nullable=True)
    year = Column(Integer, nullable=False)
    month = Column(Integer, nullable=False)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)

    # Relationships
    user = relationship("User", back_populates="budgets")
    transactions = relationship("Transaction", back_populates="budget")


# ---------------------------------------------------------------------------
# Categorization Rule (Reglas automáticas opcionales)
# ---------------------------------------------------------------------------
class CategorizationRule(Base):
    __tablename__ = "categorization_rules"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    keyword = Column(String, nullable=False)
    category = Column(String, nullable=False)  # FIXED | PERSONAL | SAVINGS
    is_active = Column(Boolean, nullable=False, default=True)
    priority = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=_utcnow)

    # Relationships
    user = relationship("User", back_populates="rules")
    transactions = relationship("Transaction", back_populates="rule")


# ---------------------------------------------------------------------------
# Email Account (Múltiples correos IMAP por usuario, máx. 10)
# ---------------------------------------------------------------------------
class EmailAccount(Base):
    __tablename__ = "email_accounts"
    __table_args__ = (
        UniqueConstraint("user_id", "email_address", name="uq_user_email_account"),
    )

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    label = Column(String(80), nullable=False, default="Correo Principal")
    email_address = Column(String(160), nullable=False)
    imap_server = Column(String(120), nullable=False, default="imap.gmail.com")
    imap_port = Column(Integer, nullable=False, default=993)
    encrypted_password = Column(String, nullable=False)
    last_sync_at = Column(DateTime, nullable=True)
    is_active = Column(Boolean, nullable=False, default=True)
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)

    # Relationships
    user = relationship("User", back_populates="email_accounts")


# ---------------------------------------------------------------------------
# Installment / Debt (Seguimiento de deudas y compras en cuotas)
# ---------------------------------------------------------------------------
class Installment(Base):
    __tablename__ = "installments"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    account_id = Column(Integer, ForeignKey("accounts.id", ondelete="SET NULL"), nullable=True)
    description = Column(String, nullable=False)
    creditor = Column(String(120), nullable=True)                  # Banco, tienda o persona
    total_amount = Column(Float, nullable=False)                   # Costo total de la deuda
    installment_amount = Column(Float, nullable=False)             # Valor de cada cuota
    total_installments = Column(Integer, nullable=False)           # Cantidad total de cuotas
    paid_installments = Column(Integer, nullable=False, default=0) # Cuotas pagadas
    start_date = Column(Date, nullable=False, default=lambda: date.today())
    payment_day = Column(Integer, nullable=True)                   # Día de pago mensual (1-31)
    next_due_date = Column(Date, nullable=True)                    # Próxima fecha de pago
    category = Column(String, nullable=False, default="PERSONAL")  # FIXED | PERSONAL | SAVINGS
    notes = Column(String(300), nullable=True)
    status = Column(String, nullable=False, default="ACTIVE")      # ACTIVE | COMPLETED
    created_at = Column(DateTime, default=_utcnow)
    updated_at = Column(DateTime, default=_utcnow, onupdate=_utcnow)

    # Relationships
    user = relationship("User", back_populates="installments")
    account = relationship("Account", back_populates="installments")
