"""活动模块的 Pydantic 请求模式。"""
from typing import Literal, Optional
from pydantic import BaseModel, Field


class ClockSetIn(BaseModel):
    day: int = Field(ge=0, le=3650)
    minute: int = Field(ge=0, le=1439)


class ClockAdvanceIn(BaseModel):
    minutes: int = Field(ge=1, le=200_000)


class EventCreateIn(BaseModel):
    title: str = Field(min_length=1, max_length=256)
    approval_note: str = Field(min_length=2, max_length=1000)
    location: str = Field(min_length=1, max_length=256)
    eligibility_type: Literal["tag", "community", "open"] = "tag"
    eligibility_tag: Optional[str] = Field(default=None, max_length=64)
    eligibility_community_id: Optional[int] = None
    eligibility_text: str = Field(min_length=1, max_length=1000)
    commitment_mode: Literal["firm", "reconfirm"] = "reconfirm"
    seats: int = Field(default=6, ge=1, le=50)

    start_day: int = Field(ge=0, le=3650)
    start_minute: int = Field(ge=0, le=1439)
    checkin_deadline_day: int = Field(ge=0, le=3650)
    checkin_deadline_minute: int = Field(ge=0, le=1439)
    walkin_deadline_day: int = Field(ge=0, le=3650)
    walkin_deadline_minute: int = Field(ge=0, le=1439)
    reconfirm_deadline_day: Optional[int] = Field(default=None, ge=0, le=3650)
    reconfirm_deadline_minute: Optional[int] = Field(default=None, ge=0, le=1439)
    signup_deadline_day: Optional[int] = Field(default=None, ge=0, le=3650)
    signup_deadline_minute: Optional[int] = Field(default=None, ge=0, le=1439)
    checkin_open_day: Optional[int] = Field(default=None, ge=0, le=3650)
    checkin_open_minute: Optional[int] = Field(default=None, ge=0, le=1439)
    invite_ttl_minutes: int = Field(default=60, ge=1, le=10080)

    rules_text: str = Field(min_length=1, max_length=4000)


class RegisterIn(BaseModel):
    contact_phone: Optional[str] = Field(default=None, max_length=32)


class CancelRegistrationIn(BaseModel):
    reason: Optional[str] = Field(default=None, max_length=500)


class ReconfirmIn(BaseModel):
    note: Optional[str] = Field(default=None, max_length=500)


class StaffIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    reason: Optional[str] = Field(default=None, max_length=500)


class StaffRevokeIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    reason: str = Field(min_length=2, max_length=500)


class ExceptionIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    reason: str = Field(min_length=2, max_length=1000)


class EventChangeIn(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=256)
    location: Optional[str] = Field(default=None, min_length=1, max_length=256)
    rules_text: Optional[str] = Field(default=None, min_length=1, max_length=4000)
    approval_note: Optional[str] = Field(default=None, min_length=2, max_length=1000)
    invite_ttl_minutes: Optional[int] = Field(default=None, ge=1, le=10080)

    start_day: Optional[int] = Field(default=None, ge=0, le=3650)
    start_minute: Optional[int] = Field(default=None, ge=0, le=1439)
    checkin_deadline_day: Optional[int] = Field(default=None, ge=0, le=3650)
    checkin_deadline_minute: Optional[int] = Field(default=None, ge=0, le=1439)
    walkin_deadline_day: Optional[int] = Field(default=None, ge=0, le=3650)
    walkin_deadline_minute: Optional[int] = Field(default=None, ge=0, le=1439)
    reconfirm_deadline_day: Optional[int] = Field(default=None, ge=0, le=3650)
    reconfirm_deadline_minute: Optional[int] = Field(default=None, ge=0, le=1439)


class EventCancelIn(BaseModel):
    reason: str = Field(min_length=2, max_length=1000)


class CheckInIn(BaseModel):
    code: Optional[str] = Field(default=None, max_length=2000)
    registration_id: Optional[int] = None


class WalkInIn(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    contact_phone: Optional[str] = Field(default=None, max_length=32)
