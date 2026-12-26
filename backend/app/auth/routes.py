"""Sign up, sign in, stay signed in, sign out, and profile."""

import uuid
from datetime import timedelta
from typing import Annotated, Self

from fastapi import APIRouter, Cookie, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, EmailStr, Field, SecretStr, model_validator

from app import audit
from app.api.dependencies import ClientIp, CurrentUser, SessionDep, SessionsDep, SettingsDep
from app.api.schemas import Name
from app.auth import service
from app.auth.tokens import ACCESS_TOKEN_LIFETIME, create_access_token
from app.core.config import Settings
from app.core.errors import AppError
from app.core.rate_limit import Limit, hit, reset

router = APIRouter(prefix="/auth", tags=["auth"])

REFRESH_COOKIE = "qg_refresh"
_COOKIE_PATH = "/api/v1/auth"

_REGISTER_IP = Limit("register-ip", 10, timedelta(hours=1))
# Email plus address, so a stranger cannot easily lock someone else out.
_LOGIN_PAIR = Limit("login-pair", 10, timedelta(minutes=15))
_LOGIN_IP = Limit("login-ip", 50, timedelta(minutes=15))
_LOGIN_EMAIL = Limit("login-email", 100, timedelta(minutes=15))
_PASSWORD_CHANGE = Limit("password-change", 10, timedelta(minutes=15))

NewPassword = Annotated[SecretStr, Field(min_length=12, max_length=128)]
AnyPassword = Annotated[SecretStr, Field(min_length=1, max_length=128)]


class RegisterRequest(BaseModel):
    email: EmailStr
    password: NewPassword
    display_name: Name

    @model_validator(mode="after")
    def _password_is_not_the_email(self) -> Self:
        if self.password.get_secret_value().lower() == self.email.lower():
            raise ValueError("The password must not be the email")
        return self


class LoginRequest(BaseModel):
    email: EmailStr
    password: AnyPassword


class ProfileUpdate(BaseModel):
    display_name: Name


class PasswordChange(BaseModel):
    current_password: AnyPassword
    new_password: NewPassword


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    email: str
    display_name: str


class SessionResponse(BaseModel):
    access_token: str
    expires_in: int
    user: UserResponse


def _signed_in(
    response: Response, settings: Settings, user: object, refresh_token: str
) -> SessionResponse:
    response.set_cookie(
        REFRESH_COOKIE,
        refresh_token,
        max_age=int(service.SESSION_LIFETIME.total_seconds()),
        path=_COOKIE_PATH,
        httponly=True,  # page scripts cannot read it
        samesite="strict",  # other websites cannot send it
        secure=settings.app_env == "production",
    )
    response.headers["Cache-Control"] = "no-store"
    profile = UserResponse.model_validate(user)
    return SessionResponse(
        access_token=create_access_token(profile.id, settings),
        expires_in=int(ACCESS_TOKEN_LIFETIME.total_seconds()),
        user=profile,
    )


def _require_known_origin(request: Request, settings: SettingsDep) -> None:
    """The cookie alone is accepted here, so check which site is asking."""
    origin = request.headers.get("origin")
    if origin is not None and origin not in settings.cors_origins:
        raise AppError("forbidden_origin", "This website may not do that.", 403)


KnownOrigin = Depends(_require_known_origin)
RefreshCookie = Annotated[str | None, Cookie(alias=REFRESH_COOKIE, max_length=200)]


@router.post("/register", status_code=201)
async def register(
    body: RegisterRequest,
    response: Response,
    session: SessionDep,
    sessions: SessionsDep,
    settings: SettingsDep,
    ip: ClientIp,
) -> SessionResponse:
    await hit(sessions, _REGISTER_IP, ip)
    user, token = await service.register(
        session,
        settings,
        email=body.email,
        password=body.password.get_secret_value(),
        display_name=body.display_name,
        ip=ip,
    )
    return _signed_in(response, settings, user, token)


@router.post("/login")
async def login(
    body: LoginRequest,
    response: Response,
    session: SessionDep,
    sessions: SessionsDep,
    settings: SettingsDep,
    ip: ClientIp,
) -> SessionResponse:
    email = body.email.lower()
    await hit(sessions, _LOGIN_IP, ip)
    await hit(sessions, _LOGIN_PAIR, email, ip)
    await hit(sessions, _LOGIN_EMAIL, email)
    user, token = await service.login(
        session, email=email, password=body.password.get_secret_value(), ip=ip
    )
    await reset(sessions, _LOGIN_PAIR, email, ip)
    return _signed_in(response, settings, user, token)


@router.post("/refresh", dependencies=[KnownOrigin])
async def refresh(
    response: Response,
    session: SessionDep,
    settings: SettingsDep,
    ip: ClientIp,
    token: RefreshCookie = None,
) -> SessionResponse:
    if token is None:
        raise AppError("no_session", "You are not signed in.", 401)
    user, new_token = await service.refresh(session, token, ip)
    return _signed_in(response, settings, user, new_token)


@router.post("/logout", status_code=204, dependencies=[KnownOrigin])
async def logout(response: Response, session: SessionDep, token: RefreshCookie = None) -> None:
    if token is not None:
        await service.logout(session, token)
    response.delete_cookie(REFRESH_COOKIE, path=_COOKIE_PATH)


@router.get("/me")
async def me(user: CurrentUser) -> UserResponse:
    return UserResponse.model_validate(user)


@router.patch("/me")
async def update_profile(
    body: ProfileUpdate, user: CurrentUser, session: SessionDep
) -> UserResponse:
    user.display_name = body.display_name
    audit.record(session, "auth.profile_update", user_id=user.id)
    await session.commit()
    return UserResponse.model_validate(user)


@router.post("/change-password")
async def change_password(
    body: PasswordChange,
    response: Response,
    user: CurrentUser,
    session: SessionDep,
    sessions: SessionsDep,
    settings: SettingsDep,
    ip: ClientIp,
) -> SessionResponse:
    await hit(sessions, _PASSWORD_CHANGE, str(user.id))
    token = await service.change_password(
        session,
        user,
        current=body.current_password.get_secret_value(),
        new=body.new_password.get_secret_value(),
        ip=ip,
    )
    return _signed_in(response, settings, user, token)
