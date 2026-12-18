# -*- coding: utf-8 -*-
"""SQLite access: one transaction per service operation, ids from a counter table, failure audit on a second connection."""
from __future__ import print_function
import datetime
import os
import sqlite3
import threading

from .rules import PinsError, ValidationError, AccessDenied

DEMO_MARKER = 'PINS_DEMO_DATABASE_SYNTHETIC'


def now_iso():
    return datetime.datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%S')


def today():
    return datetime.date.today()


class Db(object):
    """Holds a path, not a connection: each operation opens its own connection (WAL not required; busy timeout handles contention)."""

    def __init__(self, path):
        if not path:
            raise ValueError('database path is required')
        self.path = path
        self._lock = threading.Lock()

    def connect(self):
        c = sqlite3.connect(self.path, timeout=15, isolation_level=None)   # we issue BEGIN/COMMIT ourselves
        c.row_factory = sqlite3.Row
        c.execute('PRAGMA foreign_keys = ON')
        return c

    def in_tx(self, work):
        """Runs work(conn) in one write transaction. Commit on success, rollback on any exception.
        A ValidationError or AccessDenied additionally leaves one audit row, written after the rollback on its own connection."""
        c = self.connect()
        try:
            c.execute('BEGIN IMMEDIATE')
            try:
                result = work(c)
                c.execute('COMMIT')
                return result
            except Exception as e:
                try:
                    c.execute('ROLLBACK')
                except sqlite3.Error:
                    pass
                self._audit_failure(e)
                raise
        finally:
            c.close()

    def read(self, work):
        c = self.connect()
        try:
            return work(c)
        finally:
            c.close()

    def _audit_failure(self, e):
        if not isinstance(e, PinsError):
            return
        if isinstance(e, AccessDenied):
            outcome = 'DENIED'
        elif isinstance(e, ValidationError):
            outcome = 'REJECTED'
        else:
            return
        a = None
        try:
            a = self.connect()
            a.execute('BEGIN IMMEDIATE')
            a.execute('INSERT INTO pins_audit(audit_id,user_id,entity,entity_id,action,outcome,detail,at_ts) VALUES (?,?,?,?,?,?,?,?)',
                      (next_id(a), None, 'REQUEST', None, outcome, outcome, str(e)[:300], now_iso()))
            a.execute('COMMIT')
        except sqlite3.Error:
            try:
                a.execute('ROLLBACK')
            except Exception:
                pass
        finally:
            if a is not None:
                a.close()


def next_id(c):
    c.execute("UPDATE pins_seq SET next_val = next_val + 1 WHERE name = 'main'")
    return c.execute("SELECT next_val - 1 FROM pins_seq WHERE name = 'main'").fetchone()[0]


def scalar(c, sql, *args):
    r = c.execute(sql, args).fetchone()
    return None if r is None else r[0]


def check_demo_database(path):
    """Used by every seed/reset/provision tool: the file must exist, carry the exact marker, and live on a local path."""
    if not os.path.isfile(path):
        raise ValidationError('Database file does not exist: %s' % path)
    if path.startswith('\\\\') or '://' in path:
        raise ValidationError('Refusing a network or URL database path')
    c = sqlite3.connect(path)
    try:
        try:
            n = c.execute('SELECT COUNT(*) FROM pins_marker WHERE title = ?', (DEMO_MARKER,)).fetchone()[0]
        except sqlite3.Error:
            n = 0
    finally:
        c.close()
    if n != 1:
        raise ValidationError('Refusing: the demo marker %s is missing' % DEMO_MARKER)
