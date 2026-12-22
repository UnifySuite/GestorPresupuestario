"""
Local profile + PIN authentication, remembered-profile controls, recovery code, and safe deletion.
"""
import hashlib
import json
import re
import secrets

from sqlalchemy.orm import Session

from core.config import settings
from core.currencies import get_currency
from core.exceptions import HTTPException, status
from core.security import create_access_token, hash_password, verify_password
from models.models import Account, Transaction, User
from schemas.schemas import TokenResponse, UserLogin, UserRead, UserRegister
from services.category_service import ensure_default_tags

_RECOVERY_ALPHABET = "ABCDEFGHJKMNPQRSTUVWXYZ23456789"


def _normalize_recovery_code(code: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", (code or "").upper())


def _make_recovery_code() -> str:
    raw = "".join(secrets.choice(_RECOVERY_ALPHABET) for _ in range(12))
    return f"{raw[:4]}-{raw[4:8]}-{raw[8:12]}"


def _session_signature(user: User) -> str:
    """Create a local verification digest tied to the user's record."""
    raw = f"{user.id}:{user.username}:{user.hashed_password[:24]}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def save_remembered_session(user: User) -> None:
    """Persist user session locally so the app opens directly next time."""
    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    payload = {
        "user_id": user.id,
        "username": user.username,
        "sig": _session_signature(user),
    }
    settings.SESSION_FILE.write_text(json.dumps(payload, indent=2), encoding="utf-8")


def clear_remembered_session(only_for_user_id: int | None = None) -> None:
    """Remove saved local session (globally, or only if it belongs to a specific user)."""
    try:
        if not settings.SESSION_FILE.exists():
            return
        if only_for_user_id is not None:
            data = json.loads(settings.SESSION_FILE.read_text(encoding="utf-8"))
            if int(data.get("user_id", 0)) != int(only_for_user_id):
                return
        settings.SESSION_FILE.unlink()
    except Exception:
        if only_for_user_id is None:
            try:
                settings.SESSION_FILE.unlink()
            except OSError:
                pass


def is_session_remembered_for(user_id: int) -> bool:
    """Return True if auto-login session file is currently active for user_id."""
    if not settings.SESSION_FILE.exists():
        return False
    try:
        data = json.loads(settings.SESSION_FILE.read_text(encoding="utf-8"))
        return int(data.get("user_id", 0)) == int(user_id)
    except Exception:
        return False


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


def list_profiles(db: Session) -> list[User]:
    """Return all local profiles ordered by creation."""
    return db.query(User).order_by(User.id.asc()).all()


def list_remembered_profiles(db: Session) -> list[User]:
    """Return local profiles configured to appear on the unlock screen."""
    return (
        db.query(User)
        .filter(User.show_in_login == True)  # noqa: E712
        .order_by(User.id.asc())
        .all()
    )


def has_any_profiles(db: Session) -> bool:
    """Return True if at least one profile exists in the database (remembered or hidden)."""
    return db.query(User.id).first() is not None


def set_profile_login_visibility(db: Session, user_id: int, visible: bool) -> User:
    """Show or forget a profile from the login screen without deleting any account data."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Perfil no encontrado.")
    user.show_in_login = bool(visible)
    db.commit()
    db.refresh(user)
    if not visible:
        clear_remembered_session(only_for_user_id=user.id)
    return user


def create_local_profile(
    db: Session,
    username: str,
    pin: str,
    currency_code: str = "CLP",
    monthly_income: float = 0.0,
    show_in_login: bool = True,
) -> User:
    """Create a new local profile using Name + PIN/Password (no email needed)."""
    clean_name = username.strip()
    if len(clean_name) < 2:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El nombre debe tener al menos 2 caracteres.",
        )
    if len(pin.strip()) < 4:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El PIN o clave debe tener al menos 4 caracteres.",
        )

    dup = db.query(User).filter(User.username.ilike(clean_name)).first()
    if dup:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Ya existe un perfil llamado '{clean_name}'.",
        )

    currency = get_currency(currency_code)
    if not currency:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Moneda no soportada: {currency_code}",
        )

    slug = re.sub(r"[^a-z0-9]+", "_", clean_name.lower()).strip("_") or "perfil"
    internal_id = f"local:{slug}:{secrets.token_hex(3)}"

    user = User(
        email=internal_id,
        username=clean_name,
        hashed_password=hash_password(pin.strip()),
        currency_code=currency_code.upper(),
        locale=currency["locale"],
        monthly_income=max(0.0, float(monthly_income or 0.0)),
        show_in_login=bool(show_in_login),
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    ensure_default_tags(db, user.id)
    return user


def verify_profile_pin(db: Session, user_id: int, pin: str) -> User | None:
    """Verify a local profile's PIN or password."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user or not verify_password(pin.strip(), user.hashed_password):
        return None
    ensure_default_tags(db, user.id)
    return user


def verify_username_pin(
    db: Session,
    username: str,
    pin: str,
    remember_in_login: bool | None = None,
) -> User | None:
    """Authenticate by profile name + PIN (used when a profile was forgotten from the start list)."""
    clean_name = username.strip()
    if not clean_name or not pin.strip():
        return None
    user = db.query(User).filter(User.username.ilike(clean_name)).first()
    if not user or not verify_password(pin.strip(), user.hashed_password):
        return None
    if remember_in_login is not None and bool(user.show_in_login) != bool(remember_in_login):
        user.show_in_login = bool(remember_in_login)
        db.commit()
        db.refresh(user)
    ensure_default_tags(db, user.id)
    return user


def change_profile_pin(db: Session, user_id: int, current_pin: str, new_pin: str) -> User:
    """Update a profile's PIN/password after verifying the current one."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Perfil no encontrado.")
    if not verify_password(current_pin.strip(), user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="El PIN o clave actual es incorrecto.",
        )
    if len(new_pin.strip()) < 4:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El nuevo PIN debe tener al menos 4 caracteres.",
        )

    user.hashed_password = hash_password(new_pin.strip())
    db.commit()
    db.refresh(user)

    if is_session_remembered_for(user.id):
        save_remembered_session(user)
    return user


def generate_recovery_code(
    db: Session,
    user_id: int,
    current_pin: str | None = None,
    require_pin: bool = True,
) -> str:
    """Generate and store a hashed one-time local recovery code (returns plaintext once)."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Perfil no encontrado.")
    if require_pin:
        if not current_pin or not verify_password(current_pin.strip(), user.hashed_password):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="El PIN o clave actual es incorrecto.",
            )

    code = _make_recovery_code()
    user.recovery_code_hash = hash_password(_normalize_recovery_code(code))
    db.commit()
    db.refresh(user)
    return code


def reset_pin_with_recovery_code(
    db: Session,
    username: str,
    recovery_code: str,
    new_pin: str,
) -> tuple[User, str]:
    """Verify recovery code, set a new PIN, and rotate the recovery code."""
    clean_name = username.strip()
    norm_code = _normalize_recovery_code(recovery_code)
    clean_pin = new_pin.strip()

    if len(clean_pin) < 4:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="El nuevo PIN debe tener al menos 4 caracteres.",
        )

    user = db.query(User).filter(User.username.ilike(clean_name)).first()
    if not user or not user.recovery_code_hash:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Perfil no encontrado o sin código de recuperación configurado.",
        )
    if not norm_code or not verify_password(norm_code, user.recovery_code_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="El código de recuperación es incorrecto.",
        )

    next_code = _make_recovery_code()
    user.hashed_password = hash_password(clean_pin)
    user.recovery_code_hash = hash_password(_normalize_recovery_code(next_code))
    db.commit()
    db.refresh(user)

    if is_session_remembered_for(user.id):
        save_remembered_session(user)
    return user, next_code


def delete_local_profile(db: Session, user_id: int, current_pin: str) -> None:
    """Permanently delete a profile and all its local data (requires current PIN verification)."""
    user = db.query(User).filter(User.id == user_id).first()
    if not user:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Perfil no encontrado.")
    if not verify_password(current_pin.strip(), user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="PIN o clave incorrectos. No se eliminó el perfil.",
        )

    # Clear self-referencing transfer links and refresh ORM state before cascade deletion
    account_ids = [r[0] for r in db.query(Account.id).filter(Account.user_id == user.id).all()]
    if account_ids:
        (
            db.query(Transaction)
            .filter(Transaction.account_id.in_(account_ids))
            .update({Transaction.linked_transaction_id: None}, synchronize_session="fetch")
        )
        db.flush()
        db.expire_all()
        user = db.query(User).filter(User.id == user_id).first()

    clear_remembered_session(only_for_user_id=user_id)
    if user is not None:
        db.delete(user)
    db.commit()


def register_user(db: Session, data: UserRegister) -> TokenResponse:
    """Register a user (kept compatible with legacy schemas/tests)."""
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

    ensure_default_tags(db, user.id)

    token = create_access_token({"sub": str(user.id)})
    return TokenResponse(
        access_token=token,
        user=UserRead.model_validate(user),
    )


def login_user(db: Session, data: UserLogin) -> TokenResponse:
    """Authenticate by email or username."""
    ident = data.email.lower().strip()
    user = db.query(User).filter((User.email == ident) | (User.username.ilike(ident))).first()
    if not user or not verify_password(data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Perfil o PIN incorrectos.",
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
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Perfil no encontrado.")
    user.monthly_income = max(0.0, float(monthly_income))
    db.commit()
    db.refresh(user)
    return user


def get_user_by_id(db: Session, user_id: int) -> User | None:
    return db.query(User).filter(User.id == user_id).first()
