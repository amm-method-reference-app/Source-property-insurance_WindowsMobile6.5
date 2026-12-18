# -*- coding: utf-8 -*-
"""Service base class, ledger, customers, policies. Every public method: permission check, validation, one transaction, audit."""
from __future__ import print_function
import datetime

from .auth import audit, cfg_int
from .db import next_id, now_iso, scalar, today
from .rules import (AccessDenied, FinanceRules, LedgerRules, Money, NotFound, PolicyStatus, Rating, ValidationError, Validators,
                    as_cents, parse_date, add_months)


class Service(object):
    def __init__(self, db, auth):
        self.db, self.auth = db, auth

    def tx(self, token, permission, fn):
        """Write operation: authorize, run fn(c, user_id, role) atomically."""
        def work(c):
            uid, role = self.auth.require(c, token, permission)
            return fn(c, uid, role)
        return self.db.in_tx(work)

    def rd(self, token, permission, fn):
        """Read operation. Still authorizes (and refreshes the session), so it runs in a write transaction too."""
        return self.tx(token, permission, fn)

    @staticmethod
    def rows(c, sql, args=()):
        return [dict((k, r[k]) for k in r.keys()) for r in c.execute(sql, args)]

    @staticmethod
    def one(c, sql, args=(), what='Record'):
        r = c.execute(sql, args).fetchone()
        if r is None:
            raise NotFound('%s not found' % what)
        return dict((k, r[k]) for k in r.keys())


# ============================================================================================ ledger
class LedgerService(Service):
    @staticmethod
    def post(c, ref_type, ref_id, memo, lines):
        """Posts one balanced journal inside the caller's transaction. lines: [(account, debit, credit), ...]"""
        LedgerRules.require_balanced(lines)
        journal = next_id(c)
        for account, debit, credit in lines:
            c.execute('INSERT INTO pins_ledger(entry_id,journal_id,account,debit,credit,ref_type,ref_id,memo,posted_at) VALUES (?,?,?,?,?,?,?,?,?)',
                      (next_id(c), journal, account, debit, credit, ref_type, ref_id, memo, now_iso()))
        return journal

    @staticmethod
    def unbalanced_journals(c):
        return scalar(c, 'SELECT COUNT(*) FROM (SELECT journal_id FROM pins_ledger GROUP BY journal_id HAVING SUM(debit) <> SUM(credit))')

    @staticmethod
    def totals_balanced(c):
        r = c.execute('SELECT COALESCE(SUM(debit),0), COALESCE(SUM(credit),0) FROM pins_ledger').fetchone()
        return r[0] == r[1]

    def trial_balance(self, token):
        def fn(c, uid, role):
            out = []
            for r in c.execute('SELECT account, SUM(debit) d, SUM(credit) cr FROM pins_ledger GROUP BY account ORDER BY account'):
                out.append({'account': r['account'], 'debit': r['d'], 'credit': r['cr'], 'balance': LedgerRules.natural_balance(r['account'], r['d'], r['cr'])})
            return {'accounts': out, 'unbalancedJournals': self.unbalanced_journals(c), 'balanced': self.totals_balanced(c)}
        return self.rd(token, 'LEDGER_VIEW', fn)

    def entries_for(self, token, ref_type, ref_id):
        def fn(c, uid, role):
            if not ref_type:
                raise ValidationError('Reference type is required')
            return self.rows(c, 'SELECT journal_id, account, debit, credit, memo FROM pins_ledger WHERE ref_type = ? AND ref_id = ? ORDER BY entry_id', (ref_type, int(ref_id)))
        return self.rd(token, 'LEDGER_VIEW', fn)


# ============================================================================================ customers
class CustomerService(Service):
    def search(self, token, text=None):
        def fn(c, uid, role):
            limit = self.auth.search_limit(c)
            t = (text or '').strip() or None
            return self.rows(c, 'SELECT customer_id, customer_ref, full_name, email, phone, dob FROM pins_customer '
                                'WHERE (? IS NULL OR upper(full_name) LIKE ? OR customer_ref = ?) ORDER BY customer_id LIMIT ?',
                             (t, None if t is None else '%' + t.upper().replace('%', '') + '%', t, limit))
        return self.rd(token, 'CUSTOMER_READ', fn)

    def get(self, token, customer_id):
        def fn(c, uid, role):
            cust = self.one(c, 'SELECT * FROM pins_customer WHERE customer_id = ?', (customer_id,), 'Customer')
            cust['properties'] = self.rows(c, 'SELECT * FROM pins_property WHERE customer_id = ? ORDER BY property_id', (customer_id,))
            cust['policies'] = self.rows(c, 'SELECT policy_id, policy_no, status, sum_insured, premium, expiry_date FROM pins_policy WHERE customer_id = ? ORDER BY policy_id', (customer_id,))
            return cust
        return self.rd(token, 'CUSTOMER_READ', fn)

    def create(self, token, name, email, phone, dob):
        n = Validators.require_text(name, 'Name', 80)
        em = Validators.optional_text(email, 'Email', 80)
        ph = Validators.optional_text(phone, 'Phone', 20)
        d = parse_date(dob, 'Date of birth')
        if d > today():
            raise ValidationError('Date of birth cannot be in the future')

        def fn(c, uid, role):
            if scalar(c, 'SELECT COUNT(*) FROM pins_customer WHERE upper(full_name) = upper(?) AND dob = ?', n, d.isoformat()):
                raise ValidationError('Possible duplicate customer (same name and date of birth)')
            cid = next_id(c)
            c.execute('INSERT INTO pins_customer(customer_id,customer_ref,full_name,email,phone,dob,created_at) VALUES (?,?,?,?,?,?,?)',
                      (cid, 'C%08d' % cid, n, em, ph, d.isoformat(), now_iso()))
            audit(c, uid, 'CUSTOMER', cid, 'CREATE')
            return cid
        return self.tx(token, 'CUSTOMER_WRITE', fn)

    def update(self, token, customer_id, email, phone):
        em = Validators.optional_text(email, 'Email', 80)
        ph = Validators.optional_text(phone, 'Phone', 20)

        def fn(c, uid, role):
            if c.execute('UPDATE pins_customer SET email = ?, phone = ? WHERE customer_id = ?', (em, ph, customer_id)).rowcount != 1:
                raise NotFound('Customer not found')
            audit(c, uid, 'CUSTOMER', customer_id, 'UPDATE')
        return self.tx(token, 'CUSTOMER_WRITE', fn)

    def add_property(self, token, customer_id, address, city, region, year_built, construction, replacement_value, flood_zone):
        a = Validators.require_text(address, 'Address', 120)
        ci = Validators.require_text(city, 'City', 60)
        rg = Validators.require_text(region, 'Region', 4)
        rv = as_cents(replacement_value, 'Replacement value')
        Money.require_positive(rv)
        Rating.construction_factor(construction)
        try:
            yb = int(year_built)
        except (TypeError, ValueError):
            raise ValidationError('Year built must be a number')
        if yb < 1700 or yb > today().year:
            raise ValidationError('Year built must be between 1700 and the current year')

        def fn(c, uid, role):
            if scalar(c, 'SELECT COUNT(*) FROM pins_customer WHERE customer_id = ?', customer_id) != 1:
                raise NotFound('Customer not found')
            pid = next_id(c)
            c.execute('INSERT INTO pins_property(property_id,customer_id,address_line,city,region_code,year_built,construction,replacement_value,flood_zone) VALUES (?,?,?,?,?,?,?,?,?)',
                      (pid, customer_id, a, ci, rg, yb, construction, rv, 'Y' if flood_zone else 'N'))
            audit(c, uid, 'PROPERTY', pid, 'CREATE')
            return pid
        return self.tx(token, 'CUSTOMER_WRITE', fn)


# ============================================================================================ policies
class PolicyService(Service):
    COLS = 'policy_id, policy_no, customer_id, property_id, status, sum_insured, deductible, premium, effective_date, expiry_date, version_no'

    @staticmethod
    def _event(c, policy_id, etype, detail):
        c.execute('INSERT INTO pins_policy_event(event_id,policy_id,event_type,detail,event_at) VALUES (?,?,?,?,?)', (next_id(c), policy_id, etype, detail, now_iso()))

    @staticmethod
    def _task(c, title, policy_id):
        c.execute('INSERT INTO pins_task(task_id,title,related_policy,due_date) VALUES (?,?,?,?)',
                  (next_id(c), title, policy_id, (today() + datetime.timedelta(days=3)).isoformat()))

    def _locked_status(self, c, policy_id):
        r = c.execute('SELECT status FROM pins_policy WHERE policy_id = ?', (policy_id,)).fetchone()
        if r is None:
            raise NotFound('Policy not found')
        return r[0]

    def _set_status(self, c, policy_id, frm, to, etype, detail):
        PolicyStatus.require(frm, to)
        n = c.execute('UPDATE pins_policy SET status = ?, version_no = version_no + 1 WHERE policy_id = ? AND status = ?', (to, policy_id, frm)).rowcount
        if n != 1:
            raise ValidationError('Policy changed concurrently; retry')
        self._event(c, policy_id, etype, detail)

    def get(self, token, policy_id):
        def fn(c, uid, role):
            p = self.one(c, 'SELECT %s FROM pins_policy WHERE policy_id = ?' % self.COLS, (policy_id,), 'Policy')
            p['events'] = self.rows(c, 'SELECT event_type, detail, event_at FROM pins_policy_event WHERE policy_id = ? ORDER BY event_id', (policy_id,))
            p['documents'] = self.rows(c, 'SELECT doc_id, file_name, content_type, length(content) AS size FROM pins_document WHERE policy_id = ? ORDER BY doc_id', (policy_id,))
            p['letters'] = self.rows(c, 'SELECT corr_id, template_code, rendered, created_at FROM pins_correspondence WHERE policy_id = ? ORDER BY corr_id', (policy_id,))
            p['invoiceId'] = scalar(c, 'SELECT MAX(invoice_id) FROM pins_invoice WHERE policy_id = ?', policy_id)
            return p
        return self.rd(token, 'CUSTOMER_READ', fn)

    def search(self, token, status=None, text=None):
        def fn(c, uid, role):
            limit = self.auth.search_limit(c)
            s = (status or '').strip() or None
            t = (text or '').strip() or None
            return self.rows(c, 'SELECT p.policy_id, p.policy_no, u.full_name AS customer, p.status, p.sum_insured, p.premium, p.expiry_date '
                                'FROM pins_policy p JOIN pins_customer u ON u.customer_id = p.customer_id '
                                'WHERE (? IS NULL OR p.status = ?) AND (? IS NULL OR p.policy_no = ? OR upper(u.full_name) LIKE ?) ORDER BY p.policy_id LIMIT ?',
                             (s, s, t, t, None if t is None else '%' + t.upper() + '%', limit))
        return self.rd(token, 'CUSTOMER_READ', fn)

    def quote(self, token, property_id, sum_insured, deductible, effective):
        si = as_cents(sum_insured, 'Sum insured')
        ded = as_cents(deductible, 'Deductible')
        eff = parse_date(effective, 'Effective date')
        expiry = add_months(eff, 12)
        Validators.date_order(eff, expiry)

        def fn(c, uid, role):
            pr = self.one(c, 'SELECT customer_id, region_code, year_built, construction, replacement_value, flood_zone FROM pins_property WHERE property_id = ?', (property_id,), 'Property')
            if scalar(c, 'SELECT COUNT(*) FROM pins_moratorium WHERE region_code = ? AND ? BETWEEN start_date AND end_date', pr['region_code'], eff.isoformat()):
                raise ValidationError('New business is suspended in region %s on the effective date (moratorium)' % pr['region_code'])
            if si > pr['replacement_value'] * 120 // 100:
                raise ValidationError('Sum insured exceeds 120% of replacement value')
            r = Rating.rate(si, ded, pr['construction'], pr['year_built'], today().year, pr['flood_zone'] == 'Y', cfg_int(c, 'uw.referral.sum.insured', 50000000))
            pid = next_id(c)
            c.execute('INSERT INTO pins_policy(policy_id,policy_no,customer_id,property_id,status,sum_insured,deductible,premium,effective_date,expiry_date,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                      (pid, 'P%08d' % pid, pr['customer_id'], property_id, 'REFERRED' if r.referral else 'QUOTE', si, ded, r.premium, eff.isoformat(), expiry.isoformat(), now_iso()))
            self._event(c, pid, 'QUOTED', r.reason or 'quote issued')
            audit(c, uid, 'POLICY', pid, 'QUOTE', 'OK', ('referred: ' + r.reason) if r.referral else None)
            if r.referral:
                self._task(c, 'Underwriting referral for policy %d' % pid, pid)
                for (u,) in c.execute("SELECT user_id FROM pins_user WHERE role_code = 'UNDERWRITER' AND active_flag = 'Y'").fetchall():
                    c.execute('INSERT INTO pins_notification(notif_id,user_id,message,created_at) VALUES (?,?,?,?)', (next_id(c), u, 'Policy %d needs an underwriting decision' % pid, now_iso()))
            return pid
        return self.tx(token, 'POLICY_QUOTE', fn)

    def bind(self, token, policy_id):
        def fn(c, uid, role):
            st = self._locked_status(c, policy_id)
            self._set_status(c, policy_id, st, 'BOUND', 'BOUND', 'bound by user %d' % uid)
            prem = scalar(c, 'SELECT premium FROM pins_policy WHERE policy_id = ?', policy_id)
            if prem > 0:
                inv = next_id(c)
                c.execute('INSERT INTO pins_invoice(invoice_id,policy_id,amount_due,due_date,status) VALUES (?,?,?,?,?)',
                          (inv, policy_id, prem, (today() + datetime.timedelta(days=30)).isoformat(), 'OPEN'))
                LedgerService.post(c, 'INVOICE', inv, 'premium billed', LedgerRules.pair(LedgerRules.RECEIVABLE, LedgerRules.REVENUE, prem))
            audit(c, uid, 'POLICY', policy_id, 'BIND')
        return self.tx(token, 'POLICY_BIND', fn)

    def decide_referral(self, token, policy_id, approve, note):
        n = Validators.require_text(note, 'Note', 200)

        def fn(c, uid, role):
            st = self._locked_status(c, policy_id)
            if st != 'REFERRED':
                raise ValidationError('Policy is not in referral')
            self._set_status(c, policy_id, st, 'QUOTE' if approve else 'CANCELLED', 'UW_APPROVED' if approve else 'UW_DECLINED', n)
            audit(c, uid, 'POLICY', policy_id, 'UW_APPROVE' if approve else 'UW_DECLINE')
        return self.tx(token, 'UW_DECIDE', fn)

    def _transition(self, token, policy_id, to, event, permission, detail):
        def fn(c, uid, role):
            st = self._locked_status(c, policy_id)
            self._set_status(c, policy_id, st, to, event, detail)
            audit(c, uid, 'POLICY', policy_id, event, 'OK', detail)
        return self.tx(token, permission, fn)

    def activate(self, token, policy_id):
        return self._transition(token, policy_id, 'ACTIVE', 'ACTIVATED', 'POLICY_BIND', 'inception')

    def cancel(self, token, policy_id, reason):
        return self._transition(token, policy_id, 'CANCELLED', 'CANCELLED', 'POLICY_ADMIN', Validators.require_text(reason, 'Reason', 200))

    def reinstate(self, token, policy_id, reason):
        return self._transition(token, policy_id, 'ACTIVE', 'REINSTATED', 'POLICY_ADMIN', Validators.require_text(reason, 'Reason', 200))

    def endorse(self, token, policy_id, new_sum_insured):
        si = as_cents(new_sum_insured, 'New sum insured')

        def fn(c, uid, role):
            r = self.one(c, 'SELECT p.status, p.deductible, r.construction, r.year_built, r.flood_zone, r.replacement_value FROM pins_policy p '
                            'JOIN pins_property r ON r.property_id = p.property_id WHERE p.policy_id = ?', (policy_id,), 'Policy')
            if r['status'] != 'ACTIVE':
                raise ValidationError('Only ACTIVE policies can be endorsed')
            if si > r['replacement_value'] * 120 // 100:
                raise ValidationError('Sum insured exceeds 120% of replacement value')
            res = Rating.rate(si, r['deductible'], r['construction'], r['year_built'], today().year, r['flood_zone'] == 'Y', cfg_int(c, 'uw.referral.sum.insured', 50000000))
            c.execute('UPDATE pins_policy SET sum_insured = ?, premium = ?, version_no = version_no + 1 WHERE policy_id = ?', (si, res.premium, policy_id))
            self._event(c, policy_id, 'ENDORSED', 'sum insured %s' % Money.format(si))
            audit(c, uid, 'POLICY', policy_id, 'ENDORSE', 'OK', 'new premium %d' % res.premium)
        return self.tx(token, 'POLICY_ADMIN', fn)

    def renew(self, token, policy_id):
        def fn(c, uid, role):
            p = self.one(c, 'SELECT customer_id, property_id, status, sum_insured, deductible, premium, expiry_date FROM pins_policy WHERE policy_id = ?', (policy_id,), 'Policy')
            if p['status'] not in ('ACTIVE', 'EXPIRED'):
                raise ValidationError('Only ACTIVE or EXPIRED policies can be renewed')
            eff = parse_date(p['expiry_date'])
            nid = next_id(c)
            c.execute('INSERT INTO pins_policy(policy_id,policy_no,customer_id,property_id,status,sum_insured,deductible,premium,effective_date,expiry_date,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                      (nid, 'P%08d' % nid, p['customer_id'], p['property_id'], 'QUOTE', p['sum_insured'], p['deductible'], p['premium'], eff.isoformat(), add_months(eff, 12).isoformat(), now_iso()))
            self._event(c, nid, 'RENEWAL_QUOTE', 'renews policy %d' % policy_id)
            audit(c, uid, 'POLICY', nid, 'RENEW', 'OK', 'from %d' % policy_id)
            return nid
        return self.tx(token, 'POLICY_QUOTE', fn)
