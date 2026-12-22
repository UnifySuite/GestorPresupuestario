"""
Category tags service: minimal default tags (Juego, Regalo, Estudio) and user-managed CRUD
(max 3 tags per transaction).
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
    ("Juego", "PERSONAL", "", "#a855f7"),
    ("Regalo", "PERSONAL", "", "#ec4899"),
    ("Estudio", "FIXED", "", "#3b82f6"),
]


def ensure_default_tags(db: Session, user_id: int) -> list[CategoryTag]:
    """
    Seed the 3 starter categories (Juego, Regalo, Estudio) ONLY when the user has no
    categories yet, so user deletions and custom categories are always respected.
    """
    existing_count = db.query(CategoryTag).filter(CategoryTag.user_id == user_id).count()
    if existing_count == 0:
        for name, default_group, icon, color in DEFAULT_CATEGORY_TAGS:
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
        db.commit()
    return get_tags(db, user_id)


def get_tags(db: Session, user_id: int) -> list[CategoryTag]:
    """Return all category tags for a user ordered alphabetically."""
    return (
        db.query(CategoryTag)
        .filter(CategoryTag.user_id == user_id)
        .order_by(CategoryTag.name.asc())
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
