# -*- coding: utf-8 -*-
"""Wires the services together and exposes a whitelisted dispatch table used by the HTTP layer."""
from __future__ import print_function
import os

from .auth import AuthService
from .db import Db, check_demo_database
from .rules import ValidationError
from .services_core import CustomerService, LedgerService, PolicyService
from .services_money import BillingService, ClaimService, FinanceService
from .services_ops import AdminService, AuditService, DocumentService, JobService, ReportService

# Helpers that live on the service classes but are not business operations.
NOT_EXPOSED = frozenset(['tx', 'rd', 'rows', 'one', 'post', 'unbalanced_journals', 'totals_balanced', 'apply_payment',
                         'upload', 'download', 'csv', 'login', 'logout', 'search_limit', 'require'])


class App(object):
    def __init__(self, db_path):
        check_demo_database(db_path)
        self.db = Db(db_path)
        self.auth = AuthService(self.db)
        self.customers = CustomerService(self.db, self.auth)
        self.policies = PolicyService(self.db, self.auth)
        self.claims = ClaimService(self.db, self.auth)
        self.billing = BillingService(self.db, self.auth)
        self.finance = FinanceService(self.db, self.auth)
        self.ledger = LedgerService(self.db, self.auth)
        self.admin = AdminService(self.db, self.auth)
        self.documents = DocumentService(self.db, self.auth)
        self.reports = ReportService(self.db, self.auth)
        self.audit = AuditService(self.db, self.auth)
        self.jobs = JobService(self.db, self.auth)
        self.groups = {'customers': self.customers, 'policies': self.policies, 'claims': self.claims, 'billing': self.billing,
                       'finance': self.finance, 'ledger': self.ledger, 'admin': self.admin, 'documents': self.documents,
                       'audit': self.audit, 'jobs': self.jobs, 'auth': self.auth}

    def routes(self):
        """All callable '<group>/<method>' names. Used by the server and by the static route cross-check."""
        out = []
        for g, svc in sorted(self.groups.items()):
            for name in dir(svc):
                if name.startswith('_') or name in NOT_EXPOSED or name in ('db', 'auth'):
                    continue
                if callable(getattr(svc, name)):
                    out.append('%s/%s' % (g, name))
        return out

    def call(self, group, method, token, args):
        svc = self.groups.get(group)
        if svc is None or '%s/%s' % (group, method) not in self._route_set():
            raise ValidationError('Unknown operation %s/%s' % (group, method))
        try:
            return getattr(svc, method)(token, **args)
        except TypeError as e:
            if 'argument' in str(e):
                raise ValidationError('Bad arguments for %s/%s' % (group, method))
            raise

    _routes_cache = None

    def _route_set(self):
        if self._routes_cache is None:
            self._routes_cache = frozenset(self.routes())
        return self._routes_cache


def default_db_path():
    p = os.environ.get('PINS_DB_PATH')
    if not p:
        raise ValidationError('Set PINS_DB_PATH (see config/pins.ini.template)')
    return p
