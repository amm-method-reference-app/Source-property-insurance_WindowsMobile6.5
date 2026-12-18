# -*- coding: utf-8 -*-
"""Passwords, sessions, lockout, permission checks, audit helper."""
from __future__ import print_function
import binascii
import datetime
import hashlib
import hmac
import os

from .db import now_iso, scalar
from .rules import AccessDenied, AuthRequired, ValidationError, Validators

ITERATIONS = 10000       # PBKDF2-HMAC-SHA1, the strongest everyday setting of the period; below current guidance (see KNOWN_LIMITATIONS)


def new_salt():
    return binascii.hexlify(os.urandom(16)).decode('ascii')


def hash_password(password, salt_hex, iterations=ITERATIONS):
    dk = hashlib.pbkdf2_hmac('sha1', password.encode('utf-8'), binascii.unhexlify(salt_hex), iterations, 32)
    return binascii.hexlify(dk).decode('ascii')


def verify_password(password, salt_hex, hash_hex, iterations):
    if not salt_hex or not hash_hex:
        return False
    return hmac.compare_digest(hash_password(password, salt_hex, iterations), hash_hex)


def audit(c, user_id, entity, entity_id, action, outcome='OK', detail=None):
    from .db import next_id
    c.execute('INSERT INTO pins_audit(audit_id,user_id,entity,entity_id,action,outcome,detail,at_ts) VALUES (?,?,?,?,?,?,?,?)',
              (next_id(c), user_id, entity, None if entity_id is None else str(entity_id), action, outcome, detail, now_iso()))


def cfg_int(c, key, default):
    v = scalar(c, 'SELECT cfg_value FROM pins_config WHERE cfg_key = ?', key)
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


class Session(object):
    def __init__(self, token, user_id, username, role):
        self.token, self.user_id, self.username, self.role = token, user_id, username, role

    def as_dict(self):
        return {'token': self.token, 'userId': self.user_id, 'username': self.username, 'role': self.role}


class AuthService(object):
    def __init__(self, db):
        self.db = db

    # --------------------------------------------------------------------------------------- login / logout
    def login(self, username, password):
        def work(c):
            maxfail = cfg_int(c, 'lockout.max.failures', 5)
            mins = cfg_int(c, 'lockout.minutes', 15)
            row = c.execute('SELECT * FROM pins_user WHERE username = ?', (username or '',)).fetchone()
            if row is None or row['active_flag'] != 'Y':
                raise AccessDenied('Login failed')
            now = datetime.datetime.utcnow()
            if row['locked_until'] and row['locked_until'] > now.strftime('%Y-%m-%dT%H:%M:%S'):
                raise AccessDenied('Login failed')        # same message: do not reveal the lock to a guesser
            ok = verify_password(password or '', row['pw_salt'], row['pw_hash'], row['pw_iterations'])
            if not ok:
                fails = row['failed_logins'] + 1
                locked = (now + datetime.timedelta(minutes=mins)).strftime('%Y-%m-%dT%H:%M:%S') if fails >= maxfail else None
                c.execute('UPDATE pins_user SET failed_logins = ?, locked_until = ? WHERE user_id = ?', (0 if locked else fails, locked, row['user_id']))
                audit(c, row['user_id'], 'USER', row['user_id'], 'LOGIN', 'DENIED', 'bad password' + (' - account locked' if locked else ''))
                c.execute('COMMIT')                       # keep the counter even though we raise below
                c.execute('BEGIN IMMEDIATE')
                raise AccessDenied('Login failed')
            c.execute('UPDATE pins_user SET failed_logins = 0, locked_until = NULL WHERE user_id = ?', (row['user_id'],))
            token = binascii.hexlify(os.urandom(24)).decode('ascii')
            c.execute('INSERT INTO pins_session(token,user_id,created_at,last_seen) VALUES (?,?,?,?)', (token, row['user_id'], now_iso(), now_iso()))
            audit(c, row['user_id'], 'USER', row['user_id'], 'LOGIN')
            return Session(token, row['user_id'], row['username'], row['role_code'])
        return self.db.in_tx(work)

    def logout(self, token):
        def work(c):
            c.execute('UPDATE pins_session SET ended_at = ? WHERE token = ? AND ended_at IS NULL', (now_iso(), token or ''))
        self.db.in_tx(work)

    # --------------------------------------------------------------------------------------- authorization
    def require(self, c, token, permission):
        """Validates the session (exists, not ended, not idle past the timeout, user active) and the permission. Returns (user_id, role)."""
        if not token:
            raise AuthRequired('Not signed in')
        timeout = cfg_int(c, 'session.timeout.minutes', 30)
        row = c.execute('SELECT s.user_id, s.last_seen, u.role_code FROM pins_session s JOIN pins_user u ON u.user_id = s.user_id '
                        'WHERE s.token = ? AND s.ended_at IS NULL AND u.active_flag = ?', (token, 'Y')).fetchone()
        if row is None:
            raise AuthRequired('Session expired or invalid')
        last = datetime.datetime.strptime(row['last_seen'], '%Y-%m-%dT%H:%M:%S')
        if datetime.datetime.utcnow() - last > datetime.timedelta(minutes=timeout):
            c.execute('UPDATE pins_session SET ended_at = ? WHERE token = ?', (now_iso(), token))
            raise AuthRequired('Session expired or invalid')
        if permission is not None and scalar(c, 'SELECT COUNT(*) FROM pins_permission WHERE role_code = ? AND permission = ?', row['role_code'], permission) == 0:
            raise AccessDenied('Role %s lacks permission %s' % (row['role_code'], permission))
        c.execute('UPDATE pins_session SET last_seen = ? WHERE token = ?', (now_iso(), token))
        return row['user_id'], row['role_code']

    def whoami(self, token):
        def work(c):
            uid, role = self.require(c, token, None)
            perms = [r[0] for r in c.execute('SELECT permission FROM pins_permission WHERE role_code = ? ORDER BY permission', (role,))]
            name = scalar(c, 'SELECT username FROM pins_user WHERE user_id = ?', uid)
            return {'userId': uid, 'username': name, 'role': role, 'permissions': perms}
        return self.db.in_tx(work)

    def search_limit(self, c):
        return cfg_int(c, 'search.max.rows', 200)

    # --------------------------------------------------------------------------------------- passwords
    def change_password(self, token, old_pw, new_pw):
        Validators.password_strength(new_pw)

        def work(c):
            uid, _ = self.require(c, token, None)
            r = c.execute('SELECT pw_salt, pw_hash, pw_iterations FROM pins_user WHERE user_id = ?', (uid,)).fetchone()
            if not verify_password(old_pw or '', r['pw_salt'], r['pw_hash'], r['pw_iterations']):
                raise ValidationError('Current password is incorrect')
            set_password(c, uid, new_pw)
            audit(c, uid, 'USER', uid, 'PASSWORD_CHANGE')
        self.db.in_tx(work)

    def reset_password(self, token, target_user, new_pw):
        Validators.password_strength(new_pw)

        def work(c):
            admin, _ = self.require(c, token, 'ADMIN')
            if scalar(c, 'SELECT COUNT(*) FROM pins_user WHERE user_id = ?', target_user) != 1:
                raise ValidationError('User not found')
            set_password(c, target_user, new_pw)
            audit(c, admin, 'USER', target_user, 'PASSWORD_RESET')
        self.db.in_tx(work)


def set_password(c, user_id, pw):
    salt = new_salt()
    c.execute('UPDATE pins_user SET pw_salt = ?, pw_hash = ?, pw_iterations = ?, failed_logins = 0, locked_until = NULL WHERE user_id = ?',
              (salt, hash_password(pw, salt, ITERATIONS), ITERATIONS, user_id))
