"""
Multi-account IMAP Email Synchronization Service (up to 10 email accounts per user).
Supports 1-week, 1-month, and 1-year historical sync across banks, fintechs,
gaming stores (Steam, PlayStation, Xbox, etc.), and e-commerce receipts.
Detects card/account automatically and leaves movements as PENDING for user classification.
"""
from __future__ import annotations

import email
import hashlib
import imaplib
import os
import re
from datetime import date, datetime, timedelta, timezone
from email.header import decode_header
from email.utils import parsedate_to_datetime
from html.parser import HTMLParser
from typing import Callable

from cryptography.fernet import Fernet
from sqlalchemy.orm import Session

from core.config import settings
from core.exceptions import HTTPException, status
from core.security import dpapi_protect, dpapi_unprotect
from models.models import Account, EmailAccount, Transaction, User
from schemas.email_integration import EmailAccountCreate, EmailAccountUpdate, EmailSyncResult
from schemas.schemas import TransactionCreate
from services import transaction_service
from services.account_service import recalculate_balance

# Common IMAP provider presets for the UI
IMAP_PRESETS: dict[str, tuple[str, int]] = {
    "Gmail": ("imap.gmail.com", 993),
    "Outlook / Hotmail": ("outlook.office365.com", 993),
    "Yahoo": ("imap.mail.yahoo.com", 993),
    "iCloud": ("imap.mail.me.com", 993),
    "Personalizado": ("", 993),
}

# Sync period presets (label -> days)
SYNC_PERIODS: list[tuple[str, int]] = [
    ("Última semana (7 días)", 7),
    ("Último mes (30 días)", 30),
    ("Último año (365 días)", 365),
]


# ---------------------------------------------------------------------------
# Local Fernet Encryption (protected with Windows DPAPI per user session)
# ---------------------------------------------------------------------------
_DPAPI_PREFIX = b"DPAPI:"


def _write_protected_key(key_bytes: bytes) -> None:
    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    protected = dpapi_protect(key_bytes)
    if protected != key_bytes:
        settings.KEY_FILE.write_bytes(_DPAPI_PREFIX + protected)
    else:
        settings.KEY_FILE.write_bytes(key_bytes)


def _load_or_create_cipher() -> Fernet:
    env_key = os.getenv("ENCRYPTION_KEY")
    if env_key:
        return Fernet(env_key.encode("utf-8"))

    settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
    if settings.KEY_FILE.exists():
        raw = settings.KEY_FILE.read_bytes()
        if raw.startswith(_DPAPI_PREFIX):
            key_bytes = dpapi_unprotect(raw[len(_DPAPI_PREFIX):]).strip()
            return Fernet(key_bytes)
        key_bytes = raw.strip()
        if key_bytes:
            # Transparently upgrade legacy plaintext key file to Windows DPAPI
            cipher = Fernet(key_bytes)
            _write_protected_key(key_bytes)
            return cipher

    new_key = Fernet.generate_key()
    _write_protected_key(new_key)
    return Fernet(new_key)


_cipher_suite = _load_or_create_cipher()


def encrypt_password(password: str) -> str:
    return _cipher_suite.encrypt(password.encode("utf-8")).decode("utf-8")


def decrypt_password(encrypted_password: str) -> str:
    return _cipher_suite.decrypt(encrypted_password.encode("utf-8")).decode("utf-8")


# ---------------------------------------------------------------------------
# HTML -> Plain Text Helper (stdlib only)
# ---------------------------------------------------------------------------
class _HTMLTextExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self._chunks: list[str] = []
        self._skip = False

    def handle_starttag(self, tag, attrs):
        if tag.lower() in ("script", "style", "head"):
            self._skip = True

    def handle_endtag(self, tag):
        if tag.lower() in ("script", "style", "head"):
            self._skip = False
        elif tag.lower() in ("p", "div", "br", "tr", "td", "li", "h1", "h2", "h3"):
            self._chunks.append(" ")

    def handle_data(self, data):
        if not self._skip:
            self._chunks.append(data)

    def get_text(self) -> str:
        return re.sub(r"\s+", " ", " ".join(self._chunks)).strip()


def _html_to_text(html_content: str) -> str:
    parser = _HTMLTextExtractor()
    try:
        parser.feed(html_content)
        return parser.get_text()
    except Exception:
        return re.sub(r"<[^>]+>", " ", html_content)


def _decode_mime_header(raw_val: str | None) -> str:
    if not raw_val:
        return ""
    out = []
    for part, charset in decode_header(raw_val):
        if isinstance(part, bytes):
            out.append(part.decode(charset or "utf-8", errors="ignore"))
        else:
            out.append(str(part))
    return "".join(out).strip()


# ---------------------------------------------------------------------------
# CRUD for Multiple Email Accounts (max 10 per user)
# ---------------------------------------------------------------------------
def get_email_accounts(db: Session, user_id: int) -> list[EmailAccount]:
    return (
        db.query(EmailAccount)
        .filter(EmailAccount.user_id == user_id)
        .order_by(EmailAccount.created_at.asc())
        .all()
    )


def create_email_account(db: Session, user_id: int, data: EmailAccountCreate) -> EmailAccount:
    current = get_email_accounts(db, user_id)
    if len(current) >= settings.MAX_EMAIL_ACCOUNTS:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Puedes vincular un máximo de {settings.MAX_EMAIL_ACCOUNTS} correos electrónicos.",
        )

    clean_email = data.email_address.strip().lower()
    dup = (
        db.query(EmailAccount)
        .filter(EmailAccount.user_id == user_id, EmailAccount.email_address == clean_email)
        .first()
    )
    if dup:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"El correo {clean_email} ya está registrado.",
        )

    acc = EmailAccount(
        user_id=user_id,
        label=data.label.strip(),
        email_address=clean_email,
        imap_server=data.imap_server.strip(),
        imap_port=int(data.imap_port),
        encrypted_password=encrypt_password(data.app_password.strip()),
        is_active=data.is_active,
    )
    db.add(acc)
    db.commit()
    db.refresh(acc)
    return acc


def update_email_account(
    db: Session,
    user_id: int,
    email_account_id: int,
    data: EmailAccountUpdate,
) -> EmailAccount:
    acc = (
        db.query(EmailAccount)
        .filter(EmailAccount.id == email_account_id, EmailAccount.user_id == user_id)
        .first()
    )
    if not acc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Correo no encontrado.")

    if data.label is not None and data.label.strip():
        acc.label = data.label.strip()
    if data.email_address is not None and data.email_address.strip():
        acc.email_address = data.email_address.strip().lower()
    if data.imap_server is not None and data.imap_server.strip():
        acc.imap_server = data.imap_server.strip()
    if data.imap_port is not None:
        acc.imap_port = int(data.imap_port)
    if data.app_password is not None and data.app_password.strip():
        acc.encrypted_password = encrypt_password(data.app_password.strip())
    if data.is_active is not None:
        acc.is_active = data.is_active

    db.commit()
    db.refresh(acc)
    return acc


def delete_email_account(db: Session, user_id: int, email_account_id: int) -> None:
    acc = (
        db.query(EmailAccount)
        .filter(EmailAccount.id == email_account_id, EmailAccount.user_id == user_id)
        .first()
    )
    if not acc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Correo no encontrado.")
    db.delete(acc)
    db.commit()


def test_email_connection(email_address: str, imap_server: str, imap_port: int, app_password: str) -> tuple[bool, str]:
    """Verify IMAP credentials without saving anything."""
    try:
        mail = imaplib.IMAP4_SSL(imap_server.strip(), int(imap_port), timeout=15)
        mail.login(email_address.strip(), app_password.strip())
        mail.select("inbox")
        mail.logout()
        return True, "Conexión exitosa con el servidor de correo."
    except imaplib.IMAP4.error as e:
        return False, f"No se pudo iniciar sesión (revisa tu contraseña de aplicación): {e}"
    except Exception as e:
        return False, f"Error de conexión IMAP: {e}"


# ---------------------------------------------------------------------------
# Parsing & Matching Logic (Banks + Fintechs + Steam + Commerce)
# ---------------------------------------------------------------------------
_TRANSACTION_KEYWORDS = [
    # Español (bancos / fintechs / comercio)
    "transferencia", "compra", "cargo", "abono", "pago", "pagaste",
    "notificación de uso", "notificacion de uso", "comprobante", "recibiste",
    "enviaste", "tarjeta", "transacción", "transaccion", "boleta", "factura",
    "depósito", "deposito", "giro", "retiro", "webpay", "transbank",
    "recibo", "suscripción", "suscripcion", "renovación", "renovacion",
    "pedido confirmado", "tu compra", "gracias por tu compra",
    # Inglés (Steam, PayPal, Apple, Google, Amazon, Epic, PlayStation, etc.)
    "thank you for your steam purchase", "steam purchase", "receipt",
    "payment", "invoice", "order confirmation", "you paid", "charged",
    "purchase confirmation", "your order", "subscription",
]

_KNOWN_SENDERS = [
    "bancoestado", "bancochile", "bancodechile", "santander", "bci", "mach",
    "falabella", "cmr", "coopeuch", "scotiabank", "itau", "mercadopago",
    "mercadolibre", "tenpo", "bice", "consorcio", "ripley", "webpay",
    "transbank", "flow.cl", "khipu", "steampowered", "steam", "paypal",
    "amazon", "aliexpress", "pedidosya", "uber", "rappi", "spotify",
    "netflix", "apple", "googleplay", "playstation", "xbox", "nintendo",
    "epicgames", "blizzard", "riotgames",
]

_BANK_PATTERNS: dict[str, list[str]] = {
    "bancoestado": ["bancoestado", "banco estado", "cuentarut", "cuenta rut", "bancoestado.cl"],
    "bancochile": ["bancochile", "banco de chile", "banco chile", "edwards", "bancochile.cl", "fan"],
    "mercadopago": ["mercadopago", "mercado pago", "mercadopago.cl", "mercadopago.com"],
    "coopeuch": ["coopeuch", "coopeuch.cl", "dale"],
    "santander": ["santander", "santander.cl"],
    "falabella": ["falabella", "bancofalabella", "cmr", "falabella.cl"],
    "bci": ["bci", "mach", "bci.cl", "somosmach"],
    "scotiabank": ["scotiabank", "scotia", "scotiabank.cl"],
    "itau": ["itau", "itaú", "itau.cl"],
    "tenpo": ["tenpo", "tenpo.cl"],
    "bice": ["bice", "bice.cl"],
    "consorcio": ["consorcio", "consorcio.cl"],
    "ripley": ["ripley", "bancoripley"],
    "lider": ["lider bci", "liderbci"],
}

_INCOME_HINTS = [
    "abono", "recibiste", "recibida", "te transfirieron", "te han transferido",
    "depósito recibido", "deposito recibido", "ingreso", "reembolso", "refund",
    "devolución", "devolucion", "pago recibido", "venta realizada",
]


def _looks_like_transaction_email(from_header: str, subject: str) -> bool:
    combined_sub = subject.lower()
    combined_from = from_header.lower()
    if any(kw in combined_sub for kw in _TRANSACTION_KEYWORDS):
        return True
    # Also accept known financial/store senders if subject has currency or amount hints
    if any(sender in combined_from for sender in _KNOWN_SENDERS):
        if re.search(r"(\$|clp|usd|eur|monto|total|compra|pago|receipt|purchase)", combined_sub):
            return True
    return False


def _parse_amount(text: str) -> float | None:
    """
    Extract monetary amount from email text.
    Supports formats: $15.000, $ 1.250.000, CLP$ 12.990, CLP 15.000, US$19.99, USD 19.99, €10,50.
    """
    patterns = [
        r"(?:monto|total|valor|importe|pagaste|recibiste|compra por|cargo por)[^\d$€]{0,20}(?:CLP|USD|US|EUR)?\s*[\$€]\s*([\d\.,]+)",
        r"(?:CLP|USD|US\$|\$|€)\s*([\d]{1,3}(?:[\.,]\d{3})+(?:[\.,]\d{1,2})?)",
        r"(?:CLP|USD|US\$|\$|€)\s*([\d]+(?:[\.,]\d{1,2})?)",
    ]
    for pat in patterns:
        match = re.search(pat, text, flags=re.IGNORECASE)
        if not match:
            continue
        raw = match.group(1).strip().rstrip(".,")
        val = _normalize_number(raw)
        if val and val > 0:
            return val
    return None


def _normalize_number(raw: str) -> float | None:
    if not raw:
        return None
    if "." in raw and "," not in raw:
        parts = raw.split(".")
        if len(parts) > 1 and all(len(p) == 3 for p in parts[1:]):
            raw = "".join(parts)
    elif "." in raw and "," in raw:
        if raw.rfind(",") > raw.rfind("."):
            raw = raw.replace(".", "").replace(",", ".")
        else:
            raw = raw.replace(",", "")
    elif "," in raw and "." not in raw:
        parts = raw.split(",")
        if len(parts) > 1 and all(len(p) == 3 for p in parts[1:]):
            raw = "".join(parts)
        else:
            raw = raw.replace(",", ".")
    try:
        val = float(raw)
        return val if val > 0 else None
    except ValueError:
        return None


def _match_account(accounts: list[Account], from_header: str, subject: str, body: str) -> Account | None:
    """
    Detect which card/account belongs to an email using:
    1) Last 4 digits of card (strongest signal)
    2) User-defined email_keywords on each card
    3) Card name & institution against From/Subject/Body
    4) Known Chilean bank/fintech patterns
    """
    if not accounts:
        return None
    if len(accounts) == 1:
        return accounts[0]

    body_sample = body[:2500].lower()
    from_lower = from_header.lower()
    subject_lower = subject.lower()
    full_text = f"{from_lower} {subject_lower} {body_sample}"

    best_acc: Account | None = None
    best_score = 0

    for acc in accounts:
        score = 0
        acc_name_l = (acc.name or "").lower()
        clean_name = re.sub(r"[\s_\-]", "", acc_name_l)
        inst_l = (acc.institution or "").lower()

        # 1. Last 4 digits match (e.g. **** 4821, terminada en 4821)
        if acc.last4 and len(acc.last4) == 4:
            if re.search(rf"(?:[\*\sxX\-]|terminada en\s*|final\s*){re.escape(acc.last4)}\b", full_text):
                score += 60
            elif acc.last4 in full_text:
                score += 25

        # 2. Custom keywords defined by the user on the card
        if acc.email_keywords:
            for kw in acc.email_keywords.split(","):
                kw_clean = kw.strip().lower()
                if len(kw_clean) >= 2:
                    if kw_clean in from_lower:
                        score += 35
                    elif kw_clean in subject_lower:
                        score += 25
                    elif kw_clean in body_sample:
                        score += 15

        # 3. Account name / institution match
        for token in (acc_name_l, inst_l):
            if token and len(token) >= 3:
                if token in from_lower:
                    score += 30
                elif token in subject_lower:
                    score += 18
                elif token in body_sample:
                    score += 10

        # 4. Known Chilean bank / fintech patterns
        acc_identity = f"{acc_name_l} {inst_l} {clean_name}"
        for bkey, kws in _BANK_PATTERNS.items():
            if bkey in acc_identity or any(kw in acc_identity for kw in kws):
                if any(kw in from_lower for kw in kws):
                    score += 35
                if any(kw in subject_lower for kw in kws):
                    score += 20
                if any(kw in body_sample for kw in kws):
                    score += 10

        if score > best_score:
            best_score = score
            best_acc = acc

    return best_acc if (best_acc and best_score > 0) else accounts[0]


def _extract_email_datetime(msg) -> datetime:
    """Extract exact local naive datetime from the email Date header."""
    raw_date = msg.get("Date")
    if raw_date:
        try:
            dt = parsedate_to_datetime(raw_date)
            if dt.tzinfo is not None:
                dt = dt.astimezone().replace(tzinfo=None)
            return dt.replace(microsecond=0)
        except Exception:
            pass
    return datetime.now().replace(microsecond=0)


def _extract_body_text(msg) -> str:
    plain_parts: list[str] = []
    html_parts: list[str] = []

    if msg.is_multipart():
        for part in msg.walk():
            ctype = part.get_content_type()
            disp = str(part.get("Content-Disposition") or "")
            if "attachment" in disp.lower():
                continue
            payload = part.get_payload(decode=True)
            if not payload:
                continue
            charset = part.get_content_charset() or "utf-8"
            decoded = payload.decode(charset, errors="ignore")
            if ctype == "text/plain":
                plain_parts.append(decoded)
            elif ctype == "text/html":
                html_parts.append(decoded)
    else:
        payload = msg.get_payload(decode=True)
        if payload:
            charset = msg.get_content_charset() or "utf-8"
            decoded = payload.decode(charset, errors="ignore")
            if msg.get_content_type() == "text/html":
                html_parts.append(decoded)
            else:
                plain_parts.append(decoded)

    if plain_parts:
        return "\n".join(plain_parts)
    if html_parts:
        return _html_to_text("\n".join(html_parts))
    return ""


def _build_friendly_description(from_header: str, subject: str) -> str:
    """Produce a clean, human-readable movement description from sender + subject."""
    sender_name = from_header.split("<")[0].strip().strip('"').strip("'")
    clean_subj = re.sub(r"\s+", " ", subject).strip()
    if sender_name and sender_name.lower() not in clean_subj.lower() and len(sender_name) <= 30:
        desc = f"{sender_name}: {clean_subj}"
    else:
        desc = clean_subj or sender_name or "Movimiento detectado por correo"
    return desc[:140]


def _make_message_fingerprint(email_address: str, msg_id: str | None, tx_date: date, subject: str, amount: float) -> str:
    if msg_id and msg_id.strip():
        raw = f"{email_address.lower()}::{msg_id.strip()}"
    else:
        raw = f"{email_address.lower()}::{tx_date.isoformat()}::{subject.strip().lower()[:80]}::{amount:.2f}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:40]


# ---------------------------------------------------------------------------
# Multi-Account Synchronization
# ---------------------------------------------------------------------------
def sync_email_accounts(
    db: Session,
    user: User,
    days: int = 7,
    email_account_ids: list[int] | None = None,
    progress_callback: Callable[[str, int, int], None] | None = None,
    cancel_check: Callable[[], bool] | None = None,
) -> EmailSyncResult:
    """
    Sync all active linked email accounts (or selected ones) over the given lookback window
    (7 days = 1 week, 30 days = 1 month, 365 days = 1 year).
    All detected movements are created as PENDING so the user classifies them in Movimientos Actuales.
    """
    query = db.query(EmailAccount).filter(EmailAccount.user_id == user.id)
    if email_account_ids:
        query = query.filter(EmailAccount.id.in_(email_account_ids))
    else:
        query = query.filter(EmailAccount.is_active == True)

    email_accounts = query.all()
    if not email_accounts:
        return EmailSyncResult(
            success=False,
            transactions_added=0,
            message="No tienes correos activos configurados. Agrega al menos un correo primero.",
        )

    cards = db.query(Account).filter(Account.user_id == user.id).all()
    if not cards:
        return EmailSyncResult(
            success=False,
            transactions_added=0,
            message="Primero crea al menos una tarjeta o cuenta en 'Tarjetas y Cuentas' para poder asignar los movimientos.",
        )

    since_date = (datetime.now() - timedelta(days=max(1, int(days)))).strftime("%d-%b-%Y")
    # Cap max emails inspected per account so a 1-year inbox stays responsive
    max_per_account = 120 if days <= 7 else (350 if days <= 30 else 1200)

    total_added = 0
    total_scanned = 0
    synced_accounts = 0
    errors: list[str] = []
    affected_card_ids: set[int] = set()

    # Load existing fingerprints for fast duplicate skipping
    existing_fingerprints = {
        row[0]
        for row in (
            db.query(Transaction.source_message_id)
            .join(Account)
            .filter(Account.user_id == user.id, Transaction.source_message_id.isnot(None))
            .all()
        )
    }

    for idx_acc, email_acc in enumerate(email_accounts, start=1):
        if cancel_check and cancel_check():
            break

        if progress_callback:
            progress_callback(f"Conectando a {email_acc.label} ({email_acc.email_address})...", idx_acc, len(email_accounts))

        mail = None
        try:
            password = decrypt_password(email_acc.encrypted_password)
            mail = imaplib.IMAP4_SSL(email_acc.imap_server, email_acc.imap_port, timeout=20)
            mail.login(email_acc.email_address, password)
            mail.select("inbox")

            res_status, messages = mail.search(None, f'(SINCE "{since_date}")')
            if res_status != "OK":
                errors.append(f"{email_acc.email_address}: no se pudo buscar correos.")
                continue

            email_ids = messages[0].split()
            # Newest emails first, bounded by max_per_account
            target_ids = list(reversed(email_ids))[:max_per_account]
            total_in_box = len(target_ids)

            for pos, e_id in enumerate(target_ids, start=1):
                if cancel_check and cancel_check():
                    break

                total_scanned += 1
                if progress_callback and (pos == 1 or pos % 10 == 0 or pos == total_in_box):
                    progress_callback(
                        f"Revisando {email_acc.label}: correo {pos} de {total_in_box}...",
                        pos,
                        max(1, total_in_box),
                    )

                # Step 1: lightweight header peek to skip non-transactional emails fast
                res_hdr, hdr_data = mail.fetch(e_id, "(BODY.PEEK[HEADER.FIELDS (FROM SUBJECT DATE MESSAGE-ID)])")
                if res_hdr != "OK" or not hdr_data:
                    continue

                raw_hdr = None
                for part in hdr_data:
                    if isinstance(part, tuple) and len(part) > 1:
                        raw_hdr = part[1]
                        break
                if not raw_hdr:
                    continue

                hdr_msg = email.message_from_bytes(raw_hdr)
                subject = _decode_mime_header(hdr_msg.get("Subject"))
                from_header = _decode_mime_header(hdr_msg.get("From"))

                if not _looks_like_transaction_email(from_header, subject):
                    continue

                # Step 2: fetch full email body only for transactional candidates
                res_full, msg_data = mail.fetch(e_id, "(BODY.PEEK[])")
                if res_full != "OK" or not msg_data:
                    continue

                raw_full = None
                for part in msg_data:
                    if isinstance(part, tuple) and len(part) > 1:
                        raw_full = part[1]
                        break
                if not raw_full:
                    continue

                full_msg = email.message_from_bytes(raw_full)
                body_text = _extract_body_text(full_msg)
                amount = _parse_amount(f"{subject} {body_text}")
                if not amount or amount <= 0:
                    continue

                tx_dt = _extract_email_datetime(full_msg)
                tx_date = tx_dt.date()
                msg_id = full_msg.get("Message-ID")
                fingerprint = _make_message_fingerprint(email_acc.email_address, msg_id, tx_date, subject, amount)
                if fingerprint in existing_fingerprints:
                    continue

                target_card = _match_account(cards, from_header, subject, body_text) or cards[0]
                text_hint = f"{subject} {body_text[:400]}".lower()
                is_income = any(h in text_hint for h in _INCOME_HINTS)
                suggested_type = "INCOME" if is_income else "EXPENSE"

                friendly_desc = _build_friendly_description(from_header, subject)
                tx_create = TransactionCreate(
                    account_id=target_card.id,
                    type=suggested_type,
                    amount=amount,
                    description=friendly_desc,
                    raw_description=f"[{email_acc.email_address}] {from_header} | {subject}"[:240],
                    transaction_date=tx_date,
                    occurred_at=tx_dt,
                    source_email=email_acc.email_address,
                    source_message_id=fingerprint,
                )
                try:
                    transaction_service.ingest_transaction(db, user, tx_create, force_pending=True)
                    existing_fingerprints.add(fingerprint)
                    total_added += 1
                    affected_card_ids.add(target_card.id)
                except Exception:
                    continue

            email_acc.last_sync_at = datetime.now(timezone.utc)
            db.commit()
            synced_accounts += 1

        except imaplib.IMAP4.error as e:
            errors.append(f"{email_acc.email_address}: error de autenticación IMAP ({e}).")
        except Exception as e:
            errors.append(f"{email_acc.email_address}: {e}")
        finally:
            if mail is not None:
                try:
                    mail.logout()
                except Exception:
                    pass

    for cid in affected_card_ids:
        recalculate_balance(db, cid)

    success = synced_accounts > 0
    if synced_accounts == 0 and errors:
        msg = "No se pudo sincronizar ningún correo.\n" + "\n".join(errors)
    elif errors:
        msg = (
            f"Sincronización parcial ({synced_accounts}/{len(email_accounts)} correos): "
            f"se detectaron {total_added} movimientos nuevos ({total_scanned} correos revisados).\n"
            + "\n".join(errors)
        )
    else:
        msg = (
            f"Sincronización completada en {synced_accounts} correo(s): "
            f"se detectaron {total_added} movimientos nuevos para clasificar "
            f"({total_scanned} correos revisados)."
        )

    return EmailSyncResult(
        success=success,
        transactions_added=total_added,
        emails_scanned=total_scanned,
        accounts_synced=synced_accounts,
        errors=errors,
        message=msg,
    )
