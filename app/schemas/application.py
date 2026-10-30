from pydantic import BaseModel, ConfigDict, Field, field_validator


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
