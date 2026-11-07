import re
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


TELEGRAM_PATTERN = re.compile(r"(?:@[A-Za-z0-9_]{5,32}|https://t\.me/[A-Za-z0-9_]{5,32}/?)$")


class ApplicationCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    industry: str = Field(min_length=1, max_length=500)
    problem: str = Field(min_length=1, max_length=5000)
    consultation_at: datetime | None = None
    telegram_contact: str | None = Field(default=None, min_length=6, max_length=200)
    consultation_status: Literal["pending", "confirmed"] = "pending"
    website: str = Field(default="", max_length=200)

    @field_validator("name", "industry", "problem")
    @classmethod
    def required_values_must_not_be_blank(cls, value: str) -> str:
        if not value:
            raise ValueError("Field must not be blank")
        return value

    @field_validator("consultation_at")
    @classmethod
    def consultation_datetime_must_be_aware(cls, value: datetime | None) -> datetime | None:
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("consultation_at must include a timezone offset")
        return value

    @field_validator("telegram_contact")
    @classmethod
    def telegram_contact_is_valid(cls, value: str | None) -> str | None:
        if value is None:
            return None
        if not TELEGRAM_PATTERN.fullmatch(value):
            raise ValueError("Use a Telegram @username or https://t.me/username link")
        return value

    @field_validator("website")
    @classmethod
    def normalize_website(cls, value: str) -> str:
        return value.strip()


class ApplicationCreated(BaseModel):
    id: int
    message: str = "Заявка принята."
