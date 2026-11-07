from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class BusinessBrief(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    industry: str = Field(min_length=1, max_length=500)
    product_and_support_problem: str = Field(min_length=1, max_length=1500)
    desired_outcome: str = Field(min_length=1, max_length=1000)


class BookingReservationCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    telegram_contact: str = Field(min_length=6, max_length=200)
    website_language: Literal["en", "ru"]
    slot_start: datetime
    brief: BusinessBrief
    application_id: int | None = None

    @field_validator("name", "telegram_contact")
    @classmethod
    def values_must_not_be_blank(cls, value: str) -> str:
        if not value:
            raise ValueError("Field must not be blank")
        return value

    @field_validator("slot_start")
    @classmethod
    def slot_must_be_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("slot_start must include a timezone offset")
        return value


class BookingReservationCreated(BaseModel):
    reservation_id: str
    confirmation_url: str
    expires_at: datetime
    status: Literal["reserved"] = "reserved"


class ChatBookingCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    slot_start: datetime
    telegram_contact: str = Field(min_length=6, max_length=200)
    name: str | None = Field(default=None, min_length=1, max_length=120)
    industry: str | None = Field(default=None, min_length=1, max_length=500)
    problem: str | None = Field(default=None, min_length=1, max_length=1500)
    website_language: Literal["en", "ru"] = "ru"

    @field_validator("slot_start")
    @classmethod
    def slot_must_be_timezone_aware(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("slot_start must include a timezone offset")
        return value

    @field_validator("telegram_contact")
    @classmethod
    def telegram_contact_must_be_valid(cls, value: str) -> str:
        from app.schemas.application import TELEGRAM_PATTERN

        if not TELEGRAM_PATTERN.fullmatch(value):
            raise ValueError("Use a Telegram @username or https://t.me/username link")
        return value


class BookingReservationView(BaseModel):
    reservation_id: str
    name: str
    slot_start: datetime
    website_language: Literal["en", "ru"]
    brief: BusinessBrief
    status: Literal["reserved", "confirming"]
    expires_at: datetime


class AvailableConsultationSlots(BaseModel):
    slots: list[datetime]


class TelegramUpdate(BaseModel):
    update_id: int
    message: dict | None = None
    callback_query: dict | None = None
