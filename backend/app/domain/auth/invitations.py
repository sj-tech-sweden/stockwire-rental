"""Invitations: an admin says who may join and with which role, and they choose their own password."""

import hashlib
import json
import secrets
from datetime import UTC, datetime, timedelta
from html import escape
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import settings
from app.db.session import get_db
from app.domain.auth.deps import require_admin
from app.domain.auth.models import User, UserInvitation, is_expired
from app.domain.auth.router import _make_token_response, limiter
from app.domain.auth.schemas import (
    InvitationAccept,
    InvitationCreate,
    InvitationRead,
    InvitationResend,
    InvitationSummary,
    InvitationToken,
    InvitationWithLink,
    Token,
)
from app.domain.auth.security import hash_password
from app.domain.realtime.events import emit_realtime_event
from app.domain.settings.accessors import COMPANY_PROFILE_KEY, get_company_profile_default_language
from app.domain.settings.models import AppSetting
from app.services.email import EmailMessage, is_email_configured, send_email

router = APIRouter(prefix="/auth/invitations", tags=["auth"])

INVITATION_DAYS = 7

EMAIL_TEXTS = {
    "en": {
        "subject": "You are invited to {company}",
        "greeting": "Hi {name},",
        "body": "You have been invited to {company} in Stockwire Rental. Choose a password to get started.",
        "button": "Choose a password",
        "expires": "The link works once, and for {days} days.",
        "ignore": "If you did not expect this invitation, you can ignore this email.",
    },
    "sv": {
        "subject": "Du är inbjuden till {company}",
        "greeting": "Hej {name}!",
        "body": "Du har blivit inbjuden till {company} i Stockwire Rental. Välj ett lösenord för att komma igång.",
        "button": "Välj ett lösenord",
        "expires": "Länken fungerar en gång och i {days} dagar.",
        "ignore": "Om du inte väntade dig den här inbjudan kan du strunta i det här mejlet.",
    },
}


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _company_name(db: Session) -> str | None:
    raw = db.scalar(select(AppSetting.value_json).where(AppSetting.key == COMPANY_PROFILE_KEY))
    try:
        profile = json.loads(raw or "{}")
    except ValueError:
        return None
    return (profile.get("company_name") or None) if isinstance(profile, dict) else None


def _link(token: str, app_url: object | None) -> str:
    base = settings.frontend_base_url or settings.password_reset_base_url
    if not base and app_url:
        parts = urlsplit(str(app_url))
        base = f"{parts.scheme}://{parts.netloc}"
    return f"{(base or settings.effective_frontend_base_url).rstrip('/')}/invitation/{token}"


def _renew(invitation: UserInvitation) -> str:
    """Give the invitation a new link, which also stops the old one."""
    token = secrets.token_urlsafe(32)
    invitation.token_hash = _hash_token(token)
    invitation.expires_at = datetime.now(UTC) + timedelta(days=INVITATION_DAYS)
    invitation.email_status = "not_sent"
    return token


def _email(invitation: InvitationRead, link: str, db: Session) -> EmailMessage:
    texts = EMAIL_TEXTS.get(get_company_profile_default_language(db), EMAIL_TEXTS["en"])
    values = {
        "company": _company_name(db) or "Stockwire Rental",
        "name": invitation.full_name,
        "days": INVITATION_DAYS,
    }
    # A header can't hold a line break.
    subject = " ".join(texts["subject"].format(**values).split())
    text = {key: value.format(**values) for key, value in texts.items()}
    html = {key: escape(value) for key, value in text.items()}
    return EmailMessage(
        to=invitation.email,
        subject=subject,
        text_body="\n\n".join(
            [text["greeting"], text["body"], link, text["expires"], text["ignore"]]
        ),
        html_body=f"""<!DOCTYPE html>
<html>
<head><meta charset="utf-8"></head>
<body style="font-family: Arial, sans-serif; background: #f4f4f4; margin: 0; padding: 40px 20px;">
  <div style="max-width: 520px; margin: 0 auto; background: #ffffff; border-radius: 8px; padding: 32px 40px;">
    <p style="color: #333; line-height: 1.6;">{html["greeting"]}</p>
    <p style="color: #333; line-height: 1.6;">{html["body"]}</p>
    <p style="margin: 28px 0;">
      <a href="{escape(link)}" style="display: inline-block; padding: 12px 32px; background: #1976d2; border-radius: 4px; color: #ffffff; text-decoration: none; font-size: 16px;">{html["button"]}</a>
    </p>
    <p style="color: #777; font-size: 13px; line-height: 1.6;">{html["expires"]} {html["ignore"]}</p>
  </div>
</body>
</html>""",
    )


def _answer(
    db: Session, invitation: InvitationRead, token: str, app_url: object | None, *, email: bool
) -> InvitationWithLink:
    """Send the email, once the invitation is saved, and say how it went."""
    link = _link(token, app_url)
    error = None
    if email and is_email_configured(db):
        error = send_email(_email(invitation, link, db), db=db)
        invitation.email_status = "failed" if error else "sent"
        # A mail server can take its time. Meanwhile someone may have withdrawn or renewed it.
        updated = db.execute(
            update(UserInvitation)
            .where(UserInvitation.id == invitation.id, UserInvitation.token_hash == _hash_token(token))
            .values(email_status=invitation.email_status)
        )
        db.commit()
        if not updated.rowcount:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="The invitation was changed or withdrawn while the email was being sent",
            )
    return InvitationWithLink(invitation=invitation, link=link, email_error=error)


def _open_invitation(db: Session, token: str, *, lock: bool = False) -> UserInvitation:
    query = select(UserInvitation).where(UserInvitation.token_hash == _hash_token(token))
    # Locked so that two uses of the same link cannot both pass.
    invitation = db.scalar(query.with_for_update() if lock else query)
    if invitation is not None and not is_expired(invitation):
        return invitation
    raise HTTPException(
        status_code=status.HTTP_404_NOT_FOUND,
        detail="This invitation has been used, withdrawn or has expired. Ask for a new one.",
    )


def _get(db: Session, invitation_id: int) -> UserInvitation:
    invitation = db.get(UserInvitation, invitation_id, with_for_update=True)
    if invitation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Invitation not found")
    return invitation


@router.get("", response_model=list[InvitationRead])
def list_invitations(db: Session = Depends(get_db), _: User = Depends(require_admin)) -> list[UserInvitation]:
    return list(db.scalars(select(UserInvitation).order_by(UserInvitation.id)).all())


@router.post("", response_model=InvitationWithLink, status_code=status.HTTP_201_CREATED)
def create_invitation(
    payload: InvitationCreate,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> InvitationWithLink:
    email = str(payload.email).strip().lower()
    if db.scalar(select(User.id).where(func.lower(User.email) == email)) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Email already registered")
    invitation = UserInvitation(email=email, full_name=payload.full_name, role=payload.role)
    token = _renew(invitation)
    db.add(invitation)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Already invited") from None
    saved = InvitationRead.model_validate(invitation)
    db.commit()
    emit_realtime_event("auth.updated", {"entity": "invitation", "action": "create", "id": saved.id})
    return _answer(db, saved, token, payload.app_url, email=True)


@router.post("/lookup", response_model=InvitationSummary)
@limiter.limit("30/minute")
def look_up_invitation(
    request: Request, payload: InvitationToken, db: Session = Depends(get_db)
) -> InvitationSummary:
    """Who the link is for. The link itself is the proof, so no sign-in is needed."""
    invitation = _open_invitation(db, payload.token)
    return InvitationSummary(
        email=invitation.email, full_name=invitation.full_name, company_name=_company_name(db)
    )


@router.post("/accept", response_model=Token, status_code=status.HTTP_201_CREATED)
@limiter.limit("10/minute")
def accept_invitation(
    request: Request, payload: InvitationAccept, response: Response, db: Session = Depends(get_db)
) -> Token:
    invitation = _open_invitation(db, payload.token, lock=True)
    registered = HTTPException(
        status_code=status.HTTP_409_CONFLICT, detail="There is already an account with this email address"
    )
    if db.scalar(select(User.id).where(func.lower(User.email) == invitation.email)) is not None:
        raise registered
    first_name, _, last_name = invitation.full_name.partition(" ")
    user = User(
        email=invitation.email,
        password_hash=hash_password(payload.password),
        first_name=first_name[:150],
        last_name=last_name[:150],
        full_name=invitation.full_name,
        role=invitation.role,
        is_active=True,
        is_admin=invitation.role == "admin",
        created_at=datetime.now(UTC),
    )
    db.add(user)
    db.delete(invitation)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise registered from None
    emit_realtime_event("auth.updated", {"entity": "user", "action": "create", "id": user.id})
    return _make_token_response(user, response, db)


@router.post("/{invitation_id}/resend", response_model=InvitationWithLink)
def resend_invitation(
    invitation_id: int,
    payload: InvitationResend,
    db: Session = Depends(get_db),
    _: User = Depends(require_admin),
) -> InvitationWithLink:
    """Make a new link that is valid from now, and email it if asked to. The old link stops working."""
    invitation = _get(db, invitation_id)
    token = _renew(invitation)
    saved = InvitationRead.model_validate(invitation)
    db.commit()
    emit_realtime_event("auth.updated", {"entity": "invitation", "action": "update", "id": invitation_id})
    return _answer(db, saved, token, payload.app_url, email=payload.send_email)


@router.delete("/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT)
def withdraw_invitation(
    invitation_id: int, db: Session = Depends(get_db), _: User = Depends(require_admin)
) -> None:
    db.delete(_get(db, invitation_id))
    db.commit()
    emit_realtime_event("auth.updated", {"entity": "invitation", "action": "delete", "id": invitation_id})
