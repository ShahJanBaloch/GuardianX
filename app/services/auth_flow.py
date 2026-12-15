import secrets
import threading
import time
from dataclasses import dataclass


@dataclass(frozen=True)
class Challenge:
    user_id: int
    request_id: str
    expires_at: float


class ChallengeStore:
    """Single-process, one-use challenges; run FastAPI with one worker."""

    def __init__(self, ttl_seconds: int):
        self.ttl_seconds = ttl_seconds
        self._items: dict[str, Challenge] = {}
        self._request_ids: dict[str, float] = {}
        self._reservations: set[str] = set()
        self._lock = threading.RLock()

    def reserve(self, request_id: str) -> bool:
        now = time.monotonic()
        with self._lock:
            self._purge(now)
            if request_id in self._request_ids:
                return False
            self._request_ids[request_id] = now + self.ttl_seconds
            self._reservations.add(request_id)
            return True

    def issue(self, user_id: int, request_id: str) -> str | None:
        now = time.monotonic()
        with self._lock:
            if not self.reserve(request_id):
                return None
            return self._bind_locked(user_id, request_id, now)

    def issue_reserved(self, user_id: int, request_id: str) -> str | None:
        now = time.monotonic()
        with self._lock:
            self._purge(now)
            if request_id not in self._reservations:
                return None
            return self._bind_locked(user_id, request_id, now)

    def _bind_locked(self, user_id: int, request_id: str, now: float) -> str:
        self._reservations.discard(request_id)
        challenge_id = secrets.token_urlsafe(32)
        self._items[challenge_id] = Challenge(user_id, request_id, now + self.ttl_seconds)
        return challenge_id

    def consume(self, challenge_id: str, request_id: str | None = None) -> int | None:
        now = time.monotonic()
        with self._lock:
            item = self._items.get(challenge_id)
            if not item or item.expires_at <= now:
                self._items.pop(challenge_id, None)
                return None
            if request_id is not None and item.request_id != request_id:
                return None
            self._items.pop(challenge_id, None)
            return item.user_id

    def clear(self) -> None:
        with self._lock:
            self._items.clear()
            self._request_ids.clear()
            self._reservations.clear()

    def _purge(self, now: float):
        self._items = {key: value for key, value in self._items.items() if value.expires_at > now}
        self._request_ids = {key: expiry for key, expiry in self._request_ids.items() if expiry > now}
        self._reservations.intersection_update(self._request_ids)
