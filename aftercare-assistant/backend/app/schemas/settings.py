"""Write-only credentials and safe settings status."""

from pydantic import Field, SecretStr, field_validator

from .base import RequestModel, ResponseModel


class OcrKeyRequest(RequestModel):
    api_key: SecretStr = Field(json_schema_extra={"writeOnly": True, "minLength": 8, "maxLength": 512})

    @field_validator("api_key")
    @classmethod
    def _valid_key(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value().strip()
        if not 8 <= len(raw) <= 512 or any(not 33 <= ord(char) <= 126 for char in raw):
            raise ValueError("API Key 必须为 8–512 位可见 ASCII 字符，不能包含空白或换行")
        return SecretStr(raw)


class OcrKeyStatus(ResponseModel):
    configured: bool
