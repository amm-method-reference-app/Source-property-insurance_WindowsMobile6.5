# -*- coding: utf-8 -*-
"""Test fixture: builds a private demo database (init + seed + provision) in a temp folder. No fixed generated ids anywhere."""
from __future__ import print_function
import datetime
import os
import shutil
import sqlite3
import sys
import tempfile
import uuid

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.abspath(os.path.join(HERE, '..', '..', 'backend')))
sys.dont_write_bytecode = True

from pins import dbtool                      # noqa: E402
from pins.app import App                     # noqa: E402

PASSWORD = 'Test-Only-Pw-2012'               # generated for tests, never used outside the throw-away database


class Env(object):
    def __init__(self, customers=15):
        self.dir = tempfile.mkdtemp(prefix='pins-test-')
        self.path = os.path.join(self.dir, 'demo.db')
        os.environ['PINS_DEMO_PASSWORD'] = PASSWORD
        dbtool.init(self.path)
        dbtool.seed(self.path, customers=customers)
        dbtool.provision(self.path)
        self.app = App(self.path)

    def close(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    # ---- helpers
    def login(self, user):
        return self.app.auth.login(user, PASSWORD).token

    def sql(self, query, *args):
        c = sqlite3.connect(self.path)
        try:
            return c.execute(query, args).fetchall()
        finally:
            c.close()

    def exec_sql(self, query, *args):
        c = sqlite3.connect(self.path)
        try:
            c.execute(query, args)
            c.commit()
        finally:
            c.close()

    def unique(self, prefix='Tst'):
        return '%s %s' % (prefix, uuid.uuid4().hex[:10])

    def customer(self, token=None):
        a = self.app
        token = token or self.login('demo01')
        cid = a.customers.create(token, self.unique('Cust'), 'x@example.invalid', '555-0100', '1975-05-05')
        return cid

    def prop(self, cid, token=None, value='300000.00', region='N1', year=1990, flood=False):
        token = token or self.login('demo01')
        return self.app.customers.add_property(token, cid, '9 Test Road', 'Riverton', region, year, 'BRICK', value, flood)

    def quote(self, pid, token=None, si='250000.00', ded='2500.00', days_ago=30):
        token = token or self.login('demo01')
        eff = (datetime.date.today() - datetime.timedelta(days=days_ago)).isoformat()
        return self.app.policies.quote(token, pid, si, ded, eff)

    def active_policy(self, si='250000.00'):
        """Returns (policy_id, invoice_id) for a brand-new ACTIVE policy with an open invoice."""
        a = self.app
        uw = self.login('demo03')
        pol = self.quote(self.prop(self.customer()), si=si)
        a.policies.bind(uw, pol)
        a.policies.activate(uw, pol)
        inv = a.policies.get(self.login('demo05'), pol)['invoiceId']
        return pol, inv
