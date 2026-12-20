"""
Authentication, user profile, and local "Remember Session" service.
"""
import hashlib
import json
from sqlalchemy.orm import Session

from core.config import settings
from core.currencies import get_currency
from core.exceptions import HTTPException, status
from core.security import create_access_token, hash_password, verify_password
from models.models import User
from schemas.schemas import UserRegister, UserLogin, TokenResponse, UserRead
from services.category_service import ensure_default_tags


def _session_signature(user: User) -> str:
    """Create a local verification digest tied to the user's record."""
    raw = f"{user.id}:{user.email}:{user.hashed_password[:24]}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def save_remembered_session(user: User) -> None:
    """Persist user session locally so the app opens directly next time."""
    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "user_id": user.id,
        "email": user.email,
        "sig": _session_signature(user),
    }
    settings.SESSION_FILE.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def clear_remembered_session() -> None:
    """Remove any saved local session."""
    try:
        if settings.SESSION_FILE.exists():
            settings.SESSION_FILE.unlink()
    except OSError:
        pass


def load_remembered_user(db: Session) -> User | None:
    """Load and verify the remembered user if a valid local session exists."""
    if not settings.SESSION_FILE.exists():
        return None
    try:
        data = json.loads(settings.SESSION_FILE.read_text(encoding="utf-8"))
        user_id = int(data.get("user_id", 0))
        sig = str(data.get("sig", ""))
        if not user_id or not sig:
            return None
        user = db.query(User).filter(User.id == user_id).first()
        if not user or _session_signature(user) != sig:
            clear_remembered_session()
            return None
        ensure_default_tags(db, user.id)
        return user
    except Exception:
        clear_remembered_session()
        return None


def register_user(db: Session, data: UserRegister) -> TokenResponse:
    """Register a new user, seed default categories, and return a token."""
    existing = db.query(User).filter(User.email == data.email.lower().strip()).first()
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Ya existe una cuenta con ese correo electrónico.",
        )

    currency = get_currency(data.currency_code)
    if not currency:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Moneda no soportada: {data.currency_code}",
        )

    user = User(
        email=data.email.lower().strip(),
        username=data.username.strip(),
        hashed_password=hash_password(data.password),
        currency_code=data.currency_code.upper(),
        locale=currency["locale"],
        monthly_income=float(data.monthly_income or 0.0),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    # Seed standard Spanish category tags
    ensure_default_tags(db, user.id)

    token = create_access_token({"sub": str(user.id)})
    return TokenResponse(
        access_token=token,
        user=UserRead.model_validate(user),
    )


def login_user(db: Session, data: UserLogin) -> TokenResponse:
    """Authenticate a user and return an access token."""
    user = db.query(User).filter(User.email == data.email.lower().strip()).first()
    if not user or not verify_password(data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Correo o contraseña incorrectos.",
        )

    ensure_default_tags(db, user.id)

    token = create_access_token({"sub": str(user.id)})
    return TokenResponse(
        access_token=token,
        user=UserRead.model_validate(user),
    )


def update_monthly_income(db: Session, user_id: int, monthly_income: float) -> User:
    """Update the user's configured monthly salary / income target."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Usuario no encontrado.")
    user.monthly_income = max(0.0, float(monthly_income))
    db.commit()
    db.refresh(user)
    return user


def get_user_by_id(db: Session, user_id: int) -> User | None:
    return db.query(User).filter(User.id == user_id).first()
