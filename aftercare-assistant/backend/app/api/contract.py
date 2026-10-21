"""Route response declarations shared with the real error handlers."""

from app.schemas.common import ErrorEnvelope


def error_responses(*statuses: int) -> dict:
    responses = {status: {"model": ErrorEnvelope, "description": "统一错误信封"} for status in statuses}
    if 429 in responses:
        responses[429]["headers"] = {"Retry-After": {"schema": {"type": "integer", "minimum": 1}}}
    return responses
