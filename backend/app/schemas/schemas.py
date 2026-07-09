"""
LegalMind AI – Pydantic Schemas (Auth & User)
"""

import re
from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.models.user import UserRole, UserStatus


# ─── Request Schemas ─────────────────────────────────────────

class UserRegisterRequest(BaseModel):
    """Schema for user registration."""

    email: EmailStr
    username: str = Field(..., min_length=3, max_length=50, pattern=r"^[a-zA-Z0-9_-]+$")
    full_name: str = Field(..., min_length=2, max_length=255)
    password: str = Field(..., min_length=8, max_length=100)
    role: UserRole = UserRole.CLIENT

    @field_validator("password")
    @classmethod
    def validate_password_strength(cls, v: str) -> str:
        if not re.search(r"[A-Z]", v):
            raise ValueError("Password must contain at least one uppercase letter")
        if not re.search(r"[a-z]", v):
            raise ValueError("Password must contain at least one lowercase letter")
        if not re.search(r"\d", v):
            raise ValueError("Password must contain at least one digit")
        return v


class UserLoginRequest(BaseModel):
    """Schema for user login."""

    email: EmailStr
    password: str


class RefreshTokenRequest(BaseModel):
    """Schema for token refresh."""

    refresh_token: str


class ChangePasswordRequest(BaseModel):
    """Schema for password change."""

    current_password: str
    new_password: str = Field(..., min_length=8)


# ─── Response Schemas ────────────────────────────────────────

class UserResponse(BaseModel):
    """Public user profile schema."""

    id: UUID
    email: str
    username: str
    full_name: str
    role: UserRole
    status: UserStatus
    is_verified: bool
    avatar_url: Optional[str] = None
    bio: Optional[str] = None
    specialization: Optional[str] = None
    created_at: datetime
    last_login: Optional[datetime] = None

    model_config = {"from_attributes": True}


class TokenResponse(BaseModel):
    """JWT token response schema."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int  # seconds
    user: UserResponse


class UserUpdateRequest(BaseModel):
    """Schema for profile updates."""

    full_name: Optional[str] = Field(None, min_length=2, max_length=255)
    bio: Optional[str] = Field(None, max_length=1000)
    specialization: Optional[str] = Field(None, max_length=255)
    bar_number: Optional[str] = Field(None, max_length=100)
    avatar_url: Optional[str] = Field(None, max_length=500)


# ─── Chat Schemas ────────────────────────────────────────────

class ChatCreateRequest(BaseModel):
    """Create a new chat session."""

    title: Optional[str] = Field(None, max_length=500)
    agent_type: Optional[str] = None


class MessageRequest(BaseModel):
    """Send a message in a chat."""

    content: str = Field(..., min_length=1, max_length=10000)
    chat_id: Optional[UUID] = None
    stream: bool = True


class MessageResponse(BaseModel):
    """Message response schema."""

    id: UUID
    chat_id: UUID
    role: str
    content: str
    agent_used: Optional[str] = None
    model_used: Optional[str] = None
    tokens_used: Optional[int] = None
    latency_ms: Optional[int] = None
    citations: Optional[list] = None
    sources: Optional[list] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class ChatResponse(BaseModel):
    """Chat session response schema."""

    id: UUID
    title: str
    status: str
    is_bookmarked: bool
    agent_type: Optional[str] = None
    message_count: int = 0
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


# ─── Document Schemas ────────────────────────────────────────

class DocumentResponse(BaseModel):
    """Document metadata response schema."""

    id: UUID
    filename: str
    original_name: str
    file_type: str
    file_size: int
    status: str
    summary: Optional[str] = None
    page_count: Optional[int] = None
    word_count: Optional[int] = None
    risk_score: Optional[float] = None
    created_at: datetime
    processed_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


# ─── Common Schemas ──────────────────────────────────────────

class PaginationParams(BaseModel):
    """Common pagination parameters."""

    page: int = Field(default=1, ge=1)
    per_page: int = Field(default=20, ge=1, le=100)


class APIResponse(BaseModel):
    """Standard API response envelope."""

    success: bool = True
    message: str = "OK"
    data: Optional[dict] = None


class ErrorResponse(BaseModel):
    """Standard error response."""

    success: bool = False
    error: str
    detail: Optional[str] = None
    code: Optional[str] = None
