import math
import sys
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable, Deque, Dict, Hashable, Optional, Union
from app.core.config import settings
from app.core.limits import (
    IDENTITY_CLAIM_WINDOW_SECONDS,
    LOGIN_ACCOUNT_TOTAL_MULTIPLIER,
    MAX_EMAIL_CHANGES_PER_USER,
    MAX_EMAILS_PER_RECIPIENT,
    MAX_REGISTRATION_ATTEMPTS_PER_EMAIL,
    MAX_REGISTRATIONS_PER_ADDRESS,
    MAX_TRACKED_ADDRESSES,
    MAX_TRACKED_LOGIN_ACCOUNTS,
)
@dataclass
class _FailureRecord:
    failures: Deque[float] = field(default_factory=deque)
    locked_until: float = 0.0
    live_until: float = 0.0
class FailureTracker:
    def __init__(self, max_failures: int, window_seconds: int, lockout_seconds: int, max_keys: int):
        self.max_failures = max_failures
        self.window_seconds = window_seconds
        self.lockout_seconds = lockout_seconds
        self.max_keys = max_keys
        self._records: Dict[Hashable, _FailureRecord] = {}
    def retry_after(self, key: Hashable, now: float) -> float:
        record = self._records.get(key)
        if record is None or record.locked_until <= now:
            return 0.0
        return record.locked_until - now
    def _has_room(self, now: float) -> bool:
        if len(self._records) >= self.max_keys:
            for key in [key for key, record in self._records.items() if record.live_until <= now]:
                del self._records[key]
        return len(self._records) < self.max_keys
    def record_failure(self, key: Hashable, now: float) -> bool:
        record = self._records.get(key)
        if record is None:
            if not self._has_room(now):
                return False
            record = self._records[key] = _FailureRecord()
        cutoff = now - self.window_seconds
        while record.failures and record.failures[0] <= cutoff:
            record.failures.popleft()
        record.failures.append(now)
        record.live_until = max(record.live_until, now + self.window_seconds)
        if len(record.failures) >= self.max_failures:
            record.failures.clear()
            record.locked_until = now + self.lockout_seconds
            record.live_until = max(record.live_until, record.locked_until)
            return True
        return False
    def try_take(self, key: Hashable, now: float) -> bool:
        if self.retry_after(key, now):
            return False
        self.record_failure(key, now)
        return key in self._records
    def clear(self, key: Hashable) -> None:
        self._records.pop(key, None)
Account = Union[int, str]
class _AccountFailures:
    def __init__(self, max_failures: int, window_seconds: int, lockout_seconds: int, max_accounts: int):
        self.pairs = FailureTracker(max_failures, window_seconds, lockout_seconds, MAX_TRACKED_LOGIN_ACCOUNTS)
        self.totals = FailureTracker(
            max_failures * LOGIN_ACCOUNT_TOTAL_MULTIPLIER, window_seconds, lockout_seconds, max_accounts
        )
class LoginThrottle:
    def __init__(
        self,
        max_failures_per_account: int,
        max_failures_per_address: int,
        window_seconds: int,
        lockout_seconds: int,
        clock: Callable[[], float],
    ):
        self._known = _AccountFailures(max_failures_per_account, window_seconds, lockout_seconds, sys.maxsize)
        self._unknown = _AccountFailures(
            max_failures_per_account, window_seconds, lockout_seconds, MAX_TRACKED_LOGIN_ACCOUNTS
        )
        self._addresses = FailureTracker(max_failures_per_address, window_seconds, lockout_seconds, MAX_TRACKED_ADDRESSES)
        self._clock = clock
        self._lock = threading.Lock()
    def _failures_of(self, account: Account) -> _AccountFailures:
        return self._known if isinstance(account, int) else self._unknown
    def retry_after(self, account: Account, address: Optional[str]) -> int:
        now = self._clock()
        failures = self._failures_of(account)
        with self._lock:
            wait = max(failures.pairs.retry_after((account, address), now), failures.totals.retry_after(account, now))
            if address is not None:
                wait = max(wait, self._addresses.retry_after(address, now))
        return math.ceil(wait)
    def record_failure(self, account: Account, address: Optional[str]) -> bool:
        now = self._clock()
        failures = self._failures_of(account)
        with self._lock:
            locked = failures.pairs.record_failure((account, address), now)
            locked = failures.totals.record_failure(account, now) or locked
            if address is not None:
                locked = self._addresses.record_failure(address, now) or locked
        return locked
    def record_success(self, account: Account, address: Optional[str]) -> None:
        with self._lock:
            self._failures_of(account).pairs.clear((account, address))
login_throttle = LoginThrottle(
    max_failures_per_account=settings.LOGIN_MAX_FAILURES_PER_ACCOUNT,
    max_failures_per_address=settings.LOGIN_MAX_FAILURES_PER_ADDRESS,
    window_seconds=settings.LOGIN_FAILURE_WINDOW_SECONDS,
    lockout_seconds=settings.LOGIN_LOCKOUT_SECONDS,
    clock=time.monotonic,
)
def _hourly(max_attempts: int) -> FailureTracker:
    return FailureTracker(max_attempts, IDENTITY_CLAIM_WINDOW_SECONDS, IDENTITY_CLAIM_WINDOW_SECONDS, MAX_TRACKED_ADDRESSES)
registrations = _hourly(MAX_REGISTRATIONS_PER_ADDRESS)
registration_attempts = _hourly(MAX_REGISTRATION_ATTEMPTS_PER_EMAIL)
email_changes = _hourly(MAX_EMAIL_CHANGES_PER_USER)
email_recipients = _hourly(MAX_EMAILS_PER_RECIPIENT)