import uuid

from pydantic import BaseModel, EmailStr, Field


class LoginIn(BaseModel):
    email: EmailStr
    password: str
    code: str | None = None


class RefreshIn(BaseModel):
    refresh_token: str


class TokenOut(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"


class ForgotIn(BaseModel):
    email: EmailStr


class ResetIn(BaseModel):
    token: str
    new_password: str


class MfaCodeIn(BaseModel):
    code: str = Field(min_length=6, max_length=6)


class UserCreate(BaseModel):
    email: EmailStr
    password: str
    full_name: str = Field(min_length=1, max_length=200)
    role_code: str
    organization_id: uuid.UUID | None = None  # faqat super_admin uchun


class UserUpdate(BaseModel):
    full_name: str | None = None
    role_code: str | None = None
    is_active: bool | None = None


class UserOut(BaseModel):
    model_config = {"from_attributes": True}
    id: uuid.UUID
    email: str
    full_name: str
    role_code: str
    organization_id: uuid.UUID | None
    is_active: bool
    mfa_enabled: bool


class MeOut(UserOut):
    permissions: list[str] = []
