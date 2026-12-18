# -*- coding: utf-8 -*-
"""Administration, documents, reports, jobs, audit search, dashboard."""
from __future__ import print_function
import datetime
import sqlite3

from .auth import audit, cfg_int, set_password
from .db import next_id, now_iso, scalar, today
from .rules import (AccessDenied, FinanceRules, Money, NotFound, ValidationError, Validators, as_cents, parse_date)
from .services_core import LedgerService, Service


class AdminService(Service):
    def users(self, token):
        return self.rd(token, 'ADMIN', lambda c, uid, role: self.rows(c, 'SELECT user_id, username, role_code, active_flag, failed_logins FROM pins_user ORDER BY user_id'))

    def role_permissions(self, token):
        return self.rd(token, 'ADMIN', lambda c, uid, role: self.rows(c, 'SELECT role_code, permission FROM pins_permission ORDER BY role_code, permission'))

    def create_user(self, token, username, role_code):
        u = Validators.username(username)

        def fn(c, uid, role):
            if scalar(c, 'SELECT COUNT(*) FROM pins_role WHERE role_code = ?', role_code) != 1:
                raise ValidationError('Unknown role %s' % role_code)
            if scalar(c, 'SELECT COUNT(*) FROM pins_user WHERE username = ?', u):
                raise ValidationError('User name already exists')
            nid = next_id(c)
            c.execute('INSERT INTO pins_user(user_id,username,role_code) VALUES (?,?,?)', (nid, u, role_code))
            audit(c, uid, 'USER', nid, 'CREATE', 'OK', '%s as %s' % (u, role_code))
            return nid
        return self.tx(token, 'ADMIN', fn)

    def set_user_active(self, token, user_id, active):
        def fn(c, uid, role):
            if uid == user_id and not active:
                raise ValidationError('You cannot deactivate your own account')
            if c.execute('UPDATE pins_user SET active_flag = ? WHERE user_id = ?', ('Y' if active else 'N', user_id)).rowcount != 1:
                raise NotFound('User not found')
            audit(c, uid, 'USER', user_id, 'ACTIVATE' if active else 'DEACTIVATE')
        return self.tx(token, 'ADMIN', fn)

    def config(self, token):
        return self.rd(token, 'ADMIN', lambda c, uid, role: self.rows(c, 'SELECT cfg_key, cfg_value FROM pins_config ORDER BY cfg_key'))

    def set_config(self, token, key, value):
        v = Validators.require_text(value, 'Value', 200)

        def fn(c, uid, role):
            if c.execute('UPDATE pins_config SET cfg_value = ? WHERE cfg_key = ?', (v, key)).rowcount != 1:
                raise ValidationError('Unknown configuration key %s' % key)
            audit(c, uid, 'CONFIG', key, 'UPDATE', 'OK', v)
        return self.tx(token, 'ADMIN', fn)

    # ------------------------------------------------------------------ moratoria and letters
    def moratoria(self, token):
        return self.rd(token, 'UW_ADMIN', lambda c, uid, role: self.rows(c, 'SELECT moratorium_id, region_code, start_date, end_date, reason FROM pins_moratorium ORDER BY moratorium_id'))

    def add_moratorium(self, token, region, start, end, reason):
        rg = Validators.require_text(region, 'Region', 4)
        s, e = parse_date(start, 'Start date'), parse_date(end, 'End date')
        if e < s:
            raise ValidationError('End date cannot be before the start date')
        why = Validators.require_text(reason, 'Reason', 200)

        def fn(c, uid, role):
            mid = next_id(c)
            c.execute('INSERT INTO pins_moratorium(moratorium_id,region_code,start_date,end_date,reason) VALUES (?,?,?,?,?)', (mid, rg, s.isoformat(), e.isoformat(), why))
            audit(c, uid, 'MORATORIUM', mid, 'CREATE', 'OK', rg)
            return mid
        return self.tx(token, 'UW_ADMIN', fn)

    def generate_letter(self, token, policy_id, template_code):
        def fn(c, uid, role):
            t = c.execute('SELECT body FROM pins_template WHERE template_code = ?', (template_code,)).fetchone()
            if t is None:
                raise ValidationError('Unknown template %s' % template_code)
            p = c.execute('SELECT p.policy_no, p.premium, u.full_name FROM pins_policy p JOIN pins_customer u ON u.customer_id = p.customer_id WHERE p.policy_id = ?', (policy_id,)).fetchone()
            if p is None:
                raise NotFound('Policy not found')
            text = FinanceRules.render(t['body'], {'customer': p['full_name'], 'policy_no': p['policy_no'], 'premium': Money.format(p['premium'])})
            cid = next_id(c)
            c.execute('INSERT INTO pins_correspondence(corr_id,policy_id,template_code,rendered,created_at) VALUES (?,?,?,?,?)', (cid, policy_id, template_code, text, now_iso()))
            audit(c, uid, 'LETTER', cid, 'GENERATE', 'OK', template_code)
            return cid
        return self.tx(token, 'POLICY_QUOTE', fn)

    # ------------------------------------------------------------------ tasks, notifications, dashboard
    def open_tasks(self, token):
        return self.rd(token, 'CUSTOMER_READ', lambda c, uid, role: self.rows(c, "SELECT task_id, title, related_policy, due_date FROM pins_task WHERE done_flag = 'N' ORDER BY due_date, task_id LIMIT 200"))

    def complete_task(self, token, task_id):
        def fn(c, uid, role):
            if c.execute("UPDATE pins_task SET done_flag = 'Y' WHERE task_id = ? AND done_flag = 'N'", (task_id,)).rowcount != 1:
                raise NotFound('Task not found or already done')
            audit(c, uid, 'TASK', task_id, 'COMPLETE')
        return self.tx(token, 'CUSTOMER_READ', fn)

    def my_notifications(self, token):
        return self.rd(token, 'CUSTOMER_READ', lambda c, uid, role: self.rows(c, 'SELECT notif_id, message, read_flag, created_at FROM pins_notification WHERE user_id = ? ORDER BY notif_id DESC LIMIT 50', (uid,)))

    def mark_read(self, token, notif_id):
        def fn(c, uid, role):
            if c.execute("UPDATE pins_notification SET read_flag = 'Y' WHERE notif_id = ? AND user_id = ?", (notif_id, uid)).rowcount != 1:
                raise NotFound('Notification not found')
        return self.tx(token, 'CUSTOMER_READ', fn)

    def dashboard(self, token):
        def fn(c, uid, role):
            q = lambda sql: scalar(c, sql)
            return {
                'customers': q('SELECT COUNT(*) FROM pins_customer'),
                'activePolicies': q("SELECT COUNT(*) FROM pins_policy WHERE status = 'ACTIVE'"),
                'referrals': q("SELECT COUNT(*) FROM pins_policy WHERE status = 'REFERRED'"),
                'openClaims': q("SELECT COUNT(*) FROM pins_claim WHERE status IN ('OPEN','INVESTIGATE')"),
                'overdueInvoices': q("SELECT COUNT(*) FROM pins_invoice WHERE status = 'OVERDUE'"),
                'openTasks': q("SELECT COUNT(*) FROM pins_task WHERE done_flag = 'N'"),
                'unreadNotifications': scalar(c, "SELECT COUNT(*) FROM pins_notification WHERE user_id = ? AND read_flag = 'N'", uid),
                'database': 'OK',
            }
        return self.rd(token, 'CUSTOMER_READ', fn)


class DocumentService(Service):
    MAX_BYTES = Validators.MAX_UPLOAD

    def upload(self, token, policy_id, file_name, content_type, data):
        name = Validators.safe_file_name(file_name)
        if not data or len(data) > self.MAX_BYTES:
            raise ValidationError('File must be 1 byte to 1 MB')
        if content_type not in Validators.CONTENT_TYPES:
            raise ValidationError('Only text/plain and application/pdf are accepted')

        def fn(c, uid, role):
            if scalar(c, 'SELECT COUNT(*) FROM pins_policy WHERE policy_id = ?', policy_id) != 1:
                raise NotFound('Policy not found')
            did = next_id(c)
            c.execute('INSERT INTO pins_document(doc_id,policy_id,file_name,content_type,content,uploaded_at) VALUES (?,?,?,?,?,?)', (did, policy_id, name, content_type, sqlite3.Binary(data), now_iso()))
            audit(c, uid, 'DOCUMENT', did, 'UPLOAD', 'OK', name)
            return did
        return self.tx(token, 'POLICY_QUOTE', fn)

    def describe(self, token, doc_id):
        return self.rd(token, 'CUSTOMER_READ', lambda c, uid, role: self.one(c, 'SELECT file_name, content_type FROM pins_document WHERE doc_id = ?', (doc_id,), 'Document'))

    def list(self, token, policy_id):
        return self.rd(token, 'CUSTOMER_READ', lambda c, uid, role: self.rows(c, 'SELECT doc_id, file_name, content_type, length(content) AS size FROM pins_document WHERE policy_id = ? ORDER BY doc_id', (policy_id,)))

    def download(self, token, doc_id):
        def fn(c, uid, role):
            r = c.execute('SELECT file_name, content_type, content FROM pins_document WHERE doc_id = ?', (doc_id,)).fetchone()
            if r is None:
                raise NotFound('Document not found')
            audit(c, uid, 'DOCUMENT', doc_id, 'VIEW')
            return r['file_name'], r['content_type'], bytes(r['content'])
        return self.tx(token, 'CUSTOMER_READ', fn)


class ReportService(Service):
    REPORTS = {
        'POLICIES': 'SELECT policy_no, status, sum_insured, premium, expiry_date AS expiry FROM pins_policy WHERE (? IS NULL OR status = ?) ORDER BY policy_id',
        'CLAIMS': 'SELECT claim_no, status, reserve_amt, paid_amt, fraud_flag FROM pins_claim WHERE (? IS NULL OR status = ?) ORDER BY claim_id',
        'BILLING': 'SELECT invoice_id, policy_id, amount_due, amount_paid, status FROM pins_invoice WHERE (? IS NULL OR status = ?) ORDER BY invoice_id',
        'JOBS': 'SELECT job_name, status, rows_affected, message FROM pins_job_run WHERE (? IS NULL OR status = ?) ORDER BY run_id',
    }

    def csv(self, token, report, status=None):
        sql = self.REPORTS.get(report)
        if sql is None:
            raise ValidationError('Unknown report %s' % report)
        s = (status or '').strip() or None

        def fn(c, uid, role):
            cur = c.execute(sql, (s, s))
            cols = [d[0] for d in cur.description]
            out = ['# generated %s UTC, report %s, filter %s' % (now_iso(), report, s or 'none'), ','.join(Validators.csv_cell(x) for x in cols)]
            n = 0
            for r in cur:
                out.append(','.join(Validators.csv_cell(r[i]) for i in range(len(cols))))
                n += 1
            if n == 0:
                out.append('# no rows match the filter')
            audit(c, uid, 'REPORT', report, 'EXPORT', 'OK', '%d rows' % n)
            return '\r\n'.join(out) + '\r\n'
        return self.tx(token, 'REPORT', fn)


class AuditService(Service):
    def search(self, token, entity=None, outcome=None, limit=None):
        def fn(c, uid, role):
            mx = min(int(limit or 200), self.auth.search_limit(c))
            return self.rows(c, 'SELECT audit_id, entity, entity_id, action, outcome, detail, at_ts FROM pins_audit WHERE (? IS NULL OR entity = ?) AND (? IS NULL OR outcome = ?) ORDER BY audit_id DESC LIMIT ?',
                             (entity or None, entity or None, outcome or None, outcome or None, mx))
        return self.rd(token, 'AUDIT_VIEW', fn)


class JobService(Service):
    JOBS = ('EXPIRE_POLICIES', 'MARK_OVERDUE', 'RENEWAL_QUOTES', 'FRAUD_SCAN', 'RESERVE_SWEEP', 'LEDGER_CHECK')

    def run(self, token, job):
        if job not in self.JOBS:
            raise ValidationError('Unknown job %s' % job)
        # authorize first (own transaction); the job and its log row are a second transaction so a failed job still leaves a FAILED log row
        self.tx(token, 'JOB_RUN', lambda c, uid, role: audit(c, uid, 'JOB', job, 'START'))
        started = now_iso()

        def work(c):
            return self._execute(c, job)
        try:
            n = self.db.in_tx(work)
        except Exception as e:
            self._log(job, started, 'FAILED', 0, str(e)[:380])
            raise
        self._log(job, started, 'OK', n, None)
        return n

    def _log(self, job, started, status, rows, message):
        def w(c):
            c.execute('INSERT INTO pins_job_run(run_id,job_name,started_at,finished_at,status,rows_affected,message) VALUES (?,?,?,?,?,?,?)', (next_id(c), job, started, now_iso(), status, rows, message))
        self.db.in_tx(w)

    @staticmethod
    def _execute(c, job):
        t = today().isoformat()
        if job == 'EXPIRE_POLICIES':
            return c.execute("UPDATE pins_policy SET status = 'EXPIRED', version_no = version_no + 1 WHERE status = 'ACTIVE' AND expiry_date < ?", (t,)).rowcount
        if job == 'MARK_OVERDUE':
            return c.execute("UPDATE pins_invoice SET status = 'OVERDUE' WHERE status = 'OPEN' AND due_date < ?", (t,)).rowcount
        if job == 'RENEWAL_QUOTES':
            horizon = (today() + datetime.timedelta(days=45)).isoformat()
            n = 0
            for r in c.execute("SELECT policy_id, policy_no, expiry_date FROM pins_policy p WHERE status = 'ACTIVE' AND expiry_date BETWEEN ? AND ? AND NOT EXISTS "
                               "(SELECT 1 FROM pins_task k WHERE k.related_policy = p.policy_id AND k.title LIKE 'Renewal due%' AND k.done_flag = 'N')", (t, horizon)).fetchall():
                c.execute('INSERT INTO pins_task(task_id,title,related_policy,due_date) VALUES (?,?,?,?)', (next_id(c), 'Renewal due for ' + r['policy_no'], r['policy_id'], r['expiry_date']))
                n += 1
            return n
        if job == 'FRAUD_SCAN':
            return c.execute("UPDATE pins_claim SET fraud_flag = 'Y' WHERE fraud_flag = 'N' AND status <> 'CLOSED' AND (policy_id IN (SELECT policy_id FROM pins_claim GROUP BY policy_id HAVING COUNT(*) > 2) "
                             "OR paid_amt * 10 > (SELECT sum_insured FROM pins_policy p WHERE p.policy_id = pins_claim.policy_id) * 8)").rowcount
        if job == 'RESERVE_SWEEP':
            return c.execute("UPDATE pins_claim SET reserve_amt = 0 WHERE status IN ('CLOSED','DENIED') AND reserve_amt > 0").rowcount
        if job == 'LEDGER_CHECK':
            bad = LedgerService.unbalanced_journals(c)
            if bad > 0 or not LedgerService.totals_balanced(c):
                raise ValidationError('Ledger out of balance: %d unbalanced journals' % bad)
            return 0
        raise ValidationError('Unknown job ' + job)

    def history(self, token):
        return self.rd(token, 'JOB_RUN', lambda c, uid, role: self.rows(c, 'SELECT run_id, job_name, started_at, finished_at, status, rows_affected, message FROM pins_job_run ORDER BY run_id DESC LIMIT 100'))
