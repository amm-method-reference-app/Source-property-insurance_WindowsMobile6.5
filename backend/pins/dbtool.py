# -*- coding: utf-8 -*-
"""Demo database tool:  python -m pins.dbtool init|seed|provision|reset  --db PATH

Every command except `init` refuses a database that lacks the exact demo marker. `seed` also refuses a database that already
holds users or customers. `reset` needs the typed phrase. Users are seeded WITHOUT passwords; `provision` sets them from the
PINS_DEMO_PASSWORD environment variable so no password is ever stored in source."""
from __future__ import print_function
import argparse
import datetime
import os
import random
import sqlite3
import sys

from .auth import set_password
from .db import DEMO_MARKER, check_demo_database, next_id, now_iso, scalar
from .rules import FinanceRules, LedgerRules, Rating, ValidationError, Validators

PHRASE = 'DELETE PINS DEMO DATA'
SCHEMA = os.path.join(os.path.dirname(__file__), '..', '..', 'db', '01_schema.sql')

ROLES = [('ADMIN', 'Administrator'), ('UNDERWRITER', 'Underwriter'), ('ADJUSTER', 'Claims adjuster'), ('BILLING', 'Billing clerk'), ('AGENT', 'Agent')]
PERMS = {
    'ADMIN': ['CUSTOMER_WRITE', 'POLICY_QUOTE', 'POLICY_BIND', 'POLICY_ADMIN', 'UW_DECIDE', 'CLAIM_WRITE', 'CLAIM_PAY', 'BILLING_WRITE', 'REPORT',
              'ADMIN', 'JOB_RUN', 'AUDIT_VIEW', 'UW_ADMIN', 'REFUND_APPROVE', 'LEDGER_VIEW'],
    'UNDERWRITER': ['POLICY_QUOTE', 'POLICY_BIND', 'UW_DECIDE', 'UW_ADMIN', 'REPORT'],
    'ADJUSTER': ['CLAIM_WRITE', 'CLAIM_PAY', 'REPORT'],
    'BILLING': ['BILLING_WRITE', 'REPORT', 'LEDGER_VIEW'],
    'AGENT': ['CUSTOMER_WRITE', 'POLICY_QUOTE'],
}
USERS = [('demo01', 'AGENT'), ('demo02', 'AGENT'), ('demo03', 'UNDERWRITER'), ('demo04', 'UNDERWRITER'), ('demo05', 'ADMIN'), ('demo06', 'ADJUSTER'),
         ('demo07', 'ADJUSTER'), ('demo08', 'BILLING'), ('demo09', 'BILLING'), ('demo10', 'AGENT'), ('demo11', 'UNDERWRITER'), ('demo12', 'ADJUSTER')]
TEMPLATES = [('WELCOME', 'Welcome', 'Dear {{customer}}, welcome. Your policy {{policy_no}} carries a premium of {{premium}}.'),
             ('RENEWAL', 'Renewal notice', 'Dear {{customer}}, policy {{policy_no}} is due for renewal. Current premium {{premium}}.'),
             ('CANCEL', 'Cancellation', 'Dear {{customer}}, policy {{policy_no}} has been cancelled.')]
FIRST = ['Alex', 'Blair', 'Casey', 'Dana', 'Eden', 'Frankie', 'Gale', 'Harper', 'Indy', 'Jules', 'Kai', 'Lane', 'Morgan', 'Noel', 'Oakley', 'Parker', 'Quinn', 'Reese', 'Sage', 'Tate']
LAST = ['Ashford', 'Brightwater', 'Calloway', 'Dunmore', 'Eastwick', 'Fairbanks', 'Glenmoor', 'Hartwell', 'Ironwood', 'Kingsley', 'Larkspur', 'Montrose']
CITIES = [('Riverton', 'N1'), ('Lakeside', 'N2'), ('Hillcrest', 'S1'), ('Baymouth', 'S2'), ('Stonebridge', 'E1'), ('Pinehurst', 'W1')]


def _connect(path):
    c = sqlite3.connect(path, timeout=15, isolation_level=None)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA foreign_keys = ON')
    return c


def init(path):
    if os.path.exists(path):
        raise ValidationError('Refusing to initialise: %s already exists (use reset, with the typed phrase)' % path)
    if path.startswith('\\\\') or '://' in path:
        raise ValidationError('Refusing a network or URL database path')
    folder = os.path.dirname(os.path.abspath(path))
    if not os.path.isdir(folder):
        os.makedirs(folder)
    with open(SCHEMA, 'rb') as f:
        script = f.read().decode('utf-8')
    c = sqlite3.connect(path)
    try:
        c.executescript(script)
        c.commit()
    finally:
        c.close()
    print('Initialised demo database %s' % path)


def _ledger(c, ref_type, ref_id, memo, lines, when):
    LedgerRules.require_balanced(lines)
    j = next_id(c)
    for a, d, cr in lines:
        c.execute('INSERT INTO pins_ledger(entry_id,journal_id,account,debit,credit,ref_type,ref_id,memo,posted_at) VALUES (?,?,?,?,?,?,?,?,?)',
                  (next_id(c), j, a, d, cr, ref_type, ref_id, memo, when))


def seed(path, customers=120, seed_value=20121231):
    check_demo_database(path)
    c = _connect(path)
    rnd = random.Random(seed_value)
    today = datetime.date.today()
    stamp = now_iso()
    try:
        if scalar(c, 'SELECT COUNT(*) FROM pins_user') or scalar(c, 'SELECT COUNT(*) FROM pins_customer'):
            raise ValidationError('Refusing to seed: the database already holds users or customers')
        c.execute('BEGIN IMMEDIATE')
        for r in ROLES:
            c.execute('INSERT INTO pins_role VALUES (?,?)', r)
        for role, plist in PERMS.items():
            for p in plist + ['CUSTOMER_READ']:
                c.execute('INSERT INTO pins_permission VALUES (?,?)', (role, p))
        user_ids = {}
        for name, role in USERS:
            uid = next_id(c)
            user_ids[name] = uid
            c.execute('INSERT INTO pins_user(user_id,username,role_code) VALUES (?,?,?)', (uid, name, role))
        for t in TEMPLATES:
            c.execute('INSERT INTO pins_template VALUES (?,?,?)', t)
        for name, ret, bp in (('Property Quota Share', 30000000, 4000), ('Property Excess Layer', 60000000, 7500)):
            c.execute('INSERT INTO pins_treaty(treaty_id,name,retention,cession_bp) VALUES (?,?,?,?)', (next_id(c), name, ret, bp))
        c.execute('INSERT INTO pins_moratorium(moratorium_id,region_code,start_date,end_date,reason) VALUES (?,?,?,?,?)',
                  (next_id(c), 'W1', (today + datetime.timedelta(days=200)).isoformat(), (today + datetime.timedelta(days=230)).isoformat(), 'Synthetic wildfire-season hold'))
        agents = [user_ids[n] for n, r in USERS if r == 'AGENT']
        adjusters = [user_ids[n] for n, r in USERS if r == 'ADJUSTER']
        counts = {'policies': 0, 'claims': 0, 'invoices': 0}
        for i in range(customers):
            cid = next_id(c)
            name = '%s %s' % (FIRST[i % len(FIRST)], LAST[(i * 7 + i // 20) % len(LAST)])
            dob = datetime.date(1950 + rnd.randint(0, 45), rnd.randint(1, 12), rnd.randint(1, 28)).isoformat()
            c.execute('INSERT INTO pins_customer(customer_id,customer_ref,full_name,email,phone,dob,created_at) VALUES (?,?,?,?,?,?,?)',
                      (cid, 'C%06d' % (i + 1), name, 'customer%03d@example.invalid' % (i + 1), '555-01%02d' % (i % 100), dob, stamp))
            city, region = CITIES[i % len(CITIES)]
            year = rnd.randint(1925, 2011)
            repl = rnd.randint(150, 900) * 100000
            prop = next_id(c)
            c.execute('INSERT INTO pins_property VALUES (?,?,?,?,?,?,?,?,?)',
                      (prop, cid, '%d Synthetic Street' % (100 + i), city, region, year, rnd.choice(['WOOD', 'BRICK', 'CONCRETE', 'STEEL']), repl, 'Y' if rnd.random() < 0.15 else 'N'))
            for k in range(1 if i % 5 else 2):
                if i % 7 == 0 and k == 1:
                    continue
                pr = c.execute('SELECT year_built, construction, flood_zone, replacement_value FROM pins_property WHERE property_id = ?', (prop,)).fetchone()
                si = pr['replacement_value'] * rnd.randint(80, 100) // 100
                ded = si * rnd.choice([0, 1, 2]) // 100
                rate = Rating.rate(si, ded, pr['construction'], pr['year_built'], today.year, pr['flood_zone'] == 'Y', 50000000)
                roll = rnd.random()
                status = 'ACTIVE' if roll < 0.62 else ('QUOTE' if roll < 0.72 else ('REFERRED' if roll < 0.78 else ('CANCELLED' if roll < 0.86 else ('EXPIRED' if roll < 0.93 else 'BOUND'))))
                if status == 'EXPIRED':
                    eff = today - datetime.timedelta(days=rnd.randint(380, 700))
                else:
                    eff = today - datetime.timedelta(days=rnd.randint(5, 330))
                exp = datetime.date(eff.year + 1, eff.month, min(eff.day, 28))
                pid = next_id(c)
                c.execute('INSERT INTO pins_policy(policy_id,policy_no,customer_id,property_id,status,sum_insured,deductible,premium,effective_date,expiry_date,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                          (pid, 'P%08d' % pid, cid, prop, status, si, ded, rate.premium, eff.isoformat(), exp.isoformat(), stamp))
                c.execute('INSERT INTO pins_policy_event VALUES (?,?,?,?,?)', (next_id(c), pid, 'SEEDED', status, stamp))
                counts['policies'] += 1
                if status == 'REFERRED':
                    c.execute('INSERT INTO pins_task(task_id,title,related_policy,due_date) VALUES (?,?,?,?)', (next_id(c), 'Underwriting referral for policy %d' % pid, pid, (today + datetime.timedelta(days=3)).isoformat()))
                if status in ('ACTIVE', 'EXPIRED', 'CANCELLED', 'BOUND') and rate.premium > 0:
                    inv = next_id(c)
                    due = eff + datetime.timedelta(days=30)
                    paid = rate.premium if status != 'BOUND' and rnd.random() < 0.7 else (rate.premium // 2 if rnd.random() < 0.5 else 0)
                    ist = 'PAID' if paid == rate.premium else ('OVERDUE' if due < today else 'OPEN')
                    c.execute('INSERT INTO pins_invoice VALUES (?,?,?,?,?,?)', (inv, pid, rate.premium, paid, due.isoformat(), ist))
                    counts['invoices'] += 1
                    _ledger(c, 'INVOICE', inv, 'premium billed', LedgerRules.pair(LedgerRules.RECEIVABLE, LedgerRules.REVENUE, rate.premium), stamp)
                    if paid:
                        c.execute('INSERT INTO pins_invoice_payment VALUES (?,?,?,?)', (next_id(c), inv, paid, stamp))
                        _ledger(c, 'PAYMENT', inv, 'premium received', LedgerRules.pair(LedgerRules.CASH, LedgerRules.RECEIVABLE, paid), stamp)
                if status == 'ACTIVE' and rnd.random() < 0.4:
                    cl = next_id(c)
                    reserve = si * rnd.randint(2, 20) // 100
                    cst = rnd.choice(['OPEN', 'OPEN', 'INVESTIGATE', 'SETTLED', 'CLOSED'])
                    pay = reserve // 2 if cst in ('SETTLED', 'CLOSED') else 0
                    loss = max(eff, today - datetime.timedelta(days=rnd.randint(1, 120)))
                    c.execute('INSERT INTO pins_claim(claim_id,claim_no,policy_id,loss_date,description,status,reserve_amt,paid_amt,adjuster_id,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)',
                              (cl, 'CL%08d' % cl, pid, loss.isoformat(), 'Synthetic loss event', cst, 0 if cst == 'CLOSED' else reserve, pay, rnd.choice(adjusters), stamp))
                    counts['claims'] += 1
                    if pay:
                        c.execute('INSERT INTO pins_claim_payment VALUES (?,?,?,?,?)', (next_id(c), cl, pay, rnd.choice(adjusters), stamp))
                        _ledger(c, 'CLAIM', cl, 'claim paid', LedgerRules.pair(LedgerRules.CLAIMS_PAID, LedgerRules.CASH, pay), stamp)
                if status == 'ACTIVE' and rate.premium > 0 and rnd.random() < 0.5:
                    com = FinanceRules.commission(rate.premium, 1000)
                    c.execute('INSERT INTO pins_commission(commission_id,policy_id,agent_id,amount) VALUES (?,?,?,?)', (next_id(c), pid, rnd.choice(agents), com))
                    if com > 0:
                        _ledger(c, 'COMMISSION', pid, 'commission accrued', LedgerRules.pair(LedgerRules.COMMISSION_EXPENSE, LedgerRules.COMMISSION_PAYABLE, com), stamp)
        for u in list(user_ids.values())[:6]:
            c.execute('INSERT INTO pins_notification(notif_id,user_id,message,created_at) VALUES (?,?,?,?)', (next_id(c), u, 'Welcome to the synthetic PINS demo', stamp))
        c.execute('INSERT INTO pins_audit(audit_id,user_id,entity,entity_id,action,outcome,detail,at_ts) VALUES (?,?,?,?,?,?,?,?)',
                  (next_id(c), None, 'DATABASE', None, 'SEED', 'OK', '%d customers' % customers, stamp))
        c.execute('COMMIT')
        print('Seeded %d customers, %s (users have no passwords yet: run provision)' % (customers, counts))
    except Exception:
        try:
            c.execute('ROLLBACK')
        except sqlite3.Error:
            pass
        raise
    finally:
        c.close()


def provision(path):
    check_demo_database(path)
    pw = os.environ.get('PINS_DEMO_PASSWORD')
    if not pw:
        raise ValidationError('Set the PINS_DEMO_PASSWORD environment variable (not stored anywhere)')
    Validators.password_strength(pw)
    c = _connect(path)
    try:
        c.execute('BEGIN IMMEDIATE')
        n = 0
        for r in c.execute('SELECT user_id FROM pins_user WHERE pw_hash IS NULL').fetchall():
            set_password(c, r['user_id'], pw)
            n += 1
        c.execute('COMMIT')
        print('Provisioned passwords for %d users' % n)
    except Exception:
        try:
            c.execute('ROLLBACK')
        except sqlite3.Error:
            pass
        raise
    finally:
        c.close()


def reset(path, phrase):
    check_demo_database(path)
    if phrase is None:
        try:
            ask = raw_input          # noqa: F821  (Python 2)
        except NameError:
            ask = input
        phrase = ask('Type %s to delete the demo database: ' % PHRASE)
    if phrase != PHRASE:
        raise ValidationError('Typed phrase does not match; nothing was deleted')
    os.remove(path)
    init(path)


def main(argv=None):
    ap = argparse.ArgumentParser(prog='pins.dbtool')
    ap.add_argument('command', choices=['init', 'seed', 'provision', 'reset'])
    ap.add_argument('--db', default=os.environ.get('PINS_DB_PATH'))
    ap.add_argument('--customers', type=int, default=120)
    ap.add_argument('--phrase', default=None)
    a = ap.parse_args(argv)
    if not a.db:
        print('error: pass --db or set PINS_DB_PATH', file=sys.stderr)
        return 2
    try:
        if a.command == 'init':
            init(a.db)
        elif a.command == 'seed':
            seed(a.db, a.customers)
        elif a.command == 'provision':
            provision(a.db)
        else:
            reset(a.db, a.phrase)
    except ValidationError as e:
        print('REFUSED: %s' % e, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
