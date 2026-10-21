"""Database availability use case shared by transport entry points."""

from app.core.errors import ApiError
from app.repositories.database import Database


class HealthService:
    def __init__(self, db: Database) -> None:
        self._db = db

    def check(self) -> None:
        if not self._db.ping():
            raise ApiError(code="SERVICE_UNAVAILABLE", http_status=503, message="数据库不可用")
