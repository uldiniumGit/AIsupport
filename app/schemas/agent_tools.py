import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class AgentAvailability(BaseModel):
    timezone: str = "Europe/Moscow"
    slots: list[datetime]


class TelegramContactSubmission(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    telegram_contact: str = Field(min_length=6, max_length=200)

    @field_validator("telegram_contact")
    @classmethod
    def validate_telegram_contact(cls, value: str) -> str:
        if not re.fullmatch(r"(?:@[A-Za-z0-9_]{5,32}|https://t\.me/[A-Za-z0-9_]{5,32}/?)", value):
            raise ValueError("Use a Telegram @username or https://t.me/username link")
        return value


class ConsultationSlotSelection(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slot_start: datetime

    @field_validator("slot_start")
    @classmethod
    def slot_must_be_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("slot_start must include a timezone offset")
        return value


class ReserveSelectedSlot(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slot_start: datetime

    @field_validator("slot_start")
    @classmethod
    def slot_must_be_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("slot_start must include a timezone offset")
        return value


class AgentBookingData(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=120)
    industry: str | None = Field(default=None, min_length=1, max_length=500)
    problem: str | None = Field(default=None, min_length=1, max_length=1500)
    name_status: Literal["provided", "declined"] | None = None
    industry_status: Literal["provided", "declined"] | None = None
    problem_status: Literal["provided", "declined"] | None = None
    consultation_readiness: Literal["unknown", "accepted", "deferred"] = "unknown"
    telegram_contact: str | None = Field(default=None, min_length=6, max_length=200)
    website_language: Literal["en", "ru"] | None = None

    @model_validator(mode="after")
    def validate_field_statuses(self) -> "AgentBookingData":
        for field_name in ("name", "industry", "problem"):
            status = getattr(self, f"{field_name}_status")
            value = getattr(self, field_name)
            if status == "provided" and not value:
                raise ValueError(f"{field_name} must have a value when provided")
            if value and status not in {None, "provided"}:
                raise ValueError(f"{field_name} value conflicts with its status")
            if status == "declined" and value is not None:
                raise ValueError(f"{field_name} must not have a value when declined")
        return self

    @field_validator("name", "industry", "problem")
    @classmethod
    def fields_must_not_be_blank(cls, value: str | None) -> str | None:
        if value is not None and not value.strip():
            raise ValueError("Field must not be blank")
        return value

    def missing_fields(self) -> list[str]:
        return [
            key
            for key in (
                "name",
                "industry",
                "problem",
            )
            if getattr(self, f"{key}_status") != "declined" and not getattr(self, key)
        ]

    def to_complete_booking_data(self, slot_start: datetime) -> "AgentReservationFromData":
        if self.missing_fields():
            raise ValueError("All client booking data must be collected")
        return AgentReservationFromData.model_validate(
            self.model_dump() | {"desired_outcome": "Not collected", "slot_start": slot_start}
        )

    def to_booking_brief(self) -> dict[str, str]:
        if self.missing_fields():
            raise ValueError("All client booking data must be collected")
        return {
            "industry": self.industry,
            "problem": self.problem,
            "desired_outcome": "Not collected",
        }


class AgentReservationResponse(BaseModel):
    reservation_id: str
    confirmation_url: str
    expires_at: datetime
    status: Literal["awaiting_telegram_confirmation"] = "awaiting_telegram_confirmation"

    @field_validator("reservation_id")
    @classmethod
    def reservation_id_must_be_opaque(cls, value: str) -> str:
        if not re.fullmatch(r"[0-9a-f-]{36}", value):
            raise ValueError("reservation_id must be an opaque UUID")
        return value

    @field_validator("confirmation_url")
    @classmethod
    def confirmation_link_must_be_telegram(cls, value: str) -> str:
        if not re.fullmatch(r"https://t\.me/[A-Za-z0-9_]{5,32}/?\?start=[A-Za-z0-9_-]{1,64}", value):
            raise ValueError("Confirmation URL must point to Telegram")
        return value

    @field_validator("expires_at")
    @classmethod
    def expiry_must_be_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("expires_at must include a timezone")
        return value


class AgentReservationFromData(AgentBookingData):
    slot_start: datetime

    @field_validator("website_language")
    @classmethod
    def reservation_language_is_required(cls, value: str | None) -> str:
        if value is None:
            raise ValueError("website_language is required for reservation")
        return value

    @field_validator("slot_start")
    @classmethod
    def slot_must_be_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("slot_start must include a timezone offset")
        return value
