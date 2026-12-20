"""
Pydantic schemas for validation across services and UI.
"""
from datetime import date, datetime
from pydantic import BaseModel, Field


# ═══════════════════════════════════════════════════════════════════════════
# Auth & User
# ═══════════════════════════════════════════════════════════════════════════
class UserRegister(BaseModel):
    email: str = Field(..., min_length=5)
    username: str = Field(..., min_length=2, max_length=50)
    password: str = Field(..., min_length=4)
    currency_code: str = Field(default="CLP", max_length=3)
    locale: str = Field(default="es-CL", max_length=10)
    monthly_income: float = Field(default=0.0, ge=0)


class UserLogin(BaseModel):
    email: str
    password: str


class UserRead(BaseModel):
    id: int
    email: str
    username: str
    currency_code: str
    locale: str
    monthly_income: float = 0.0
    created_at: datetime

    class Config:
        from_attributes = True


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserRead


# ═══════════════════════════════════════════════════════════════════════════
# Account / Card (Tarjeta / Cuenta)
# ═══════════════════════════════════════════════════════════════════════════
class AccountCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    type: str = Field(default="checking")  # checking|vista|rut|savings|wallet|credit|cash
    institution: str | None = None
    last4: str | None = Field(default=None, max_length=4)
    email_keywords: str | None = None
    initial_balance: float = Field(default=0.0)
    balance_anchor_at: datetime | None = None
    currency_code: str | None = None
    icon: str = Field(default="")
    color: str = Field(default="#6366f1")


class AccountUpdate(BaseModel):
    name: str | None = None
    type: str | None = None
    institution: str | None = None
    last4: str | None = None
    email_keywords: str | None = None
    initial_balance: float | None = None
    balance_anchor_at: datetime | None = None
    icon: str | None = None
    color: str | None = None


class AccountRead(BaseModel):
    id: int
    user_id: int
    name: str
    type: str
    institution: str | None = None
    last4: str | None = None
    email_keywords: str | None = None
    initial_balance: float
    balance_anchor_at: datetime | None = None
    current_balance: float
    currency_code: str
    icon: str | None
    color: str | None
    created_at: datetime
    updated_at: datetime | None

    class Config:
        from_attributes = True


# ═══════════════════════════════════════════════════════════════════════════
# Category Tag (Etiquetas, máx 3 por movimiento)
# ═══════════════════════════════════════════════════════════════════════════
class CategoryTagCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=60)
    default_group: str = Field(default="PERSONAL")  # FIXED | PERSONAL | SAVINGS
    icon: str = Field(default="")
    color: str = Field(default="#6366f1")


class CategoryTagRead(BaseModel):
    id: int
    user_id: int
    name: str
    default_group: str
    icon: str | None
    color: str | None
    is_default: bool

    class Config:
        from_attributes = True


# ═══════════════════════════════════════════════════════════════════════════
# Transaction (Movimientos)
# ═══════════════════════════════════════════════════════════════════════════
class TransactionCreate(BaseModel):
    account_id: int
    type: str = Field(default="EXPENSE")  # INCOME | EXPENSE | NEUTRAL
    amount: float = Field(..., gt=0)
    description: str = Field(..., min_length=1)
    transaction_date: date | None = None
    occurred_at: datetime | None = None
    status: str | None = None             # Optional override: PENDING | CLASSIFIED
    category: str | None = None           # FIXED | PERSONAL | SAVINGS | DEPOSIT | None
    tag_ids: list[int] = Field(default_factory=list)
    notes: str | None = None
    source_email: str | None = None
    source_message_id: str | None = None
    raw_description: str | None = None


class TransactionClassify(BaseModel):
    tx_type: str                          # INCOME | EXPENSE | NEUTRAL | TRANSFER
    budget_group: str | None = None       # FIXED | PERSONAL | SAVINGS | None
    tag_ids: list[int] = Field(default_factory=list)  # max 3
    account_id: int | None = None         # Optional card correction
    target_account_id: int | None = None  # Required when converting to internal TRANSFER
    transfer_direction: str = Field(default="OUT")  # OUT (account->target) | IN (target->account)
    description: str | None = None


class TransactionUpdate(BaseModel):
    account_id: int | None = None
    type: str | None = None
    amount: float | None = Field(default=None, gt=0)
    description: str | None = None
    category: str | None = None
    tag_ids: list[int] | None = None
    transaction_date: date | None = None
    occurred_at: datetime | None = None
    notes: str | None = None


class TransferCreate(BaseModel):
    from_account_id: int
    to_account_id: int
    amount: float = Field(..., gt=0)
    description: str = Field(default="Transferencia entre mis tarjetas")
    transaction_date: date | None = None
    occurred_at: datetime | None = None
    tag_ids: list[int] = Field(default_factory=list)


# ═══════════════════════════════════════════════════════════════════════════
# Planned Expense (Plan de Gastos: Fijo / Personal / Ahorro)
# ═══════════════════════════════════════════════════════════════════════════
class PlannedExpenseCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    group: str = Field(default="FIXED")  # FIXED | PERSONAL | SAVINGS
    estimated_amount: float = Field(..., ge=0)
    due_day: int | None = Field(default=None, ge=1, le=31)
    due_date: date | None = None
    account_id: int | None = None
    notes: str | None = None
    is_active: bool = True


class PlannedExpenseUpdate(BaseModel):
    name: str | None = None
    group: str | None = None
    estimated_amount: float | None = Field(default=None, ge=0)
    due_day: int | None = Field(default=None, ge=1, le=31)
    due_date: date | None = None
    account_id: int | None = None
    notes: str | None = None
    is_active: bool | None = None


# ═══════════════════════════════════════════════════════════════════════════
# Budget
# ═══════════════════════════════════════════════════════════════════════════
class BudgetCreate(BaseModel):
    category: str  # FIXED | PERSONAL | SAVINGS
    monthly_limit: float = Field(..., ge=0)
    annual_limit: float | None = None
    year: int
    month: int = Field(..., ge=1, le=12)


class BudgetUpdate(BaseModel):
    monthly_limit: float | None = None
    annual_limit: float | None = None


class BudgetSummary(BaseModel):
    """Budget consumption summary for a given period."""
    category: str
    monthly_limit: float
    planned_amount: float = 0.0
    annual_limit: float | None = None
    spent_this_month: float
    spent_this_year: float
    month_progress_pct: float
    year_progress_pct: float | None = None
    salary_pct: float = 0.0


# ═══════════════════════════════════════════════════════════════════════════
# Categorization Rule
# ═══════════════════════════════════════════════════════════════════════════
class RuleCreate(BaseModel):
    keyword: str = Field(..., min_length=1)
    category: str  # FIXED | PERSONAL | SAVINGS
    is_active: bool = True
    priority: int = Field(default=0)


class RuleUpdate(BaseModel):
    keyword: str | None = None
    category: str | None = None
    is_active: bool | None = None
    priority: int | None = None


# ═══════════════════════════════════════════════════════════════════════════
# Installment / Debt (Deudas)
# ═══════════════════════════════════════════════════════════════════════════
class InstallmentCreate(BaseModel):
    account_id: int | None = None
    description: str = Field(..., min_length=1, max_length=200)
    creditor: str | None = None
    total_amount: float = Field(..., gt=0)
    installment_amount: float | None = None
    total_installments: int = Field(..., gt=0)
    paid_installments: int = Field(default=0, ge=0)
    start_date: date | None = None
    payment_day: int | None = Field(default=None, ge=1, le=31)
    next_due_date: date | None = None
    category: str = Field(default="PERSONAL")
    notes: str | None = None


class InstallmentUpdate(BaseModel):
    account_id: int | None = None
    description: str | None = None
    creditor: str | None = None
    total_amount: float | None = None
    installment_amount: float | None = None
    total_installments: int | None = None
    paid_installments: int | None = None
    start_date: date | None = None
    payment_day: int | None = Field(default=None, ge=1, le=31)
    next_due_date: date | None = None
    category: str | None = None
    notes: str | None = None
    status: str | None = None


class InstallmentSummary(BaseModel):
    total_active_debt: float
    total_paid_debt: float
    monthly_commitment: float
    active_count: int
    completed_count: int
