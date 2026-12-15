from __future__ import annotations

import threading
import time
import uuid


class SecurityState:
    """Process-wide access gate for authentication failures and AI threats."""

    def __init__(self, lockout_seconds: float, threat_clear_seconds: float):
        self.lockout_seconds = lockout_seconds
        self.threat_clear_seconds = threat_clear_seconds
        self.decision_lock = threading.RLock()
        self._lock = self.decision_lock
        self.consecutive_failures = 0
        self.lockout_until = 0.0
        self.threat_active = False
        self.threat_last_seen = 0.0
        self.threat_id: str | None = None

    def _expire_lockout_locked(self, now: float) -> None:
        if self.lockout_until and now >= self.lockout_until:
            self.lockout_until = 0.0
            self.consecutive_failures = 0

    def access_blocked(self, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        with self._lock:
            self._expire_lockout_locked(now)
            return self.threat_active or self.lockout_until > now

    def register_failure(self, threshold: int, now: float | None = None) -> bool:
        now = time.monotonic() if now is None else now
        with self._lock:
            self._expire_lockout_locked(now)
            self.consecutive_failures += 1
            if self.consecutive_failures < threshold or self.lockout_until > now:
                return False
            self.lockout_until = now + self.lockout_seconds
            return True

    def reset_failures(self) -> None:
        with self._lock:
            self.consecutive_failures = 0
            self.lockout_until = 0.0

    def report_threat(self, now: float | None = None) -> tuple[bool, str]:
        now = time.monotonic() if now is None else now
        with self._lock:
            transitioned = not self.threat_active
            if transitioned:
                self.threat_active = True
                self.threat_id = uuid.uuid4().hex
            self.threat_last_seen = now
            return transitioned, self.threat_id or uuid.uuid4().hex

    def refresh_threat(self, now: float | None = None) -> str | None:
        now = time.monotonic() if now is None else now
        with self._lock:
            if not self.threat_active or now - self.threat_last_seen < self.threat_clear_seconds:
                return None
            cleared = self.threat_id
            self.threat_active = False
            self.threat_id = None
            self.threat_last_seen = 0.0
            return cleared

    def snapshot(self, now: float | None = None) -> dict:
        now = time.monotonic() if now is None else now
        with self._lock:
            self._expire_lockout_locked(now)
            return {
                "access_blocked": self.threat_active or self.lockout_until > now,
                "consecutive_failures": self.consecutive_failures,
                "lockout_remaining_seconds": round(max(0.0, self.lockout_until - now), 3),
                "threat_active": self.threat_active,
                "threat_id": self.threat_id,
            }
