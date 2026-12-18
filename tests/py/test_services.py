# -*- coding: utf-8 -*-
"""Service-level integration tests against a private throw-away database. Every test creates its own uniquely named data."""
from __future__ import print_function
import datetime
import os
import sqlite3
import unittest

import support
from pins import dbtool
from pins.app import App
from pins.db import check_demo_database
from pins.rules import AccessDenied, AuthRequired, NotFound, ValidationError


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.env = support.Env()
        cls.app = cls.env.app

    @classmethod
    def tearDownClass(cls):
        cls.env.close()

    def audits(self, entity, action, outcome=None):
        q = 'SELECT COUNT(*) FROM pins_audit WHERE entity = ? AND action = ?'
        a = [entity, action]
        if outcome:
            q += ' AND outcome = ?'
            a.append(outcome)
        return self.env.sql(q, *a)[0][0]


class AuthTests(Base):
    def test_login_logout_and_whoami(self):
        tok = self.env.login('demo05')
        w = self.app.auth.whoami(tok)
        self.assertEqual(w['role'], 'ADMIN')
        self.assertIn('ADMIN', w['permissions'])
        self.app.auth.logout(tok)
        self.assertRaises(AuthRequired, self.app.auth.whoami, tok)

    def test_unknown_user_and_bad_password_share_a_message(self):
        messages = []
        for user, pw in (('nobody', 'x'), ('demo02', 'wrong-password-1')):
            try:
                self.app.auth.login(user, pw)
                self.fail('login should have been refused')
            except AccessDenied as e:
                messages.append(str(e))
        self.assertEqual(messages, ['Login failed', 'Login failed'])

    def test_lockout_after_repeated_failures_then_correct_password_refused(self):
        for _ in range(5):
            self.assertRaises(AccessDenied, self.app.auth.login, 'demo10', 'bad-password-1')
        self.assertRaises(AccessDenied, self.app.auth.login, 'demo10', support.PASSWORD)    # locked
        self.assertTrue(self.audits('USER', 'LOGIN', 'DENIED') >= 5)
        self.env.exec_sql("UPDATE pins_user SET locked_until = NULL, failed_logins = 0 WHERE username = 'demo10'")
        self.env.login('demo10')

    def test_failed_login_counter_survives_the_rollback(self):
        before = self.env.sql("SELECT failed_logins FROM pins_user WHERE username = 'demo11'")[0][0]
        self.assertRaises(AccessDenied, self.app.auth.login, 'demo11', 'bad-password-1')
        after = self.env.sql("SELECT failed_logins FROM pins_user WHERE username = 'demo11'")[0][0]
        self.assertEqual(after, before + 1)
        self.env.login('demo11')
        self.assertEqual(self.env.sql("SELECT failed_logins FROM pins_user WHERE username = 'demo11'")[0][0], 0)

    def test_idle_timeout(self):
        tok = self.env.login('demo09')
        old = (datetime.datetime.utcnow() - datetime.timedelta(minutes=45)).strftime('%Y-%m-%dT%H:%M:%S')
        self.env.exec_sql('UPDATE pins_session SET last_seen = ? WHERE token = ?', old, tok)
        self.assertRaises(AuthRequired, self.app.auth.whoami, tok)

    def test_no_token_is_refused(self):
        self.assertRaises(AuthRequired, self.app.customers.search, None)
        self.assertRaises(AuthRequired, self.app.customers.search, 'not-a-token')

    def test_password_change_and_reset(self):
        adm = self.env.login('demo05')
        uid = self.env.sql("SELECT user_id FROM pins_user WHERE username = 'demo12'")[0][0]
        self.app.auth.reset_password(adm, uid, 'Another-Pw-2013')
        tok = self.app.auth.login('demo12', 'Another-Pw-2013').token
        self.assertRaises(ValidationError, self.app.auth.change_password, tok, 'wrong-old-pw1', 'Newer-Pw-2014x')
        self.assertRaises(ValidationError, self.app.auth.change_password, tok, 'Another-Pw-2013', 'weak')
        self.app.auth.change_password(tok, 'Another-Pw-2013', 'Newer-Pw-2014x')
        self.assertRaises(AccessDenied, self.app.auth.login, 'demo12', 'Another-Pw-2013')
        self.app.auth.login('demo12', 'Newer-Pw-2014x')

    def test_reset_requires_admin_permission(self):
        self.assertRaises(AccessDenied, self.app.auth.reset_password, self.env.login('demo01'), 1, 'Whatever-Pw-2013')

    def test_salts_are_per_user_and_hashes_are_not_plain(self):
        rows = self.env.sql('SELECT pw_salt, pw_hash FROM pins_user')
        self.assertEqual(len(set(r[0] for r in rows)), len(rows))
        for salt, h in rows:
            self.assertNotIn(support.PASSWORD, (salt, h))


class CustomerPolicyTests(Base):
    def test_duplicate_customer_refused(self):
        tok = self.env.login('demo01')
        n = self.env.unique('Dup')
        self.app.customers.create(tok, n, None, None, '1970-02-02')
        self.assertRaises(ValidationError, self.app.customers.create, tok, n.lower(), None, None, '1970-02-02')

    def test_validation(self):
        tok = self.env.login('demo01')
        self.assertRaises(ValidationError, self.app.customers.create, tok, '', None, None, '1970-02-02')
        self.assertRaises(ValidationError, self.app.customers.create, tok, 'X Y', None, None, '2999-01-01')
        cid = self.env.customer()
        self.assertRaises(ValidationError, self.app.customers.add_property, tok, cid, 'a', 'b', 'N1', 3000, 'BRICK', '1.00', False)
        self.assertRaises(ValidationError, self.app.customers.add_property, tok, cid, 'a', 'b', 'N1', 1990, 'STRAW', '1.00', False)
        self.assertRaises(NotFound, self.app.customers.add_property, tok, -5, 'a', 'b', 'N1', 1990, 'BRICK', '1.00', False)

    def test_search_is_bounded_and_finds_by_name(self):
        tok = self.env.login('demo01')
        n = self.env.unique('Findme')
        cid = self.app.customers.create(tok, n, None, None, '1971-03-03')
        hits = self.app.customers.search(tok, n.split()[1])
        self.assertIn(cid, [h['customer_id'] for h in hits])
        self.env.exec_sql("UPDATE pins_config SET cfg_value = '3' WHERE cfg_key = 'search.max.rows'")
        try:
            self.assertEqual(len(self.app.customers.search(tok, None)), 3)
        finally:
            self.env.exec_sql("UPDATE pins_config SET cfg_value = '200' WHERE cfg_key = 'search.max.rows'")

    def test_full_policy_life_cycle(self):
        a, ag, uw, adm = self.app, self.env.login('demo01'), self.env.login('demo03'), self.env.login('demo05')
        pol = self.env.quote(self.env.prop(self.env.customer()))
        self.assertEqual(a.policies.get(adm, pol)['status'], 'QUOTE')
        self.assertRaises(ValidationError, a.policies.activate, uw, pol)      # QUOTE -> ACTIVE is illegal
        a.policies.bind(uw, pol)
        a.policies.activate(uw, pol)
        p = a.policies.get(adm, pol)
        self.assertEqual(p['status'], 'ACTIVE')
        self.assertTrue(p['invoiceId'])
        a.policies.endorse(adm, pol, '260000.00')
        self.assertEqual(a.policies.get(adm, pol)['sum_insured'], 26000000)
        a.policies.cancel(adm, pol, 'insured request')
        self.assertRaises(ValidationError, a.policies.endorse, adm, pol, '270000.00')
        a.policies.reinstate(adm, pol, 'paid up')
        self.assertEqual(a.policies.get(adm, pol)['status'], 'ACTIVE')
        new = a.policies.renew(ag, pol)
        self.assertEqual(a.policies.get(adm, new)['status'], 'QUOTE')
        events = [e['event_type'] for e in a.policies.get(adm, pol)['events']]
        for needed in ('QUOTED', 'BOUND', 'ACTIVATED', 'ENDORSED', 'CANCELLED', 'REINSTATED'):
            self.assertIn(needed, events)

    def test_referral_flow_creates_task_and_notification(self):
        a, uw = self.app, self.env.login('demo03')
        prop = self.env.prop(self.env.customer(), value='900000.00')
        tasks_before = self.env.sql('SELECT COUNT(*) FROM pins_task')[0][0]
        pol = self.env.quote(prop, si='700000.00', ded='0.00')       # >= 500,000.00 threshold
        self.assertEqual(a.policies.get(uw, pol)['status'], 'REFERRED')
        self.assertEqual(self.env.sql('SELECT COUNT(*) FROM pins_task')[0][0], tasks_before + 1)
        self.assertRaises(AccessDenied, a.policies.decide_referral, self.env.login('demo01'), pol, True, 'ok')
        a.policies.decide_referral(uw, pol, True, 'looks fine')
        self.assertEqual(a.policies.get(uw, pol)['status'], 'QUOTE')

    def test_quote_rules(self):
        a, tok = self.app, self.env.login('demo01')
        prop = self.env.prop(self.env.customer(), value='100000.00')
        self.assertRaises(ValidationError, self.env.quote, prop, tok, '130000.00')           # > 120% of replacement
        self.assertRaises(ValidationError, a.policies.quote, tok, prop, '90000.00', '90000.00', '2012-01-01')   # deductible >= SI
        self.assertRaises(NotFound, a.policies.quote, tok, -1, '1.00', '0.00', '2012-01-01')

    def test_moratorium_blocks_new_business(self):
        a, uw, tok = self.app, self.env.login('demo03'), self.env.login('demo01')
        prop = self.env.prop(self.env.customer(), region='Z9')
        start = datetime.date.today() - datetime.timedelta(days=10)
        a.admin.add_moratorium(uw, 'Z9', start.isoformat(), (start + datetime.timedelta(days=100)).isoformat(), 'test hold')
        self.assertRaises(ValidationError, self.env.quote, prop, tok, days_ago=5)

    def test_agent_cannot_bind_or_cancel(self):
        pol = self.env.quote(self.env.prop(self.env.customer()))
        ag = self.env.login('demo01')
        self.assertRaises(AccessDenied, self.app.policies.bind, ag, pol)
        self.assertRaises(AccessDenied, self.app.policies.cancel, ag, pol, 'because')


class ClaimTests(Base):
    def test_claim_workflow_and_ledger(self):
        a, adj, adm = self.app, self.env.login('demo06'), self.env.login('demo05')
        pol, _ = self.env.active_policy()
        loss = (datetime.date.today() - datetime.timedelta(days=3)).isoformat()
        cl = a.claims.fnol(adj, pol, loss, 'Water damage')
        a.claims.set_reserve(adj, cl, '5000.00')
        self.assertEqual(a.claims.get(adj, cl)['status'], 'INVESTIGATE')
        a.claims.pay(adj, cl, '1200.00')
        c = a.claims.get(adj, cl)
        self.assertEqual((c['paid_amt'], c['reserve_amt']), (120000, 380000))
        self.assertRaises(ValidationError, a.claims.pay, adj, cl, '9999.00')      # exceeds reserve
        a.claims.settle(adj, cl)
        a.claims.close(adj, cl)
        self.assertRaises(ValidationError, a.claims.set_reserve, adj, cl, '1.00')
        self.assertRaises(ValidationError, a.claims.pay, adj, cl, '1.00')
        self.assertTrue(a.ledger.trial_balance(self.env.login('demo08'))['balanced'])

    def test_fnol_rules(self):
        adj = self.env.login('demo06')
        pol, _ = self.env.active_policy()
        future = (datetime.date.today() + datetime.timedelta(days=5)).isoformat()
        self.assertRaises(ValidationError, self.app.claims.fnol, adj, pol, future, 'x')
        self.assertRaises(ValidationError, self.app.claims.fnol, adj, pol, '1999-01-01', 'x')
        quote_only = self.env.quote(self.env.prop(self.env.customer()))
        self.assertRaises(ValidationError, self.app.claims.fnol, adj, quote_only, datetime.date.today().isoformat(), 'not active')

    def test_payment_above_limit_needs_admin(self):
        a, adj, adm = self.app, self.env.login('demo06'), self.env.login('demo05')
        pol, _ = self.env.active_policy(si='290000.00')
        cl = a.claims.fnol(adj, pol, datetime.date.today().isoformat(), 'Large fire loss')
        a.claims.set_reserve(adj, cl, '60000.00')
        self.assertRaises(AccessDenied, a.claims.pay, adj, cl, '30000.00')        # limit is 25,000.00
        a.claims.pay(adm, cl, '30000.00')

    def test_permissions_and_assignment(self):
        a = self.app
        pol, _ = self.env.active_policy()
        cl = a.claims.fnol(self.env.login('demo06'), pol, datetime.date.today().isoformat(), 'Wind')
        self.assertRaises(AccessDenied, a.claims.set_reserve, self.env.login('demo01'), cl, '10.00')
        adjuster = self.env.sql("SELECT user_id FROM pins_user WHERE username = 'demo07'")[0][0]
        agent = self.env.sql("SELECT user_id FROM pins_user WHERE username = 'demo02'")[0][0]
        a.claims.assign(self.env.login('demo06'), cl, adjuster)
        self.assertRaises(ValidationError, a.claims.assign, self.env.login('demo06'), cl, agent)

    def test_recovery_cannot_exceed_expected(self):
        a, adj = self.app, self.env.login('demo06')
        pol, _ = self.env.active_policy()
        cl = a.claims.fnol(adj, pol, datetime.date.today().isoformat(), 'Subrogation case')
        rec = a.finance.open_recovery(adj, cl, 'SUBROGATION', '1000.00')
        a.finance.receive_recovery(adj, rec, '400.00')
        self.assertRaises(ValidationError, a.finance.receive_recovery, adj, rec, '700.00')
        a.finance.receive_recovery(adj, rec, '600.00')
        self.assertRaises(ValidationError, a.finance.receive_recovery, adj, rec, '1.00')   # now closed


class BillingTests(Base):
    def test_payments_and_overpayment(self):
        a, bil = self.app, self.env.login('demo08')
        _, inv = self.env.active_policy()
        due = a.billing.get(bil, inv)['amount_due']
        a.billing.pay(bil, inv, 1000)
        self.assertRaises(ValidationError, a.billing.pay, bil, inv, due)          # would exceed balance
        a.billing.pay(bil, inv, due - 1000)
        self.assertEqual(a.billing.get(bil, inv)['status'], 'PAID')
        self.assertRaises(ValidationError, a.billing.pay, bil, inv, 1)

    def test_payment_plan_installments_in_order(self):
        a, bil = self.app, self.env.login('demo08')
        _, inv = self.env.active_policy()
        plan = a.finance.create_plan(bil, inv, 3)
        self.assertRaises(ValidationError, a.finance.create_plan, bil, inv, 3)
        inst = a.finance.installments(bil, plan)
        self.assertEqual(sum(i['amount'] for i in inst), a.billing.get(bil, inv)['amount_due'])
        self.assertRaises(ValidationError, a.billing.pay_installment, bil, inst[1]['inst_id'])
        for i in inst:
            a.billing.pay_installment(bil, i['inst_id'])
        self.assertEqual(a.billing.get(bil, inv)['status'], 'PAID')

    def test_refund_four_eyes(self):
        a, b1, b2, adm = self.app, self.env.login('demo08'), self.env.login('demo09'), self.env.login('demo05')
        _, inv = self.env.active_policy()
        a.billing.pay(b1, inv, 5000)
        self.assertRaises(ValidationError, a.finance.request_refund, b1, inv, 6000, 'too much')
        rid = a.finance.request_refund(b1, inv, 2000, 'customer overpaid')
        self.assertRaises(AccessDenied, a.finance.decide_refund, b1, rid, True)    # billing has no REFUND_APPROVE
        a.finance.decide_refund(adm, rid, True)
        self.assertEqual(a.billing.get(b1, inv)['amount_paid'], 3000)
        self.assertRaises(ValidationError, a.finance.decide_refund, adm, rid, True)

    def test_admin_cannot_approve_own_refund(self):
        a, adm = self.app, self.env.login('demo05')
        _, inv = self.env.active_policy()
        a.billing.pay(adm, inv, 5000)
        rid = a.finance.request_refund(adm, inv, 1000, 'self service')
        self.assertRaises(AccessDenied, a.finance.decide_refund, adm, rid, True)

    def test_commissions_accrue_once(self):
        a, bil = self.app, self.env.login('demo08')
        pol, _ = self.env.active_policy()
        a.finance.accrue_commissions(bil)
        self.assertEqual(a.finance.accrue_commissions(bil), 0)
        row = [c for c in a.finance.commissions(bil) if c['policy_id'] == pol][0]
        a.finance.mark_commission_paid(bil, row['commission_id'])
        self.assertRaises(ValidationError, a.finance.mark_commission_paid, bil, row['commission_id'])
        self.assertTrue(a.ledger.trial_balance(bil)['balanced'])

    def test_cession(self):
        a, uw = self.app, self.env.login('demo03')
        pol, _ = self.env.active_policy(si='290000.00')
        treaties = a.finance.treaties(uw)
        low = [t for t in treaties if t['retention'] == 30000000][0]
        self.assertRaises(ValidationError, a.finance.cede_policy, uw, pol, low['treaty_id'])    # SI below retention
        self.env.exec_sql('UPDATE pins_treaty SET retention = 1000000 WHERE treaty_id = ?', low['treaty_id'])
        try:
            a.finance.cede_policy(uw, pol, low['treaty_id'])
            self.assertRaises(ValidationError, a.finance.cede_policy, uw, pol, low['treaty_id'])
        finally:
            self.env.exec_sql('UPDATE pins_treaty SET retention = 30000000 WHERE treaty_id = ?', low['treaty_id'])
        self.assertTrue(a.ledger.trial_balance(self.env.login('demo08'))['balanced'])


class TransactionTests(Base):
    def test_failed_operation_leaves_no_partial_rows(self):
        a, bil = self.app, self.env.login('demo08')
        _, inv = self.env.active_policy()
        pays = self.env.sql('SELECT COUNT(*) FROM pins_invoice_payment')[0][0]
        ledger = self.env.sql('SELECT COUNT(*) FROM pins_ledger')[0][0]
        self.assertRaises(ValidationError, a.billing.pay, bil, inv, 10 ** 12)
        self.assertEqual(self.env.sql('SELECT COUNT(*) FROM pins_invoice_payment')[0][0], pays)
        self.assertEqual(self.env.sql('SELECT COUNT(*) FROM pins_ledger')[0][0], ledger)

    def test_ledger_failure_rolls_back_the_business_change(self):
        """Break the ledger CHECK so the post fails mid-transaction: the invoice update must roll back too."""
        a, bil = self.app, self.env.login('demo08')
        _, inv = self.env.active_policy()
        before = a.billing.get(bil, inv)['amount_paid']
        self.env.exec_sql('CREATE TRIGGER t_fail BEFORE INSERT ON pins_ledger BEGIN SELECT RAISE(ABORT, \'forced failure\'); END')
        try:
            self.assertRaises(sqlite3.Error, a.billing.pay, bil, inv, 1000)
        finally:
            self.env.exec_sql('DROP TRIGGER t_fail')
        self.assertEqual(a.billing.get(bil, inv)['amount_paid'], before)
        self.assertEqual(self.env.sql('SELECT COUNT(*) FROM pins_invoice_payment WHERE invoice_id = ? AND amount = 1000', inv)[0][0], 0)

    def test_rejections_and_denials_are_audited(self):
        n1 = self.audits('REQUEST', 'DENIED')
        self.assertRaises(AccessDenied, self.app.policies.cancel, self.env.login('demo01'), -1, 'x')
        self.assertEqual(self.audits('REQUEST', 'DENIED'), n1 + 1)
        n2 = self.audits('REQUEST', 'REJECTED')
        tok = self.env.login('demo01')
        name = self.env.unique('Aud')
        self.app.customers.create(tok, name, None, None, '1970-01-01')
        n2 = self.audits('REQUEST', 'REJECTED')
        # an in-transaction rejection (duplicate) is audited; a pre-transaction input check is not (see KNOWN_LIMITATIONS)
        self.assertRaises(ValidationError, self.app.customers.create, tok, name, None, None, '1970-01-01')
        self.assertEqual(self.audits('REQUEST', 'REJECTED'), n2 + 1)

    def test_no_password_in_audit(self):
        rows = self.env.sql("SELECT detail FROM pins_audit WHERE detail IS NOT NULL")
        for (d,) in rows:
            self.assertNotIn(support.PASSWORD, d)

    def test_ids_are_unique_across_concurrent_style_calls(self):
        ids = set()
        tok = self.env.login('demo01')
        for _ in range(10):
            ids.add(self.app.customers.create(tok, self.env.unique('Seq'), None, None, '1980-08-08'))
        self.assertEqual(len(ids), 10)


class AdminOpsTests(Base):
    def test_admin_only_operations(self):
        a, ag = self.app, self.env.login('demo01')
        for call in (lambda: a.admin.users(ag), lambda: a.admin.config(ag), lambda: a.audit.search(ag), lambda: a.jobs.run(ag, 'LEDGER_CHECK'),
                     lambda: a.admin.create_user(ag, 'newuser1', 'AGENT'), lambda: a.reports.csv(ag, 'POLICIES')):
            self.assertRaises(AccessDenied, call)

    def test_user_management(self):
        a, adm = self.app, self.env.login('demo05')
        name = 'tmp' + self.env.unique('')[-6:].replace(' ', '').lower()
        uid = a.admin.create_user(adm, name, 'AGENT')
        self.assertRaises(ValidationError, a.admin.create_user, adm, name, 'AGENT')
        self.assertRaises(ValidationError, a.admin.create_user, adm, 'Bad Name', 'AGENT')
        self.assertRaises(ValidationError, a.admin.create_user, adm, name + 'x', 'NOROLE')
        self.assertRaises(AccessDenied, a.auth.login, name, 'any-password-1')        # no password yet
        me = self.env.sql("SELECT user_id FROM pins_user WHERE username = 'demo05'")[0][0]
        self.assertRaises(ValidationError, a.admin.set_user_active, adm, me, False)
        a.admin.set_user_active(adm, uid, False)
        self.assertEqual(self.env.sql('SELECT active_flag FROM pins_user WHERE user_id = ?', uid)[0][0], 'N')

    def test_config_change_and_unknown_key(self):
        a, adm = self.app, self.env.login('demo05')
        self.assertRaises(ValidationError, a.admin.set_config, adm, 'no.such.key', '1')
        a.admin.set_config(adm, 'commission.bp', '1000')

    def test_jobs_run_and_log(self):
        a, adm = self.app, self.env.login('demo05')
        before = self.env.sql('SELECT COUNT(*) FROM pins_job_run')[0][0]
        for j in a.jobs.JOBS:
            a.jobs.run(adm, j)
        self.assertEqual(self.env.sql('SELECT COUNT(*) FROM pins_job_run')[0][0], before + len(a.jobs.JOBS))
        self.assertRaises(ValidationError, a.jobs.run, adm, 'NOPE')

    def test_expire_job_changes_only_overdue_active_policies(self):
        a, adm = self.app, self.env.login('demo05')
        pol, _ = self.env.active_policy()
        self.env.exec_sql("UPDATE pins_policy SET effective_date = '2000-01-01', expiry_date = '2000-12-31' WHERE policy_id = ?", pol)
        self.assertTrue(a.jobs.run(adm, 'EXPIRE_POLICIES') >= 1)
        self.assertEqual(a.policies.get(adm, pol)['status'], 'EXPIRED')

    def test_failed_job_is_logged(self):
        a, adm = self.app, self.env.login('demo05')
        self.env.exec_sql("INSERT INTO pins_ledger(entry_id,journal_id,account,debit,credit,ref_type,ref_id,posted_at) VALUES (1,1,'CASH',5,0,'TEST',1,'2012-01-01T00:00:00')")
        try:
            self.assertRaises(ValidationError, a.jobs.run, adm, 'LEDGER_CHECK')
            self.assertEqual(self.env.sql("SELECT status FROM pins_job_run WHERE job_name = 'LEDGER_CHECK' ORDER BY run_id DESC LIMIT 1")[0][0], 'FAILED')
        finally:
            self.env.exec_sql('DELETE FROM pins_ledger WHERE entry_id = 1')

    def test_documents(self):
        a, tok, adm = self.app, self.env.login('demo01'), self.env.login('demo05')
        pol = self.env.quote(self.env.prop(self.env.customer()))
        did = a.documents.upload(tok, pol, 'note.txt', 'text/plain', b'hello')
        self.assertEqual(a.documents.download(adm, did), ('note.txt', 'text/plain', b'hello'))
        self.assertEqual(len(a.documents.list(adm, pol)), 1)
        self.assertTrue(self.audits('DOCUMENT', 'VIEW') >= 1)
        self.assertRaises(ValidationError, a.documents.upload, tok, pol, '../evil.txt', 'text/plain', b'x')
        self.assertRaises(ValidationError, a.documents.upload, tok, pol, 'a.exe', 'application/x-msdownload', b'x')
        self.assertRaises(ValidationError, a.documents.upload, tok, pol, 'big.txt', 'text/plain', b'x' * (1024 * 1024 + 1))
        self.assertRaises(ValidationError, a.documents.upload, tok, pol, 'empty.txt', 'text/plain', b'')
        self.assertRaises(NotFound, a.documents.upload, tok, -1, 'a.txt', 'text/plain', b'x')

    def test_letters(self):
        a, tok = self.app, self.env.login('demo01')
        pol = self.env.quote(self.env.prop(self.env.customer()))
        a.admin.generate_letter(tok, pol, 'WELCOME')
        self.assertIn(pol, [r[0] for r in self.env.sql('SELECT policy_id FROM pins_correspondence')])
        self.assertRaises(ValidationError, a.admin.generate_letter, tok, pol, 'NOPE')

    def test_csv_report(self):
        a, adm = self.app, self.env.login('demo05')
        text = a.reports.csv(adm, 'POLICIES', 'ACTIVE')
        lines = text.strip().split('\r\n')
        self.assertTrue(lines[0].startswith('# generated'))
        self.assertEqual(lines[1], 'policy_no,status,sum_insured,premium,expiry')
        self.assertIn('no rows', a.reports.csv(adm, 'POLICIES', 'NOSUCHSTATUS'))
        self.assertRaises(ValidationError, a.reports.csv, adm, 'NOPE')
        self.assertTrue(self.audits('REPORT', 'EXPORT') >= 2)

    def test_dashboard_and_tasks(self):
        a, adm = self.app, self.env.login('demo05')
        d = a.admin.dashboard(adm)
        self.assertEqual(d['database'], 'OK')
        self.assertTrue(d['customers'] >= 15)
        tasks = a.admin.open_tasks(adm)
        if tasks:
            a.admin.complete_task(adm, tasks[0]['task_id'])
            self.assertRaises(NotFound, a.admin.complete_task, adm, tasks[0]['task_id'])

    def test_audit_search(self):
        a, adm = self.app, self.env.login('demo05')
        rows = a.audit.search(adm, entity='USER')
        self.assertTrue(rows and all(r['entity'] == 'USER' for r in rows))


class ToolSafetyTests(unittest.TestCase):
    def test_seed_refuses_non_demo_and_populated_databases(self):
        env = support.Env(customers=3)
        try:
            self.assertRaises(ValidationError, dbtool.seed, env.path)               # already populated
            plain = os.path.join(env.dir, 'plain.db')
            c = sqlite3.connect(plain)
            c.execute('CREATE TABLE t (x)')
            c.commit()
            c.close()
            for fn in (dbtool.seed, dbtool.provision):
                self.assertRaises(ValidationError, fn, plain)
            self.assertRaises(ValidationError, dbtool.reset, plain, dbtool.PHRASE)
            self.assertRaises(ValidationError, check_demo_database, os.path.join(env.dir, 'missing.db'))
            self.assertRaises(ValidationError, dbtool.init, env.path)               # exists
        finally:
            env.close()

    def test_reset_needs_exact_phrase(self):
        env = support.Env(customers=3)
        try:
            self.assertRaises(ValidationError, dbtool.reset, env.path, 'delete pins demo data')
            self.assertEqual(env.sql('SELECT COUNT(*) FROM pins_customer')[0][0], 3)
            dbtool.reset(env.path, dbtool.PHRASE)
            self.assertEqual(env.sql('SELECT COUNT(*) FROM pins_customer')[0][0], 0)
        finally:
            env.close()

    def test_provision_needs_env_password_and_app_refuses_non_demo(self):
        env = support.Env(customers=2)
        try:
            saved = os.environ.pop('PINS_DEMO_PASSWORD', None)
            try:
                self.assertRaises(ValidationError, dbtool.provision, env.path)
            finally:
                os.environ['PINS_DEMO_PASSWORD'] = saved or support.PASSWORD
            plain = os.path.join(env.dir, 'plain.db')
            sqlite3.connect(plain).close()
            self.assertRaises(ValidationError, App, plain)
        finally:
            env.close()

    def test_seed_volume_and_balanced_ledger(self):
        env = support.Env(customers=100)
        try:
            n = lambda t: env.sql('SELECT COUNT(*) FROM ' + t)[0][0]
            self.assertTrue(n('pins_customer') >= 100)
            self.assertTrue(n('pins_policy') >= 100)
            self.assertTrue(n('pins_user') >= 10)
            bad = env.sql('SELECT COUNT(*) FROM (SELECT journal_id FROM pins_ledger GROUP BY journal_id HAVING SUM(debit) <> SUM(credit))')[0][0]
            self.assertEqual(bad, 0)
        finally:
            env.close()


class RoutingTests(unittest.TestCase):
    def test_route_table_excludes_internals_and_rejects_unknown(self):
        env = support.Env(customers=2)
        try:
            routes = env.app.routes()
            for banned in ('customers/tx', 'ledger/post', 'billing/apply_payment', 'documents/upload', 'auth/login', 'auth/require'):
                self.assertNotIn(banned, routes)
            self.assertIn('policies/quote', routes)
            self.assertRaises(ValidationError, env.app.call, 'policies', '_event', None, {})
            self.assertRaises(ValidationError, env.app.call, 'nope', 'x', None, {})
            self.assertRaises(ValidationError, env.app.call, 'customers', 'search', env.login('demo01'), {'bogus': 1})
        finally:
            env.close()


if __name__ == '__main__':
    unittest.main()
