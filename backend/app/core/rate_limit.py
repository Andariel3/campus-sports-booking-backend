"""Limitarea incercarilor esuate de login (IP-81 / TC-PEN-01).

Contorul e in memoria procesului: cu mai multe procese uvicorn fiecare are contorul lui,
deci limita efectiva este de cel mult WEB_CONCURRENCY ori mai mare. Pentru mai multe
servere contorul trebuie mutat intr-un depozit comun (Redis).
"""

import time
from collections import deque
from threading import Lock

MAX_FAILURES = 5
WINDOW_SECONDS = 15 * 60


class LoginLimiter:
    def __init__(self, max_failures: int = MAX_FAILURES, window: int = WINDOW_SECONDS) -> None:
        self.max_failures = max_failures
        self.window = window
        self._failures: dict[str, deque[float]] = {}
        self._lock = Lock()

    def _recent(self, key: str, now: float) -> deque[float]:
        attempts = self._failures.setdefault(key, deque())
        while attempts and attempts[0] <= now - self.window:
            attempts.popleft()
        return attempts

    def retry_after(self, key: str) -> int:
        """Cate secunde mai trebuie asteptat; 0 daca se poate incerca."""
        now = time.monotonic()
        with self._lock:
            attempts = self._recent(key, now)
            if len(attempts) < self.max_failures:
                return 0
            return max(1, int(attempts[0] + self.window - now) + 1)

    def failed(self, key: str) -> None:
        now = time.monotonic()
        with self._lock:
            self._recent(key, now).append(now)

    def reset(self, key: str | None = None) -> None:
        with self._lock:
            if key is None:
                self._failures.clear()
            else:
                self._failures.pop(key, None)


login_limiter = LoginLimiter()
