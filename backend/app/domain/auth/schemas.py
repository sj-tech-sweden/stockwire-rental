from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, BeforeValidator, EmailStr, StringConstraints, WithJsonSchema

VALID_ROLES = {"admin", "manager", "warehouse", "viewer"}

# Checked when a password is set, not at login, so older shorter passwords keep working.
NewPassword = Annotated[str, StringConstraints(min_length=8, max_length=128)]
# Edit forms send an empty password to mean "keep the current one".
OptionalNewPassword = Annotated[
    NewPassword | None,
    BeforeValidator(lambda value: None if isinstance(value, str) and not value.strip() else value),
]
# For answers. The address was checked when it was saved, and is not checked again: EmailStr refuses
# internal addresses like name@company.local, which single sign-on accepts.
SavedEmail = Annotated[str, WithJsonSchema({"type": "string", "format": "email"})]


class UserSummary(BaseModel):
    id: int
    email: SavedEmail
    first_name: str | None = None
    last_name: str | None = None
    full_name: str
    is_active: bool
    role: str
    notification_channel: str
    auth_source: str
    external_provider: str | None = None
    created_at: datetime

    model_config = {"from_attributes": True}


class UserCreate(BaseModel):
    email: EmailStr
    password: NewPassword
    first_name: str = ""
    last_name: str = ""
    full_name: str = ""
    is_active: bool = True
    role: Literal["admin", "manager", "warehouse", "viewer"] = "viewer"
    notification_channel: Literal["email", "web_push", "both", "none"] = "both"


class UserUpdate(UserCreate):
    password: OptionalNewPassword = None


class UserLogin(BaseModel):
    email: str
    password: str


class UserSelfUpdate(BaseModel):
    email: EmailStr
    first_name: str = ""
    last_name: str = ""
    full_name: str = ""
    password: OptionalNewPassword = None
    notification_channel: Literal["email", "web_push", "both", "none"] = "both"


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserSummary
    refresh_token: str | None = None


class SSOProviderSummary(BaseModel):
    provider: str
    kind: Literal["oidc", "saml"]
    display_name: str
    enabled: bool
    auto_create_users: bool


class OIDCExchangeRequest(BaseModel):
    provider: str
    code: str
    redirect_uri: str
    state: str | None = None


class SAMLAssertionRequest(BaseModel):
    provider: str
    saml_response: str


class ForgotPasswordRequest(BaseModel):
    email: str


class ResetPasswordRequest(BaseModel):
    token: str
    new_password: NewPassword
