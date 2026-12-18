# -*- coding: utf-8 -*-
"""Claims, billing, finance (refunds, plans, commissions, cessions, recoveries). Every money movement posts a balanced ledger journal."""
from __future__ import print_function
import datetime

from .auth import audit, cfg_int
from .db import next_id, now_iso, scalar, today
from .rules import (AccessDenied, ClaimStatus, FinanceRules, LedgerRules, Money, NotFound, ValidationError, Validators, as_cents, parse_date)
from .services_core import LedgerService, Service


# ============================================================================================ claims
class ClaimService(Service):
    COLS = 'claim_id, claim_no, policy_id, loss_date, description, status, reserve_amt, paid_amt, fraud_flag, adjuster_id'

    def _status(self, c, claim_id):
        r = c.execute('SELECT status FROM pins_claim WHERE claim_id = ?', (claim_id,)).fetchone()
        if r is None:
            raise NotFound('Claim not found')
        return r[0]

    def get(self, token, claim_id):
        return self.rd(token, 'CLAIM_WRITE', lambda c, uid, role: self.one(c, 'SELECT %s FROM pins_claim WHERE claim_id = ?' % self.COLS, (claim_id,), 'Claim'))

    def search(self, token, status=None, fraud_only=False):
        def fn(c, uid, role):
            s = (status or '').strip() or None
            return self.rows(c, 'SELECT %s FROM pins_claim WHERE (? IS NULL OR status = ?) AND (? = 0 OR fraud_flag = ?) ORDER BY claim_id LIMIT ?' % self.COLS,
                             (s, s, 1 if fraud_only else 0, 'Y', self.auth.search_limit(c)))
        return self.rd(token, 'CLAIM_WRITE', fn)

    def fnol(self, token, policy_id, loss_date, description):
        loss = parse_date(loss_date, 'Loss date')
        desc = Validators.require_text(description, 'Description', 400)

        def fn(c, uid, role):
            p = self.one(c, 'SELECT status, effective_date, expiry_date FROM pins_policy WHERE policy_id = ?', (policy_id,), 'Policy')
            if p['status'] != 'ACTIVE':
                raise ValidationError('Claims can only be lodged against ACTIVE policies')
            Validators.loss_within_term(loss, parse_date(p['effective_date']), parse_date(p['expiry_date']), today())
            cid = next_id(c)
            c.execute('INSERT INTO pins_claim(claim_id,claim_no,policy_id,loss_date,description,status,created_at) VALUES (?,?,?,?,?,?,?)',
                      (cid, 'CL%07d' % cid, policy_id, loss.isoformat(), desc, 'OPEN', now_iso()))
            audit(c, uid, 'CLAIM', cid, 'FNOL')
            return cid
        return self.tx(token, 'CLAIM_WRITE', fn)

    def assign(self, token, claim_id, adjuster_id):
        def fn(c, uid, role):
            if not ClaimStatus.is_workable(self._status(c, claim_id)):
                raise ValidationError('Claim is already finalised')
            if scalar(c, "SELECT COUNT(*) FROM pins_user WHERE user_id = ? AND role_code = 'ADJUSTER' AND active_flag = 'Y'", adjuster_id) != 1:
                raise ValidationError('Assignee must be an active adjuster')
            c.execute('UPDATE pins_claim SET adjuster_id = ? WHERE claim_id = ?', (adjuster_id, claim_id))
            audit(c, uid, 'CLAIM', claim_id, 'ASSIGN', 'OK', 'adjuster %d' % adjuster_id)
        return self.tx(token, 'CLAIM_WRITE', fn)

    def set_reserve(self, token, claim_id, reserve):
        res = as_cents(reserve, 'Reserve')
        if res < 0:
            raise ValidationError('Reserve cannot be negative')

        def fn(c, uid, role):
            st = self._status(c, claim_id)
            if not ClaimStatus.is_workable(st):
                raise ValidationError('Claim is already finalised')
            c.execute('UPDATE pins_claim SET reserve_amt = ?, status = ? WHERE claim_id = ?', (res, 'INVESTIGATE' if st == 'OPEN' else st, claim_id))
            audit(c, uid, 'CLAIM', claim_id, 'RESERVE', 'OK', str(res))
        return self.tx(token, 'CLAIM_WRITE', fn)

    def pay(self, token, claim_id, amount):
        amt = as_cents(amount, 'Payment amount')

        def fn(c, uid, role):
            r = self.one(c, 'SELECT reserve_amt, status FROM pins_claim WHERE claim_id = ?', (claim_id,), 'Claim')
            if not ClaimStatus.is_payable(r['status']):
                raise ValidationError('Claim is not payable in status %s' % r['status'])
            Validators.claim_payment(amt, r['reserve_amt'], cfg_int(c, 'claim.pay.approval.limit', 2500000), role == 'ADMIN')
            pid = next_id(c)
            c.execute('INSERT INTO pins_claim_payment(payment_id,claim_id,amount,paid_by,paid_at) VALUES (?,?,?,?,?)', (pid, claim_id, amt, uid, now_iso()))
            c.execute('UPDATE pins_claim SET reserve_amt = reserve_amt - ?, paid_amt = paid_amt + ? WHERE claim_id = ?', (amt, amt, claim_id))
            LedgerService.post(c, 'CLAIM_PAYMENT', pid, 'claim %d payment' % claim_id, LedgerRules.pair(LedgerRules.CLAIMS_PAID, LedgerRules.CASH, amt))
            audit(c, uid, 'CLAIM', claim_id, 'PAY', 'OK', str(amt))
            return pid
        return self.tx(token, 'CLAIM_PAY', fn)

    def _finalise(self, token, claim_id, to):
        def fn(c, uid, role):
            ClaimStatus.require(self._status(c, claim_id), to)
            c.execute('UPDATE pins_claim SET status = ?, reserve_amt = CASE WHEN ? = 1 THEN 0 ELSE reserve_amt END WHERE claim_id = ?',
                      (to, 1 if to in ('CLOSED', 'DENIED') else 0, claim_id))
            audit(c, uid, 'CLAIM', claim_id, to)
        return self.tx(token, 'CLAIM_WRITE', fn)

    def settle(self, token, claim_id):
        return self._finalise(token, claim_id, 'SETTLED')

    def deny(self, token, claim_id):
        return self._finalise(token, claim_id, 'DENIED')

    def close(self, token, claim_id):
        return self._finalise(token, claim_id, 'CLOSED')

    def flag_fraud(self, token, claim_id, flag):
        def fn(c, uid, role):
            if c.execute('UPDATE pins_claim SET fraud_flag = ? WHERE claim_id = ?', ('Y' if flag else 'N', claim_id)).rowcount != 1:
                raise NotFound('Claim not found')
            audit(c, uid, 'CLAIM', claim_id, 'FRAUD_FLAG', 'OK', 'Y' if flag else 'N')
        return self.tx(token, 'CLAIM_WRITE', fn)


# ============================================================================================ billing
class BillingService(Service):
    @staticmethod
    def apply_payment(c, uid, invoice_id, amount):
        r = c.execute('SELECT amount_due, amount_paid, due_date FROM pins_invoice WHERE invoice_id = ?', (invoice_id,)).fetchone()
        if r is None:
            raise NotFound('Invoice not found')
        Money.require_positive(amount)
        if r['amount_paid'] + amount > r['amount_due']:
            raise ValidationError('Payment exceeds balance of %s' % Money.format(r['amount_due'] - r['amount_paid']))
        paid = r['amount_paid'] + amount
        if paid == r['amount_due']:
            status = 'PAID'
        else:
            status = 'OVERDUE' if r['due_date'] < today().isoformat() else 'OPEN'
        c.execute('UPDATE pins_invoice SET amount_paid = ?, status = ? WHERE invoice_id = ?', (paid, status, invoice_id))
        pid = next_id(c)
        c.execute('INSERT INTO pins_invoice_payment(pay_id,invoice_id,amount,paid_at) VALUES (?,?,?,?)', (pid, invoice_id, amount, now_iso()))
        LedgerService.post(c, 'INVOICE_PAYMENT', pid, 'payment on invoice %d' % invoice_id, LedgerRules.pair(LedgerRules.CASH, LedgerRules.RECEIVABLE, amount))
        audit(c, uid, 'INVOICE', invoice_id, 'PAY', 'OK', str(amount))
        return pid

    def get(self, token, invoice_id):
        return self.rd(token, 'BILLING_WRITE', lambda c, uid, role: self.one(c, 'SELECT * FROM pins_invoice WHERE invoice_id = ?', (invoice_id,), 'Invoice'))

    def for_policy(self, token, policy_id):
        def fn(c, uid, role):
            v = scalar(c, 'SELECT MAX(invoice_id) FROM pins_invoice WHERE policy_id = ?', policy_id)
            if v is None:
                raise NotFound('No invoice for this policy')
            return v
        return self.rd(token, 'BILLING_WRITE', fn)

    def search(self, token, status=None):
        def fn(c, uid, role):
            s = (status or '').strip() or None
            return self.rows(c, 'SELECT invoice_id, policy_id, amount_due, amount_paid, due_date, status FROM pins_invoice WHERE (? IS NULL OR status = ?) ORDER BY invoice_id LIMIT ?',
                             (s, s, self.auth.search_limit(c)))
        return self.rd(token, 'BILLING_WRITE', fn)

    def pay(self, token, invoice_id, amount):
        amt = as_cents(amount, 'Payment amount')
        return self.tx(token, 'BILLING_WRITE', lambda c, uid, role: self.apply_payment(c, uid, invoice_id, amt))

    def pay_installment(self, token, installment_id):
        def fn(c, uid, role):
            i = self.one(c, 'SELECT i.plan_id, i.seq_no, i.amount, i.paid_flag, p.invoice_id FROM pins_installment i JOIN pins_pay_plan p ON p.plan_id = i.plan_id WHERE i.inst_id = ?',
                         (installment_id,), 'Installment')
            if i['paid_flag'] == 'Y':
                raise ValidationError('Installment already paid')
            if scalar(c, "SELECT COUNT(*) FROM pins_installment WHERE plan_id = ? AND seq_no < ? AND paid_flag = 'N'", i['plan_id'], i['seq_no']):
                raise ValidationError('Earlier installments must be paid first')
            pay = self.apply_payment(c, uid, i['invoice_id'], i['amount'])
            c.execute("UPDATE pins_installment SET paid_flag = 'Y' WHERE inst_id = ?", (installment_id,))
            return pay
        return self.tx(token, 'BILLING_WRITE', fn)


# ============================================================================================ finance
class FinanceService(Service):
    # ------------------------------------------------------------------ refunds
    def request_refund(self, token, invoice_id, amount, reason):
        amt = as_cents(amount, 'Refund amount')
        why = Validators.require_text(reason, 'Reason', 200)

        def fn(c, uid, role):
            paid = scalar(c, 'SELECT amount_paid FROM pins_invoice WHERE invoice_id = ?', invoice_id)
            if paid is None:
                raise NotFound('Invoice not found')
            done = scalar(c, "SELECT COALESCE(SUM(amount),0) FROM pins_refund WHERE invoice_id = ? AND status <> 'REJECTED'", invoice_id)
            FinanceRules.check_refund(amt, paid, done, cfg_int(c, 'refund.max.cents', 10000000))
            rid = next_id(c)
            c.execute('INSERT INTO pins_refund(refund_id,invoice_id,amount,reason,requested_by) VALUES (?,?,?,?,?)', (rid, invoice_id, amt, why, uid))
            audit(c, uid, 'REFUND', rid, 'REQUEST', 'OK', str(amt))
            return rid
        return self.tx(token, 'BILLING_WRITE', fn)

    def decide_refund(self, token, refund_id, approve):
        def fn(c, uid, role):
            r = self.one(c, 'SELECT requested_by, status, invoice_id, amount FROM pins_refund WHERE refund_id = ?', (refund_id,), 'Refund')
            if r['status'] != 'REQUESTED':
                raise ValidationError('Refund already decided')
            if r['requested_by'] == uid:
                raise AccessDenied('Requester cannot approve their own refund')
            c.execute('UPDATE pins_refund SET status = ?, decided_by = ? WHERE refund_id = ?', ('APPROVED' if approve else 'REJECTED', uid, refund_id))
            if approve:
                c.execute("UPDATE pins_invoice SET amount_paid = amount_paid - ?, status = CASE WHEN status = 'PAID' THEN 'OPEN' ELSE status END WHERE invoice_id = ?", (r['amount'], r['invoice_id']))
                LedgerService.post(c, 'REFUND', refund_id, 'premium refund', LedgerRules.pair(LedgerRules.REVENUE, LedgerRules.CASH, r['amount']))
            audit(c, uid, 'REFUND', refund_id, 'APPROVE' if approve else 'REJECT')
        return self.tx(token, 'REFUND_APPROVE', fn)

    def refunds(self, token):
        return self.rd(token, 'BILLING_WRITE', lambda c, uid, role: self.rows(c, 'SELECT refund_id, invoice_id, amount, reason, status FROM pins_refund ORDER BY refund_id DESC LIMIT ?', (self.auth.search_limit(c),)))

    def find_refund(self, token, refund_id):
        return self.rd(token, 'BILLING_WRITE', lambda c, uid, role: self.one(c, 'SELECT refund_id, invoice_id, amount, reason, status FROM pins_refund WHERE refund_id = ?', (refund_id,), 'Refund'))

    # ------------------------------------------------------------------ payment plans
    def create_plan(self, token, invoice_id, installments):
        def fn(c, uid, role):
            inv = self.one(c, 'SELECT amount_due, amount_paid, status, due_date FROM pins_invoice WHERE invoice_id = ?', (invoice_id,), 'Invoice')
            if inv['status'] == 'PAID':
                raise ValidationError('Invoice already paid')
            parts = FinanceRules.split_installments(inv['amount_due'] - inv['amount_paid'], int(installments))
            if scalar(c, 'SELECT COUNT(*) FROM pins_pay_plan WHERE invoice_id = ?', invoice_id):
                raise ValidationError('Invoice already has a payment plan')
            plan = next_id(c)
            c.execute('INSERT INTO pins_pay_plan(plan_id,invoice_id,installments) VALUES (?,?,?)', (plan, invoice_id, len(parts)))
            start = parse_date(inv['due_date'])
            for n, amt in enumerate(parts):
                c.execute('INSERT INTO pins_installment(inst_id,plan_id,seq_no,amount,due_date) VALUES (?,?,?,?,?)',
                          (next_id(c), plan, n + 1, amt, (start + datetime.timedelta(days=30 * n)).isoformat()))
            audit(c, uid, 'PLAN', plan, 'CREATE', 'OK', '%d installments' % len(parts))
            return plan
        return self.tx(token, 'BILLING_WRITE', fn)

    def installments(self, token, plan_id):
        return self.rd(token, 'BILLING_WRITE', lambda c, uid, role: self.rows(c, 'SELECT inst_id, seq_no, amount, due_date, paid_flag FROM pins_installment WHERE plan_id = ? ORDER BY seq_no', (plan_id,)))

    # ------------------------------------------------------------------ commissions
    def accrue_commissions(self, token):
        def fn(c, uid, role):
            bp = cfg_int(c, 'commission.bp', 1000)
            n = 0
            for r in c.execute("SELECT policy_id, premium FROM pins_policy p WHERE status = 'ACTIVE' AND NOT EXISTS (SELECT 1 FROM pins_commission k WHERE k.policy_id = p.policy_id)").fetchall():
                amt = FinanceRules.commission(r['premium'], bp)
                cid = next_id(c)
                c.execute('INSERT INTO pins_commission(commission_id,policy_id,agent_id,amount) VALUES (?,?,?,?)', (cid, r['policy_id'], uid, amt))
                if amt > 0:
                    LedgerService.post(c, 'COMMISSION', cid, 'commission accrued', LedgerRules.pair(LedgerRules.COMMISSION_EXPENSE, LedgerRules.COMMISSION_PAYABLE, amt))
                n += 1
            audit(c, uid, 'COMMISSION', 'BATCH', 'ACCRUE', 'OK', '%d accrued' % n)
            return n
        return self.tx(token, 'BILLING_WRITE', fn)

    def mark_commission_paid(self, token, commission_id):
        def fn(c, uid, role):
            r = self.one(c, 'SELECT amount, status FROM pins_commission WHERE commission_id = ?', (commission_id,), 'Commission')
            if r['status'] != 'ACCRUED':
                raise ValidationError('Commission is not in ACCRUED status')
            c.execute("UPDATE pins_commission SET status = 'PAID' WHERE commission_id = ?", (commission_id,))
            if r['amount'] > 0:
                LedgerService.post(c, 'COMMISSION', commission_id, 'commission paid', LedgerRules.pair(LedgerRules.COMMISSION_PAYABLE, LedgerRules.CASH, r['amount']))
            audit(c, uid, 'COMMISSION', commission_id, 'PAY')
        return self.tx(token, 'BILLING_WRITE', fn)

    def commissions(self, token):
        return self.rd(token, 'BILLING_WRITE', lambda c, uid, role: self.rows(c, 'SELECT commission_id, policy_id, agent_id, amount, status FROM pins_commission ORDER BY commission_id LIMIT ?', (self.auth.search_limit(c),)))

    # ------------------------------------------------------------------ reinsurance
    def treaties(self, token):
        return self.rd(token, 'UW_ADMIN', lambda c, uid, role: self.rows(c, 'SELECT treaty_id, name, retention, cession_bp, active_flag FROM pins_treaty ORDER BY treaty_id'))

    def cessions(self, token):
        return self.rd(token, 'UW_ADMIN', lambda c, uid, role: self.rows(c, 'SELECT cession_id, policy_id, treaty_id, ceded_si, ceded_premium FROM pins_cession ORDER BY cession_id LIMIT ?', (self.auth.search_limit(c),)))

    def cede_policy(self, token, policy_id, treaty_id):
        def fn(c, uid, role):
            r = c.execute('SELECT p.sum_insured, p.premium, p.status, t.retention, t.cession_bp, t.active_flag FROM pins_policy p, pins_treaty t WHERE p.policy_id = ? AND t.treaty_id = ?',
                          (policy_id, treaty_id)).fetchone()
            if r is None:
                raise NotFound('Policy or treaty not found')
            if r['status'] not in ('BOUND', 'ACTIVE'):
                raise ValidationError('Only BOUND or ACTIVE policies can be ceded')
            if r['active_flag'] != 'Y':
                raise ValidationError('Treaty is inactive')
            ceded_si, ceded_prem = FinanceRules.cede(r['sum_insured'], r['premium'], r['retention'], r['cession_bp'])
            if ceded_si == 0:
                raise ValidationError('Sum insured does not exceed the treaty retention; nothing to cede')
            if scalar(c, 'SELECT COUNT(*) FROM pins_cession WHERE policy_id = ? AND treaty_id = ?', policy_id, treaty_id):
                raise ValidationError('Policy already ceded to this treaty')
            cid = next_id(c)
            c.execute('INSERT INTO pins_cession(cession_id,policy_id,treaty_id,ceded_si,ceded_premium,created_at) VALUES (?,?,?,?,?,?)', (cid, policy_id, treaty_id, ceded_si, ceded_prem, now_iso()))
            if ceded_prem > 0:
                LedgerService.post(c, 'CESSION', cid, 'ceded premium policy %d' % policy_id, LedgerRules.pair(LedgerRules.CEDED_PREMIUM, LedgerRules.REINSURANCE_PAYABLE, ceded_prem))
            audit(c, uid, 'CESSION', cid, 'CEDE', 'OK', 'policy %d treaty %d' % (policy_id, treaty_id))
            return cid
        return self.tx(token, 'UW_ADMIN', fn)

    # ------------------------------------------------------------------ recoveries
    def open_recovery(self, token, claim_id, kind, expected):
        if kind not in ('SUBROGATION', 'SALVAGE'):
            raise ValidationError('Kind must be SUBROGATION or SALVAGE')
        exp = as_cents(expected, 'Expected amount')
        Money.require_positive(exp)

        def fn(c, uid, role):
            if scalar(c, 'SELECT COUNT(*) FROM pins_claim WHERE claim_id = ?', claim_id) != 1:
                raise NotFound('Claim not found')
            rid = next_id(c)
            c.execute('INSERT INTO pins_recovery(recovery_id,claim_id,kind,expected) VALUES (?,?,?,?)', (rid, claim_id, kind, exp))
            audit(c, uid, 'RECOVERY', rid, 'OPEN', 'OK', kind)
            return rid
        return self.tx(token, 'CLAIM_WRITE', fn)

    def receive_recovery(self, token, recovery_id, incoming):
        amt = as_cents(incoming, 'Amount received')

        def fn(c, uid, role):
            r = self.one(c, 'SELECT expected, received, status FROM pins_recovery WHERE recovery_id = ?', (recovery_id,), 'Recovery')
            if r['status'] != 'OPEN':
                raise ValidationError('Recovery is closed')
            FinanceRules.check_recovery_receipt(r['expected'], r['received'], amt)
            c.execute("UPDATE pins_recovery SET received = received + ?, status = CASE WHEN received + ? = expected THEN 'CLOSED' ELSE status END WHERE recovery_id = ?", (amt, amt, recovery_id))
            LedgerService.post(c, 'RECOVERY', recovery_id, 'recovery received', LedgerRules.pair(LedgerRules.CASH, LedgerRules.RECOVERIES, amt))
            audit(c, uid, 'RECOVERY', recovery_id, 'RECEIVE', 'OK', str(amt))
        return self.tx(token, 'CLAIM_WRITE', fn)

    def recoveries(self, token):
        return self.rd(token, 'CLAIM_WRITE', lambda c, uid, role: self.rows(c, 'SELECT recovery_id, claim_id, kind, expected, received, status FROM pins_recovery ORDER BY recovery_id LIMIT ?', (self.auth.search_limit(c),)))
