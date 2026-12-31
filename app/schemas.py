"""Request bodies. Anything not listed here is rejected."""

import datetime as dt
import re
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import AfterValidator, AwareDatetime, BaseModel, BeforeValidator, ConfigDict, EmailStr, Field, create_model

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


def _pattern(regex: str, message: str):
    def check(value: str) -> str:
        if value and not re.fullmatch(regex, value):
            raise ValueError(message)
        return value

    return AfterValidator(check)


def _no_repeats(value: list) -> list:
    return list(dict.fromkeys(value))


RegNo = Annotated[line(24, 4), _pattern(r"[A-Za-z0-9/-]+", "Use only letters, numbers, dashes and slashes.")]
Phone = Annotated[line(20), _pattern(r"\+?[0-9][0-9 ()-]{8,}", "Enter a full phone number, like 0300 1234567.")]
Agreed = Annotated[Literal[True], Field(description="The person ticked the consent box")]
Year = Literal["1st year", "2nd year", "3rd year", "4th year", "Postgraduate"]
ApplicationStatus = Literal["new", "interview", "accepted", "waitlist", "rejected"]


class ApplicationIn(Body):
    name: line(100, 2)
    email: Email
    reg_no: RegNo
    phone: Phone = ""
    department: line(80, 1)
    year: Year
    teams: Annotated[list[Team], Field(min_length=1, max_length=3), AfterValidator(_no_repeats)]
    skills: line(300) = ""
    why: prose(1200, 20)
    link: Url = ""
    consent: Agreed


class ApplicationLookup(Body):
    reference: Annotated[line(20, 4), AfterValidator(str.upper)]
    email: Email


class ApplicationPatch(Body):
    status: ApplicationStatus = None
    notes: prose(4000) = None


EventKind = Literal["Hackathon", "Workshop", "Talk", "Competition", "Meetup"]
RegistrationStatus = Literal["confirmed", "waitlisted", "cancelled"]


class AgendaItem(Body):
    time: line(40, 1)
    title: line(160, 1)


class Track(Body):
    name: line(80, 1)
    about: line(400) = ""


class Prize(Body):
    place: line(60, 1)
    reward: line(160, 1)


class Winner(Body):
    place: line(60, 1)
    team: line(100, 1)
    project: line(200) = ""
    url: Url = ""


class Teammate(Body):
    name: line(100, 2)
    reg_no: RegNo


class EventIn(Body):
    title: line(120, 3)
    kind: EventKind
    summary: line(240) = ""
    body: prose(12000) = ""
    venue: line(160) = ""
    starts_at: AwareDatetime
    ends_at: AwareDatetime
    capacity: Annotated[int, Field(ge=1, le=5000)] | None = None
    registration: bool = True
    closes_at: AwareDatetime | None = None
    agenda: Annotated[list[AgendaItem], Field(max_length=40)] = []
    recap: prose(12000) = ""
    team_min: Annotated[int, Field(ge=1, le=20)] = 1
    team_max: Annotated[int, Field(ge=1, le=20)] = 1
    tracks: Annotated[list[Track], Field(max_length=12)] = []
    prizes: Annotated[list[Prize], Field(max_length=12)] = []
    rules: prose(12000) = ""
    winners: Annotated[list[Winner], Field(max_length=20)] = []
    published: bool = False


class RegistrationIn(Body):
    name: line(100, 2)
    email: Email
    reg_no: RegNo
    phone: Phone = ""
    department: line(80, 1)
    team_name: line(60) = ""
    teammates: Annotated[list[Teammate], Field(max_length=19)] = []
    track: line(80) = ""
    needs_team: bool = False
    consent: Agreed


class RegistrationPatch(Body):
    status: RegistrationStatus


class MatchIn(Body):
    team_name: line(60, 2)
    registrations: Annotated[list[int], Field(min_length=2, max_length=20), AfterValidator(_no_repeats)]


class CheckIn(Body):
    code: line(300, 4)
    event_id: int | None = None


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


class ProjectIn(Body):
    title: line(100, 2)
    summary: line(400) = ""
    team: Team
    stage: Literal["idea", "building", "testing", "shipped"] = "idea"
    stack: Annotated[list[line(40, 1)], Field(max_length=12), AfterValidator(_no_repeats)] = []
    people: line(300) = ""
    repo_url: Url = ""
    demo_url: Url = ""
    sort: Annotated[int, Field(ge=-1000, le=1000)] = 0
    published: bool = True


class AnnouncementIn(Body):
    title: line(140, 2)
    body: prose(4000) = ""
    link_url: Url = ""
    link_label: line(60) = ""
    pinned: bool = False
    expires_at: AwareDatetime | None = None
    published: bool = True


class FaqIn(Body):
    question: line(200, 5)
    answer: prose(3000, 1)
    sort: Annotated[int, Field(ge=-1000, le=1000)] = 0


class MessageIn(Body):
    name: line(100, 2)
    email: Email
    topic: Literal["Question", "Sponsorship", "Collaboration", "Report a problem", "Something else"]
    body: prose(3000, 10)


class MessagePatch(Body):
    status: Literal["new", "done"]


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
EventPatch = patch_of(EventIn)
ProjectPatch = patch_of(ProjectIn)
AnnouncementPatch = patch_of(AnnouncementIn)
FaqPatch = patch_of(FaqIn)
