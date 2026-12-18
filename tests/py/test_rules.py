# -*- coding: utf-8 -*-
"""Pure business-rule tests: no database."""
from __future__ import print_function
import datetime
import unittest

import support  # noqa: F401  (sets sys.path)
from pins.rules import (AccessDenied, ClaimStatus, FinanceRules, LedgerRules, Money, PolicyStatus, Rating, ValidationError, Validators,
                        add_months, as_cents, parse_date)


class MoneyTests(unittest.TestCase):
    def test_parse_and_format(self):
        self.assertEqual(Money.parse('1,234.5'), 123450)
        self.assertEqual(Money.parse('0.07'), 7)
        self.assertEqual(Money.format(123450), '1234.50')
        self.assertEqual(Money.format(-5), '-0.05')

    def test_rejects_garbage(self):
        for bad in ('', 'abc', '1.234', '-5', '1e3', None):
            self.assertRaises(ValidationError, Money.parse, bad)

    def test_positive_only_integers(self):
        self.assertRaises(ValidationError, Money.require_positive, 0)
        self.assertRaises(ValidationError, Money.require_positive, 1.5)
        self.assertRaises(ValidationError, Money.require_positive, True)

    def test_as_cents(self):
        self.assertEqual(as_cents(500), 500)
        self.assertEqual(as_cents('5.00'), 500)
        self.assertRaises(ValidationError, as_cents, 5.5)
        self.assertRaises(ValidationError, as_cents, None)

    def test_basis_points_rounds_down(self):
        self.assertEqual(Money.basis_points(999, 1000), 99)


class DateTests(unittest.TestCase):
    def test_add_months_clamps(self):
        self.assertEqual(add_months(datetime.date(2011, 1, 31), 1), datetime.date(2011, 2, 28))
        self.assertEqual(add_months(datetime.date(2012, 2, 29), 12), datetime.date(2013, 2, 28))

    def test_parse_date(self):
        self.assertEqual(parse_date('2012-12-31'), datetime.date(2012, 12, 31))
        self.assertRaises(ValidationError, parse_date, '31/12/2012')
        self.assertRaises(ValidationError, parse_date, None)


class ValidatorTests(unittest.TestCase):
    def test_text(self):
        self.assertEqual(Validators.require_text('  hi ', 'X', 5), 'hi')
        self.assertRaises(ValidationError, Validators.require_text, '   ', 'X', 5)
        self.assertRaises(ValidationError, Validators.require_text, 'toolong', 'X', 3)
        self.assertIsNone(Validators.optional_text('', 'X', 5))

    def test_file_names(self):
        self.assertEqual(Validators.safe_file_name('policy 1.txt'), 'policy 1.txt')
        for bad in ('../x.txt', 'a/b.txt', 'a\\b.txt', 'x..y', 'bad;name'):
            self.assertRaises(ValidationError, Validators.safe_file_name, bad)

    def test_password_strength(self):
        Validators.password_strength('abcdefghi1')
        for bad in ('short1', 'allletterslong', '1234567890'):
            self.assertRaises(ValidationError, Validators.password_strength, bad)

    def test_csv_escaping_and_formula_guard(self):
        self.assertEqual(Validators.csv_cell('a,b'), '"a,b"')
        self.assertEqual(Validators.csv_cell('say "hi"'), '"say ""hi"""')
        self.assertEqual(Validators.csv_cell('=1+1'), "'=1+1")
        self.assertEqual(Validators.csv_cell(None), '')

    def test_loss_date(self):
        e, x, t = datetime.date(2012, 1, 1), datetime.date(2013, 1, 1), datetime.date(2012, 6, 1)
        Validators.loss_within_term(datetime.date(2012, 3, 1), e, x, t)
        self.assertRaises(ValidationError, Validators.loss_within_term, datetime.date(2011, 12, 31), e, x, t)
        self.assertRaises(ValidationError, Validators.loss_within_term, datetime.date(2012, 7, 1), e, x, t)

    def test_claim_payment_limits(self):
        Validators.claim_payment(100, 500, 1000, False)
        self.assertRaises(ValidationError, Validators.claim_payment, 600, 500, 1000, True)
        self.assertRaises(AccessDenied, Validators.claim_payment, 1500, 5000, 1000, False)
        Validators.claim_payment(1500, 5000, 1000, True)


class StatusTests(unittest.TestCase):
    def test_policy_machine(self):
        self.assertTrue(PolicyStatus.can('QUOTE', 'BOUND'))
        self.assertTrue(PolicyStatus.can('CANCELLED', 'ACTIVE'))
        self.assertFalse(PolicyStatus.can('EXPIRED', 'ACTIVE'))
        self.assertFalse(PolicyStatus.can('ACTIVE', 'QUOTE'))
        self.assertRaises(ValidationError, PolicyStatus.require, 'BOUND', 'QUOTE')

    def test_claim_machine(self):
        self.assertTrue(ClaimStatus.can('OPEN', 'SETTLED'))
        self.assertFalse(ClaimStatus.can('CLOSED', 'OPEN'))
        self.assertFalse(ClaimStatus.can('OPEN', 'CLOSED'))
        self.assertTrue(ClaimStatus.is_payable('SETTLED'))
        self.assertFalse(ClaimStatus.is_workable('SETTLED'))

    def test_every_status_has_a_table_row(self):
        self.assertEqual(sorted(PolicyStatus.TABLE), sorted(PolicyStatus.ALL))
        self.assertEqual(sorted(ClaimStatus.TABLE), sorted(ClaimStatus.ALL))


class RatingTests(unittest.TestCase):
    def test_base_premium(self):
        # 100,000.00 = 10,000,000 cents; 35bp = 35,000; BRICK 100%; age 21-40 => 100%; deductible 0 => 100%
        r = Rating.rate(10000000, 0, 'BRICK', 2000, 2012, False, 50000000)
        self.assertEqual(r.premium, 35000)
        self.assertFalse(r.referral)

    def test_factors_move_the_premium(self):
        base = Rating.rate(10000000, 0, 'BRICK', 2000, 2012, False, 50000000).premium
        self.assertTrue(Rating.rate(10000000, 0, 'WOOD', 2000, 2012, False, 50000000).premium > base)
        self.assertTrue(Rating.rate(10000000, 0, 'STEEL', 2000, 2012, False, 50000000).premium < base)
        self.assertTrue(Rating.rate(10000000, 0, 'BRICK', 2000, 2012, True, 50000000).premium > base)
        self.assertTrue(Rating.rate(10000000, 300000, 'BRICK', 2000, 2012, False, 50000000).premium < base)

    def test_referral_rules(self):
        self.assertTrue(Rating.rate(50000000, 0, 'BRICK', 2000, 2012, False, 50000000).referral)
        self.assertTrue(Rating.rate(1000000, 0, 'BRICK', 1900, 2012, True, 50000000).referral)
        self.assertFalse(Rating.rate(1000000, 0, 'BRICK', 1900, 2012, False, 50000000).referral)

    def test_bad_inputs(self):
        self.assertRaises(ValidationError, Rating.rate, 1000000, 0, 'STRAW', 2000, 2012, False, 1)
        self.assertRaises(ValidationError, Rating.rate, 1000000, 1000000, 'BRICK', 2000, 2012, False, 9999999)
        self.assertRaises(ValidationError, Rating.rate, 1000000, 0, 'BRICK', 2100, 2012, False, 9999999)


class LedgerRuleTests(unittest.TestCase):
    def test_balanced_pair(self):
        LedgerRules.require_balanced(LedgerRules.pair('CASH', 'PREMIUM_REVENUE', 100))

    def test_rejections(self):
        self.assertRaises(ValidationError, LedgerRules.require_balanced, [('CASH', 100, 0), ('PREMIUM_REVENUE', 0, 99)])
        self.assertRaises(ValidationError, LedgerRules.require_balanced, [('CASH', 100, 0)])
        self.assertRaises(ValidationError, LedgerRules.require_balanced, [('NOPE', 100, 0), ('CASH', 0, 100)])
        self.assertRaises(ValidationError, LedgerRules.require_balanced, [('CASH', 100, 100), ('CASH', 0, 0)])

    def test_natural_balance(self):
        self.assertEqual(LedgerRules.natural_balance('CASH', 100, 30), 70)
        self.assertEqual(LedgerRules.natural_balance('PREMIUM_REVENUE', 30, 100), 70)


class FinanceRuleTests(unittest.TestCase):
    def test_installments_sum_exactly(self):
        for total, n in ((100, 3), (1001, 7), (12, 12)):
            parts = FinanceRules.split_installments(total, n)
            self.assertEqual(sum(parts), total)
            self.assertEqual(len(parts), n)
            self.assertTrue(max(parts) - min(parts) <= 1)
        self.assertRaises(ValidationError, FinanceRules.split_installments, 100, 1)
        self.assertRaises(ValidationError, FinanceRules.split_installments, 5, 6)

    def test_cession(self):
        self.assertEqual(FinanceRules.cede(10000, 100, 20000, 5000), (0, 0))
        si, prem = FinanceRules.cede(100000, 1000, 20000, 5000)
        self.assertEqual((si, prem), (40000, 400))

    def test_refund_checks(self):
        FinanceRules.check_refund(50, 100, 0, 1000)
        self.assertRaises(ValidationError, FinanceRules.check_refund, 60, 100, 50, 1000)
        self.assertRaises(ValidationError, FinanceRules.check_refund, 500, 1000, 0, 400)

    def test_recovery_receipt(self):
        FinanceRules.check_recovery_receipt(100, 40, 60)
        self.assertRaises(ValidationError, FinanceRules.check_recovery_receipt, 100, 40, 61)

    def test_template_render(self):
        self.assertEqual(FinanceRules.render('Hi {{ name }}!', {'name': 'Sam'}), 'Hi Sam!')
        self.assertRaises(ValidationError, FinanceRules.render, 'Hi {{nope}}', {})
        self.assertRaises(ValidationError, FinanceRules.render, 'Hi {{name', {'name': 'x'})

    def test_commission(self):
        self.assertEqual(FinanceRules.commission(10000, 1000), 1000)
        self.assertRaises(ValidationError, FinanceRules.commission, -1, 1000)


if __name__ == '__main__':
    unittest.main()
