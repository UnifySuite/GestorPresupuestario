"""
Pydantic schemas for multi-account IMAP email synchronization (max 10 per user).
"""
from datetime import datetime
from pydantic import BaseModel, Field


class EmailAccountCreate(BaseModel):
    label: str = Field(default="Correo Principal", min_length=1, max_length=80)
    email_address: str = Field(..., min_length=5, max_length=160)
    imap_server: str = Field(default="imap.gmail.com", min_length=3, max_length=120)
    imap_port: int = Field(default=993, ge=1, le=65535)
    app_password: str = Field(..., min_length=1)
    is_active: bool = True


class EmailAccountUpdate(BaseModel):
    label: str | None = None
    email_address: str | None = None
    imap_server: str | None = None
    imap_port: int | None = None
    app_password: str | None = None
    is_active: bool | None = None


class EmailAccountRead(BaseModel):
    id: int
    user_id: int
    label: str
    email_address: str
    imap_server: str
    imap_port: int
    is_active: bool
    last_sync_at: datetime | None
    created_at: datetime
    updated_at: datetime | None

    class Config:
        from_attributes = True


class EmailSyncResult(BaseModel):
    success: bool
    transactions_added: int
    emails_scanned: int = 0
    accounts_synced: int = 0
    errors: list[str] = Field(default_factory=list)
    message: str
