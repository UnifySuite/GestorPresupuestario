"""
Category tags service: default tags seeding and CRUD (max 3 tags per transaction).
"""
from sqlalchemy.orm import Session

from core.exceptions import HTTPException, status
from models.models import CategoryTag
from schemas.schemas import CategoryTagCreate

BUDGET_GROUP_LABELS: dict[str, str] = {
    "FIXED": "Gasto Fijo",
    "PERSONAL": "Gasto Personal",
    "SAVINGS": "Ahorro",
}

BUDGET_GROUP_ICONS: dict[str, str] = {
    "FIXED": "",
    "PERSONAL": "",
    "SAVINGS": "",
}

DEFAULT_CATEGORY_TAGS: list[tuple[str, str, str, str]] = [
    # (name, default_group, icon, color)
    ("Transferencia", "PERSONAL", "", "#38bdf8"),
    ("Depósito", "SAVINGS", "", "#22c55e"),
    ("Compra", "PERSONAL", "", "#f59e0b"),
    ("Venta", "PERSONAL", "", "#10b981"),
    ("Juego", "PERSONAL", "", "#a855f7"),
    ("Ropa", "PERSONAL", "", "#ec4899"),
    ("Comida", "PERSONAL", "", "#fb923c"),
    ("Supermercado", "FIXED", "", "#84cc16"),
    ("Transporte", "FIXED", "", "#06b6d4"),
    ("Servicios / Cuentas", "FIXED", "", "#eab308"),
    ("Arriendo / Vivienda", "FIXED", "", "#6366f1"),
    ("Suscripción", "FIXED", "", "#8b5cf6"),
    ("Salud", "FIXED", "", "#ef4444"),
    ("Educación", "FIXED", "", "#3b82f6"),
    ("Entretenimiento", "PERSONAL", "", "#f43f5e"),
    ("Ahorro / Inversión", "SAVINGS", "", "#14b8a6"),
    ("Sueldo / Ganancia", "FIXED", "", "#4ade80"),
    ("Deuda / Cuota", "FIXED", "", "#f97316"),
]


def ensure_default_tags(db: Session, user_id: int) -> list[CategoryTag]:
    """Ensure the user has the standard set of readable category tags."""
    existing_names = {
        row[0].lower()
        for row in db.query(CategoryTag.name).filter(CategoryTag.user_id == user_id).all()
    }
    created = False
    for name, default_group, icon, color in DEFAULT_CATEGORY_TAGS:
        if name.lower() not in existing_names:
            db.add(
                CategoryTag(
                    user_id=user_id,
                    name=name,
                    default_group=default_group,
                    icon=icon,
                    color=color,
                    is_default=True,
                )
            )
            created = True
    if created:
        db.commit()
    return get_tags(db, user_id)


def get_tags(db: Session, user_id: int) -> list[CategoryTag]:
    """Return all category tags for a user ordered alphabetically."""
    return (
        db.query(CategoryTag)
        .filter(CategoryTag.user_id == user_id)
        .order_by(CategoryTag.is_default.desc(), CategoryTag.name.asc())
        .all()
    )


def create_tag(db: Session, user_id: int, data: CategoryTagCreate) -> CategoryTag:
    """Create a custom category tag for a user."""
    clean_name = data.name.strip()
    existing = (
        db.query(CategoryTag)
        .filter(CategoryTag.user_id == user_id, CategoryTag.name.ilike(clean_name))
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Ya existe una categoría llamada '{clean_name}'.",
        )

    group = (data.default_group or "PERSONAL").upper()
    if group not in ("FIXED", "PERSONAL", "SAVINGS"):
        group = "PERSONAL"

    tag = CategoryTag(
        user_id=user_id,
        name=clean_name,
        default_group=group,
        icon=(data.icon or "").strip(),
        color=data.color or "#6366f1",
        is_default=False,
    )
    db.add(tag)
    db.commit()
    db.refresh(tag)
    return tag


def delete_tag(db: Session, user_id: int, tag_id: int) -> None:
    """Delete a user's category tag."""
    tag = (
        db.query(CategoryTag)
        .filter(CategoryTag.id == tag_id, CategoryTag.user_id == user_id)
        .first()
    )
    if not tag:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Categoría no encontrada.")
    db.delete(tag)
    db.commit()
