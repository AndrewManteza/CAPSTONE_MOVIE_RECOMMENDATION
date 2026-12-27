"""Daily free-question quota.

Each visitor gets `free_questions_per_day` questions per UTC day, and all visitors
together get `global_daily_limit`, which caps what the API can spend on Groq.
Counts live in Postgres so they survive restarts and are shared by every API
instance. A question is counted before it runs and refunded if the pipeline fails.
"""

from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Protocol

GLOBAL_ID = "__global__"

QUOTA_SQL = """
CREATE TABLE IF NOT EXISTS usage_quota (
    client_id  TEXT NOT NULL,
    day        DATE NOT NULL,
    used       INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (client_id, day)
);
"""

# Atomically add one, but only while under the limit. No row back = limit reached.
_CONSUME_SQL = """
INSERT INTO usage_quota (client_id, day, used) VALUES (%(id)s, %(day)s, 1)
ON CONFLICT (client_id, day) DO UPDATE SET used = usage_quota.used + 1
    WHERE usage_quota.used < %(limit)s
RETURNING used
"""
_REFUND_SQL = "UPDATE usage_quota SET used = greatest(used - 1, 0) WHERE client_id = %(id)s AND day = %(day)s"
_USED_SQL = "SELECT used FROM usage_quota WHERE client_id = %(id)s AND day = %(day)s"


@dataclass(frozen=True)
class Usage:
    limit: int
    used: int
    resets_at: datetime

    @property
    def remaining(self) -> int:
        return max(self.limit - self.used, 0)

    def as_dict(self) -> dict:
        return {
            "limit": self.limit,
            "used": self.used,
            "remaining": self.remaining,
            "resets_at": self.resets_at.isoformat().replace("+00:00", "Z"),
        }


@dataclass(frozen=True)
class Decision:
    allowed: bool
    usage: Usage
    reason: str = ""  # "quota_exceeded" (this visitor) or "service_busy" (global cap)


def today_utc(now: datetime | None = None) -> date:
    return (now or datetime.now(UTC)).date()


def next_reset(day: date) -> datetime:
    return datetime.combine(day + timedelta(days=1), time.min, tzinfo=UTC)


class QuotaStore(Protocol):
    def used(self, client_id: str, day: date) -> int: ...
    def try_consume(self, client_id: str, day: date, limit: int) -> int | None: ...
    def refund(self, client_id: str, day: date) -> None: ...


class MemoryQuotaStore:
    """In-process store for tests and single-instance local runs."""

    def __init__(self):
        self.counts: dict[tuple[str, date], int] = {}

    def used(self, client_id, day):
        return self.counts.get((client_id, day), 0)

    def try_consume(self, client_id, day, limit):
        n = self.used(client_id, day)
        if n >= limit:
            return None
        self.counts[(client_id, day)] = n + 1
        return n + 1

    def refund(self, client_id, day):
        key = (client_id, day)
        self.counts[key] = max(self.counts.get(key, 0) - 1, 0)


class PgQuotaStore:
    def __init__(self, conn_factory):
        self.conn_factory = conn_factory

    def used(self, client_id, day):
        with self.conn_factory() as conn:
            row = conn.execute(_USED_SQL, {"id": client_id, "day": day}).fetchone()
        return row[0] if row else 0

    def try_consume(self, client_id, day, limit):
        with self.conn_factory() as conn:
            row = conn.execute(_CONSUME_SQL, {"id": client_id, "day": day, "limit": limit}).fetchone()
            conn.commit()
        return row[0] if row else None

    def refund(self, client_id, day):
        with self.conn_factory() as conn:
            conn.execute(_REFUND_SQL, {"id": client_id, "day": day})
            conn.commit()


class Quota:
    def __init__(self, store: QuotaStore, per_client: int, global_limit: int, clock=None):
        self.store = store
        self.per_client = per_client
        self.global_limit = global_limit
        self.clock = clock or (lambda: datetime.now(UTC))

    def _usage(self, used: int, day: date) -> Usage:
        return Usage(limit=self.per_client, used=min(used, self.per_client), resets_at=next_reset(day))

    def check(self, client_id: str) -> Usage:
        day = today_utc(self.clock())
        return self._usage(self.store.used(client_id, day), day)

    def consume(self, client_id: str) -> Decision:
        day = today_utc(self.clock())
        used = self.store.try_consume(client_id, day, self.per_client)
        if used is None:
            return Decision(False, self._usage(self.per_client, day), "quota_exceeded")
        if self.global_limit > 0 and self.store.try_consume(GLOBAL_ID, day, self.global_limit) is None:
            self.store.refund(client_id, day)
            return Decision(False, self._usage(used - 1, day), "service_busy")
        return Decision(True, self._usage(used, day))

    def refund(self, client_id: str) -> Usage:
        day = today_utc(self.clock())
        self.store.refund(client_id, day)
        if self.global_limit > 0:
            self.store.refund(GLOBAL_ID, day)
        return self._usage(self.store.used(client_id, day), day)
