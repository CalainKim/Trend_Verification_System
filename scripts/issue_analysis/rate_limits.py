"""SQLite project-wide local operating limits, shared by processes and API keys.

No remote quota discovery. Reservations survive restarts, use Pacific calendar
days, and count attempts (including rejected/ambiguous sends) conservatively.
"""
from contextlib import contextmanager
from datetime import datetime, time as daytime, timedelta
from pathlib import Path
import sqlite3
import time
import uuid
from zoneinfo import ZoneInfo


class ProviderStop(RuntimeError):
    def __init__(self, code, *, status_code=None, billing_status='not_sent', retry_at=None):
        super().__init__(code)
        self.code = code
        self.status_code = status_code
        self.billing_status = billing_status
        self.retry_at = retry_at


def day_bounds(timestamp):
    local = datetime.fromtimestamp(timestamp, ZoneInfo('America/Los_Angeles'))
    start = datetime.combine(local.date(), daytime(), local.tzinfo)
    return start.timestamp(), (start + timedelta(days=1)).timestamp()


class ProjectLimiter:
    def __init__(self, path, scope, limits, *, provider_scope=None, clock=time.time, sleep=time.sleep):
        self.path, self.scope, self.limits = Path(path), scope, dict(limits)
        # Local budgets stay project-wide. Provider model quotas must not block
        # an unrelated model. Legacy project-wide blocks remain conservative.
        self.provider_scope = provider_scope or scope
        self.clock, self.sleep = clock, sleep
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._db() as db:
            db.executescript('''
                CREATE TABLE IF NOT EXISTS quota_attempts(
                    id TEXT PRIMARY KEY, scope TEXT NOT NULL, started REAL NOT NULL,
                    input_tokens INTEGER NOT NULL, active_until REAL NOT NULL);
                CREATE INDEX IF NOT EXISTS quota_scope_time ON quota_attempts(scope,started);
                CREATE TABLE IF NOT EXISTS quota_blocks(
                    scope TEXT PRIMARY KEY, until REAL NOT NULL, reason TEXT NOT NULL);
            ''')

    @contextmanager
    def _db(self):
        db = sqlite3.connect(self.path, timeout=30)
        try:
            with db:
                yield db
        finally:
            db.close()

    def acquire(self, input_tokens, checkpoint):
        if input_tokens > self.limits['input_tpm']:
            raise ProviderStop('input_exceeds_local_tpm')
        while True:
            checkpoint(dict(stage='quota_check'))
            timestamp = self.clock()
            start, end = day_bounds(timestamp)
            reason, wait = None, 0
            with self._db() as db:
                db.execute('BEGIN IMMEDIATE')
                blocks = db.execute('SELECT until,reason FROM quota_blocks WHERE scope IN (?,?) AND until>?',
                    (self.scope,self.provider_scope,timestamp)).fetchall()
                for blocked in blocks:
                    if blocked[1] == 'daily_limit':
                        raise ProviderStop('daily_limit', retry_at=blocked[0])
                    reason, wait = 'provider_cooldown', max(wait,blocked[0] - timestamp)
                rows = db.execute('SELECT started,input_tokens,active_until FROM quota_attempts WHERE scope=? AND (started>=? OR active_until>?)',
                                  (self.scope, min(start, timestamp - 60), timestamp)).fetchall()
                if sum(t >= start for t, _, _ in rows) >= self.limits['rpd']:
                    raise ProviderStop('daily_limit', retry_at=end)
                minute = [(t, n) for t, n, _ in rows if t > timestamp - 60]
                if len(minute) >= self.limits['rpm'] or sum(n for _, n in minute) + input_tokens > self.limits['input_tpm']:
                    reason = reason or 'minute_limit'
                    wait = max(wait, min(t for t, _ in minute) + 60 - timestamp)
                active = [until for _, _, until in rows if until > timestamp]
                if len(active) >= self.limits['concurrency']:
                    reason = reason or 'concurrency_limit'
                    wait = max(wait, min(1.0, min(active) - timestamp))
                if not reason:
                    token = uuid.uuid4().hex
                    # SDK timeout is 120 s. Crash leases expire; the send reservation remains.
                    db.execute('INSERT INTO quota_attempts VALUES(?,?,?,?,?)',
                               (token, self.scope, timestamp, input_tokens, timestamp + 180))
                    return token
            self.wait(wait, checkpoint, reason)

    def wait(self, seconds, checkpoint, reason='retry_backoff'):
        started = self.clock()
        deadline = started + max(0, seconds)
        while self.clock() < deadline:
            checkpoint(dict(stage='waiting', reason=reason,
                            wait_seconds=round(deadline - self.clock(), 3), retry_at=deadline,
                            waited_seconds=round(self.clock() - started, 3)))
            self.sleep(min(0.25, max(0, deadline - self.clock())))
        checkpoint(dict(stage='wait_finished', reason=reason, retry_at=deadline,
                        waited_seconds=round(self.clock() - started, 3)))

    def finish(self, token, input_tokens=None, *, sent=True):
        with self._db() as db:
            if not sent:
                db.execute('DELETE FROM quota_attempts WHERE id=?', (token,))
            elif type(input_tokens) is int and input_tokens >= 0:
                db.execute('UPDATE quota_attempts SET active_until=0,input_tokens=? WHERE id=?', (input_tokens, token))
            else:
                db.execute('UPDATE quota_attempts SET active_until=0 WHERE id=?', (token,))

    def block(self, until, reason):
        with self._db() as db:
            db.execute('''INSERT INTO quota_blocks VALUES(?,?,?) ON CONFLICT(scope) DO UPDATE
                          SET until=excluded.until,reason=excluded.reason WHERE excluded.until>quota_blocks.until''',
                       (self.provider_scope, until, reason))
