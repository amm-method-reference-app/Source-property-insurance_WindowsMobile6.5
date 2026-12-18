# -*- coding: utf-8 -*-
"""Loopback-only JSON API plus static file server for the Backbone UI.

  POST /api/login                      {"username":..,"password":..}            -> session
  POST /api/logout                     (X-Pins-Token header)
  GET  /api/routes                     list of '<group>/<method>' operations
  POST /api/<group>/<method>           JSON object of keyword arguments         (X-Pins-Token header)
  POST /api/documents/upload           {"policy_id":..,"file_name":..,"content_type":..,"data_b64":..}
  GET  /download?doc=ID&token=T        document bytes (the token travels in the URL: see KNOWN_LIMITATIONS)
  GET  /report?name=POLICIES&status=S&token=T   CSV
  GET  /<anything else>                static files from web/
"""
from __future__ import print_function
import base64
import binascii
import json
import mimetypes
import os
import sys
import threading
import time

try:                                    # Python 3
    from http.server import BaseHTTPRequestHandler, HTTPServer
    from urllib.parse import urlparse, parse_qs
except ImportError:                     # Python 2.7
    from BaseHTTPServer import BaseHTTPRequestHandler, HTTPServer
    from urlparse import urlparse, parse_qs

from .app import App, default_db_path
from .rules import AccessDenied, NotFound, PinsError, ValidationError

MAX_BODY = 2 * 1024 * 1024
WEB_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), '..', '..', 'web'))


def jdump(obj):
    return json.dumps(obj, sort_keys=True).encode('utf-8')


class Handler(BaseHTTPRequestHandler):
    server_version = 'PINS/2.2.1'
    app = None

    # ------------------------------------------------------------------ plumbing
    def log_message(self, fmt, *args):
        sys.stderr.write('%s %s\n' % (self.log_date_time_string(), fmt % args))

    def _send(self, status, body, ctype, extra=None):
        self.send_response(status)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status, obj):
        self._send(status, jdump(obj), 'application/json; charset=utf-8')

    def _fail(self, e):
        if isinstance(e, PinsError):
            self._json(e.status, {'ok': False, 'code': e.code, 'message': str(e)})
        else:
            sys.stderr.write('internal error: %r\n' % (e,))
            self._json(500, {'ok': False, 'code': 'internal', 'message': 'Unexpected server error. See the server log.'})

    def _token(self, query=None):
        t = self.headers.get('X-Pins-Token')
        if not t and query:
            t = (query.get('token') or [None])[0]
        return t

    def _body(self):
        n = int(self.headers.get('Content-Length') or 0)
        if n > MAX_BODY:
            raise ValidationError('Request body too large')
        raw = self.rfile.read(n) if n else b'{}'
        try:
            obj = json.loads(raw.decode('utf-8') or '{}')
        except ValueError:
            raise ValidationError('Request body is not valid JSON')
        if not isinstance(obj, dict):
            raise ValidationError('Request body must be a JSON object')
        return obj

    # ------------------------------------------------------------------ verbs
    def do_POST(self):
        try:
            p = urlparse(self.path).path
            if not p.startswith('/api/'):
                raise NotFound('No such resource')
            parts = p[5:].split('/')
            a = self.app
            body = self._body()
            if parts == ['login']:
                s = a.auth.login(body.get('username'), body.get('password'))
                return self._json(200, {'ok': True, 'data': s.as_dict()})
            if parts == ['logout']:
                a.auth.logout(self._token())
                return self._json(200, {'ok': True, 'data': None})
            if parts == ['documents', 'upload']:
                try:
                    data = base64.b64decode(body.get('data_b64') or '')
                except (TypeError, ValueError, binascii.Error):
                    raise ValidationError('File content is not valid base64')
                did = a.documents.upload(self._token(), body.get('policy_id'), body.get('file_name'), body.get('content_type'), data)
                return self._json(200, {'ok': True, 'data': did})
            if len(parts) != 2:
                raise NotFound('No such operation')
            data = a.call(parts[0], parts[1], self._token(), body)
            self._json(200, {'ok': True, 'data': data})
        except Exception as e:
            self._fail(e)

    def do_GET(self):
        try:
            u = urlparse(self.path)
            q = parse_qs(u.query)
            if u.path == '/api/routes':
                return self._json(200, {'ok': True, 'data': self.app.routes()})
            if u.path == '/download':
                name, ctype, data = self.app.documents.download(self._token(q), int((q.get('doc') or ['0'])[0]))
                if ctype not in ('text/plain', 'application/pdf'):
                    ctype = 'application/octet-stream'
                return self._send(200, data, ctype, {'Content-Disposition': 'attachment; filename="%s"' % name.replace('"', '')})
            if u.path == '/report':
                text = self.app.reports.csv(self._token(q), (q.get('name') or [''])[0], (q.get('status') or [None])[0])
                return self._send(200, text.encode('utf-8'), 'text/csv; charset=utf-8', {'Content-Disposition': 'attachment; filename="report.csv"'})
            self._static(u.path)
        except ValueError:
            self._fail(ValidationError('Bad request'))
        except Exception as e:
            self._fail(e)

    def _static(self, path):
        rel = path.lstrip('/') or 'index.html'
        full = os.path.abspath(os.path.join(WEB_ROOT, rel))
        if not (full == WEB_ROOT or full.startswith(WEB_ROOT + os.sep)) or not os.path.isfile(full):
            raise NotFound('No such resource')
        ctype = mimetypes.guess_type(full)[0] or 'application/octet-stream'
        if full.endswith('.js'):
            ctype = 'application/javascript'
        if ctype.startswith('text/') or ctype == 'application/javascript':
            ctype += '; charset=utf-8'
        with open(full, 'rb') as f:
            self._send(200, f.read(), ctype)


def scheduler(app, batch_user, batch_password, interval_s):
    """Optional nightly-style job loop. Runs as a normal user so permission checks and audit still apply."""
    def loop():
        while True:
            time.sleep(interval_s)
            try:
                tok = app.auth.login(batch_user, batch_password).token
                for j in ('EXPIRE_POLICIES', 'MARK_OVERDUE', 'RENEWAL_QUOTES', 'FRAUD_SCAN', 'RESERVE_SWEEP', 'LEDGER_CHECK'):
                    app.jobs.run(tok, j)
                app.auth.logout(tok)
            except Exception as e:
                sys.stderr.write('scheduler failure: %r\n' % (e,))
    t = threading.Thread(target=loop)
    t.daemon = True
    t.start()


try:
    from socketserver import ThreadingMixIn         # Python 3
except ImportError:
    from SocketServer import ThreadingMixIn         # Python 2.7


class PinsHttpServer(ThreadingMixIn, HTTPServer):
    """A browser opens several connections at once for scripts and styles; each request gets a thread and its own SQLite connection."""
    daemon_threads = True
    request_queue_size = 32


def make_server(app, port=8085):
    """Always binds to loopback; there is deliberately no host option."""
    Handler.app = app
    return PinsHttpServer(('127.0.0.1', port), Handler)


def main(argv=None):
    app = App(default_db_path())
    port = int(os.environ.get('PINS_PORT', '8085'))
    bu, bp = os.environ.get('PINS_BATCH_USER'), os.environ.get('PINS_BATCH_PASSWORD')
    if bu and bp:
        scheduler(app, bu, bp, int(os.environ.get('PINS_JOB_INTERVAL_SECONDS', '3600')))
    srv = make_server(app, port)
    print('PINS listening on http://127.0.0.1:%d/ (loopback only). Ctrl+C to stop.' % port)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()


if __name__ == '__main__':
    main()
