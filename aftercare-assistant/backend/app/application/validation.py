"""Business field rules shared by all application entry points."""

from datetime import date

from app.core.clock import shanghai_today
from app.core import errors


def ensure_not_future_purchase(value: str | date | None) -> None:
    purchase_date = date.fromisoformat(value) if isinstance(value, str) else value
    if purchase_date is not None and purchase_date > shanghai_today():
        raise errors.validation_error("请修正表单错误", {"purchaseDate": "购买日期不能是未来日期"})
