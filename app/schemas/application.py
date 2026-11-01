import re

from pydantic import BaseModel, ConfigDict, Field, field_validator


EMAIL_PATTERN = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$")
TELEGRAM_USERNAME_PATTERN = re.compile(r"^@[A-Za-z0-9_]{5,32}$")
TELEGRAM_LINK_PATTERN = re.compile(r"^https://t\.me/[A-Za-z0-9_]{5,32}/?$")


class ApplicationCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="forbid")

    name: str = Field(min_length=1, max_length=120)
    company: str | None = Field(default=None, max_length=160)
    contact: str = Field(min_length=3, max_length=320)
    description: str | None = Field(default=None, max_length=5000)
    website: str = Field(default="", max_length=200)

    @field_validator("name", "contact")
    @classmethod
    def required_values_must_not_be_blank(cls, value: str) -> str:
        if not value:
            raise ValueError("Field must not be blank")
        return value

    @field_validator("contact")
    @classmethod
    def contact_must_be_email_or_telegram(cls, value: str) -> str:
        if not (
            EMAIL_PATTERN.fullmatch(value)
            or TELEGRAM_USERNAME_PATTERN.fullmatch(value)
            or TELEGRAM_LINK_PATTERN.fullmatch(value)
        ):
            raise ValueError(
                "Укажите email (name@example.com), Telegram-ник с @ "
                "(например, @username) или ссылку https://t.me/username"
            )
        return value

    @field_validator("company", "description")
    @classmethod
    def empty_optional_values_become_none(cls, value: str | None) -> str | None:
        return value or None

    @field_validator("website")
    @classmethod
    def empty_honeypot_is_normalized(cls, value: str) -> str:
        return value.strip()


class ApplicationCreated(BaseModel):
    id: int
    message: str = "Заявка принята. Мы свяжемся с вами по указанному контакту."
