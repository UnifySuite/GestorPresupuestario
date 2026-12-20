"""
Budget service: CRUD and 3-bucket analytics (Gasto Fijo / Gasto Personal / Ahorro)
combined with PlannedExpense items and user's configured monthly income.
"""
from sqlalchemy import extract, func
from sqlalchemy.orm import Session

from core.exceptions import HTTPException
from models.models import Account, Budget, Transaction, User
from schemas.schemas import BudgetCreate, BudgetSummary, BudgetUpdate
from services.planned_expense_service import get_planned_totals


def create_budget(db: Session, user: User, data: BudgetCreate) -> Budget:
    """Create or update a budget for a category/month/year."""
    existing = (
        db.query(Budget)
        .filter(
            Budget.user_id == user.id,
            Budget.category == data.category,
            Budget.year == data.year,
            Budget.month == data.month,
        )
        .first()
    )
    if existing:
        existing.monthly_limit = data.monthly_limit
        if data.annual_limit is not None:
            existing.annual_limit = data.annual_limit
        db.commit()
        db.refresh(existing)
        return existing

    budget = Budget(
        user_id=user.id,
        category=data.category,
        monthly_limit=data.monthly_limit,
        annual_limit=data.annual_limit,
        year=data.year,
        month=data.month,
    )
    db.add(budget)
    db.commit()
    db.refresh(budget)
    return budget


def get_budgets(db: Session, user_id: int, year: int | None = None, month: int | None = None) -> list[Budget]:
    query = db.query(Budget).filter(Budget.user_id == user_id)
    if year:
        query = query.filter(Budget.year == year)
    if month:
        query = query.filter(Budget.month == month)
    return query.order_by(Budget.year.desc(), Budget.month.desc()).all()


def update_budget(db: Session, user_id: int, budget_id: int, data: BudgetUpdate) -> Budget:
    budget = (
        db.query(Budget)
        .filter(Budget.id == budget_id, Budget.user_id == user_id)
        .first()
    )
    if not budget:
        raise HTTPException(status_code=404, detail="Presupuesto no encontrado")

    if data.monthly_limit is not None:
        budget.monthly_limit = data.monthly_limit
    if data.annual_limit is not None:
        budget.annual_limit = data.annual_limit
    db.commit()
    db.refresh(budget)
    return budget


def _get_spent(db: Session, user_id: int, category: str, year: int, month: int | None = None) -> float:
    """Calculate total classified EXPENSE for a budget bucket in a given period."""
    query = (
        db.query(func.coalesce(func.sum(Transaction.amount), 0.0))
        .join(Account)
        .filter(
            Account.user_id == user_id,
            Transaction.type == "EXPENSE",
            Transaction.category == category,
            Transaction.status == "CLASSIFIED",
            extract("year", Transaction.transaction_date) == year,
        )
    )
    if month is not None:
        query = query.filter(extract("month", Transaction.transaction_date) == month)
    return float(query.scalar() or 0.0)


def get_budget_summary(db: Session, user_id: int, year: int, month: int) -> list[BudgetSummary]:
    """
    Return the 3-bucket summary (FIXED, PERSONAL, SAVINGS) for the given month.
    Uses explicit Budget monthly_limit if set, otherwise falls back to the sum of active
    PlannedExpense items in that bucket. Also computes % of monthly_income.
    """
    user = db.query(User).filter(User.id == user_id).first()
    salary = float(user.monthly_income or 0.0) if user else 0.0

    budgets = {b.category: b for b in get_budgets(db, user_id, year=year, month=month)}
    planned = get_planned_totals(db, user_id)

    summaries: list[BudgetSummary] = []
    for cat in ("FIXED", "PERSONAL", "SAVINGS"):
        b = budgets.get(cat)
        planned_amt = float(planned.get(cat, 0.0))
        monthly_limit = float(b.monthly_limit) if (b and b.monthly_limit > 0) else planned_amt
        annual_limit = b.annual_limit if b else None

        spent_month = _get_spent(db, user_id, cat, year, month)
        spent_year = _get_spent(db, user_id, cat, year)

        month_pct = (spent_month / monthly_limit * 100.0) if monthly_limit > 0 else 0.0
        year_pct = (spent_year / annual_limit * 100.0) if (annual_limit and annual_limit > 0) else None
        salary_pct = (spent_month / salary * 100.0) if salary > 0 else 0.0

        summaries.append(
            BudgetSummary(
                category=cat,
                monthly_limit=round(monthly_limit, 2),
                planned_amount=round(planned_amt, 2),
                annual_limit=annual_limit,
                spent_this_month=round(spent_month, 2),
                spent_this_year=round(spent_year, 2),
                month_progress_pct=round(month_pct, 1),
                year_progress_pct=round(year_pct, 1) if year_pct is not None else None,
                salary_pct=round(salary_pct, 1),
            )
        )

    return summaries
