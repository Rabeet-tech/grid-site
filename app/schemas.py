"""Request bodies. Anything not listed here is rejected."""

import datetime as dt
import re
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, EmailStr, Field, create_model

Team = Literal["rnd", "software", "comms"]
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f\u202a-\u202e\u2066-\u2069]")


def _tidy(value):
    """Trim, and drop control and text-direction characters that can disguise what a string says."""
    return CONTROL.sub("", value).strip() if isinstance(value, str) else value


def _one_line(value):
    return re.sub(r"\s+", " ", _tidy(value)) if isinstance(value, str) else value


def _web_url(value: str) -> str:
    if not value:
        return value
    try:
        parts = urlsplit(value)
        ok = parts.scheme in {"http", "https"} and bool(parts.hostname) and not re.search(r"[\s<>\"'\\]", value)
    except ValueError:
        ok = False
    if not ok:
        raise ValueError("Enter a full link that starts with https://")
    return value


def line(max_length: int, min_length: int = 0):
    return Annotated[str, BeforeValidator(_one_line), Field(min_length=min_length, max_length=max_length)]


def prose(max_length: int, min_length: int = 0):
    return Annotated[str, BeforeValidator(_tidy), Field(min_length=min_length, max_length=max_length)]


Url = Annotated[str, BeforeValidator(_tidy), Field(max_length=400), AfterValidator(_web_url)]
Email = Annotated[EmailStr, BeforeValidator(_one_line), AfterValidator(str.lower), Field(max_length=200)]
OptionalEmail = Email | Literal[""]


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")


def patch_of(model: type[Body]) -> type[Body]:
    """The same fields, all optional. Sending null is still refused; leaving a field out keeps it."""
    fields = {name: (Annotated[f.annotation, *f.metadata] if f.metadata else f.annotation, None) for name, f in model.model_fields.items()}
    return create_model(f"{model.__name__}Patch", __base__=Body, **fields)


class ApplicationIn(Body):
    name: line(100, 2)
    email: Email
    department: line(80, 1)


class ApplicationPatch(Body):
    status: Literal["new", "accepted", "waitlist", "rejected"]


class Links(Body):
    github: Url = ""
    linkedin: Url = ""
    instagram: Url = ""


class MemberIn(Body):
    name: line(100, 1)
    team: Team
    role: line(80) = ""
    dept: line(120) = ""
    links: Links = Links()
    sort: Annotated[int, Field(ge=-1000, le=1000)] = 0


class LogIn(Body):
    date: dt.date
    kind: Literal["Hackathon", "Project", "Research", "Event"]
    title: line(160, 1)
    result_label: line(60) = ""
    result_url: Url = ""


class SettingsPatch(Body):
    applications_open: bool = None
    applications_label: line(80) = None
    handle: line(60) = None
    contact_email: OptionalEmail = None
    departments: Annotated[list[line(80, 1)], Field(min_length=1, max_length=40)] = None


Role = Literal["editor", "lead", "president"]


def _strong(value: str) -> str:
    if len(set(value)) < 6:
        raise ValueError("Use a less repetitive password.")
    return value


NewPassword = Annotated[str, Field(min_length=12, max_length=200), AfterValidator(_strong)]


class LoginIn(Body):
    email: Email
    password: Annotated[str, Field(min_length=1, max_length=200)]


class PasswordChange(Body):
    current: Annotated[str, Field(min_length=1, max_length=200)]
    new: NewPassword


class SetupIn(Body):
    token: Annotated[str, Field(min_length=1, max_length=200)]
    name: line(100, 2)
    email: Email
    password: NewPassword


class AccountIn(Body):
    name: line(100, 2)
    email: Email
    role: Role


class AccountPatch(Body):
    name: line(100, 2) = None
    role: Role = None
    active: bool = None


MemberPatch = patch_of(MemberIn)
LogPatch = patch_of(LogIn)
