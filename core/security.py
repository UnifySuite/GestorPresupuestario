"""
Security utilities: password/PIN hashing, Windows DPAPI data protection, and JWT helpers.
"""
import ctypes
from ctypes import wintypes
import sys
import bcrypt
from datetime import datetime, timedelta, timezone

from jose import JWTError, jwt
from sqlalchemy.orm import Session

from core.config import settings
from core.exceptions import HTTPException, status
from db.database import get_db


# ---------------------------------------------------------------------------
# Windows DPAPI Protection (binds local secrets to the current Windows user)
# ---------------------------------------------------------------------------
class _DATA_BLOB(ctypes.Structure):
    _fields_ = [("cbData", wintypes.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def dpapi_protect(raw: bytes) -> bytes:
    """Encrypt bytes using Windows DPAPI (current Windows user). Falls back on non-Windows."""
    if sys.platform != "win32" or not raw:
        return raw
    try:
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        buf = ctypes.create_string_buffer(raw, len(raw))
        in_blob = _DATA_BLOB(len(raw), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        out_blob = _DATA_BLOB()
        # 0x1 = CRYPTPROTECT_UI_FORBIDDEN
        ok = crypt32.CryptProtectData(
            ctypes.byref(in_blob),
            "GestorPresupuestarioKey",
            None,
            None,
            None,
            0x1,
            ctypes.byref(out_blob),
        )
        if not ok:
            return raw
        try:
            return ctypes.string_at(out_blob.pbData, out_blob.cbData)
        finally:
            kernel32.LocalFree(out_blob.pbData)
    except Exception:
        return raw


def dpapi_unprotect(protected: bytes) -> bytes:
    """Decrypt bytes previously protected with Windows DPAPI."""
    if sys.platform != "win32" or not protected:
        return protected
    try:
        crypt32 = ctypes.windll.crypt32
        kernel32 = ctypes.windll.kernel32
        buf = ctypes.create_string_buffer(protected, len(protected))
        in_blob = _DATA_BLOB(len(protected), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
        out_blob = _DATA_BLOB()
        ok = crypt32.CryptUnprotectData(
            ctypes.byref(in_blob),
            None,
            None,
            None,
            None,
            0x1,
            ctypes.byref(out_blob),
        )
        if not ok:
            raise ValueError("No se pudo descifrar la llave local con Windows DPAPI.")
        try:
            return ctypes.string_at(out_blob.pbData, out_blob.cbData)
        finally:
            kernel32.LocalFree(out_blob.pbData)
    except Exception:
        raise

# ---------------------------------------------------------------------------
# Password hashing
# ---------------------------------------------------------------------------
def _prepare_password_bytes(password: str) -> bytes:
    """Encode password and safely truncate to bcrypt's 72 bytes limit."""
    return password.encode("utf-8")[:72]


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt directly."""
    pw_bytes = _prepare_password_bytes(password)
    salt = bcrypt.gensalt()
    return bcrypt.hashpw(pw_bytes, salt).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    """Verify a plaintext password against a bcrypt hash."""
    try:
        pw_bytes = _prepare_password_bytes(plain)
        hashed_bytes = hashed.encode("utf-8")
        return bcrypt.checkpw(pw_bytes, hashed_bytes)
    except Exception:
        return False


# ---------------------------------------------------------------------------
# JWT tokens
# ---------------------------------------------------------------------------
def create_access_token(data: dict, expires_delta: timedelta | None = None) -> str:
    """Create a signed JWT access token."""
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + (
        expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES)
    )
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict:
    """Decode and validate a JWT access token. Raises on failure."""
    try:
        payload = jwt.decode(
            token, settings.SECRET_KEY, algorithms=[settings.JWT_ALGORITHM]
        )
        return payload
    except JWTError:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token inválido o expirado",
            headers={"WWW-Authenticate": "Bearer"},
        )


# ---------------------------------------------------------------------------
# Current user retrieval
# ---------------------------------------------------------------------------
def get_user_from_token(token: str, db: Session):
    """Extrae el usuario autenticado a partir de un JWT token."""
    from models.models import User

    payload = decode_access_token(token)
    user_id: int | None = payload.get("sub")
    if user_id is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token inválido",
        )
    user = db.query(User).filter(User.id == int(user_id)).first()
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuario no encontrado",
        )
    return user

