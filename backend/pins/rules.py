# -*- coding: utf-8 -*-
"""Pure business rules. No database, no web framework, no clock except where a date is passed in.

Source level: the Python 2.7 / 3.x common subset (no f-strings, annotations, nonlocal, keyword-only arguments).
Money is always an integer number of cents.
"""
from __future__ import print_function
import datetime
import re


class PinsError(Exception):
    """Base of every error the services raise on purpose. `status` is the HTTP status the API maps it to."""
    status = 400
    code = 'error'


class ValidationError(PinsError):
    status = 400
    code = 'validation'


class NotFound(ValidationError):
    status = 404
    code = 'not_found'


class AccessDenied(PinsError):
    status = 403
    code = 'denied'


class AuthRequired(AccessDenied):
    status = 401
    code = 'auth_required'


# ---------------------------------------------------------------------------------------------------- money
class Money(object):
    _AMOUNT = re.compile(r'^\d{1,13}(\.\d{1,2})?$')

    @staticmethod
    def parse(text):
        if text is None:
            raise ValidationError('Amount is required')
        t = str(text).strip().replace(',', '')
        if not Money._AMOUNT.match(t):
            raise ValidationError('Invalid amount: %s' % t)
        whole, _, frac = t.partition('.')
        return int(whole) * 100 + int((frac + '00')[:2])

    @staticmethod
    def format(cents):
        sign = '-' if cents < 0 else ''
        c = abs(int(cents))
        return '%s%d.%02d' % (sign, c // 100, c % 100)

    @staticmethod
    def require_positive(cents):
        if not isinstance(cents, int) or isinstance(cents, bool):
            raise ValidationError('Amount must be a whole number of cents')
        if cents <= 0:
            raise ValidationError('Amount must be greater than zero')
        return cents

    @staticmethod
    def basis_points(cents, bp):
        """cents * bp / 10000, rounded down."""
        return cents * bp // 10000


def as_cents(value, label='Amount'):
    """Accepts an int (cents) or a decimal string from the UI. JSON numbers with a fraction are refused."""
    if isinstance(value, bool):
        raise ValidationError('%s is invalid' % label)
    if isinstance(value, int):
        return value
    if isinstance(value, str) or type(value).__name__ == 'unicode':
        return Money.parse(value)
    raise ValidationError('%s is required' % label)


# ---------------------------------------------------------------------------------------------------- dates
def parse_date(text, label='Date'):
    if isinstance(text, datetime.date):
        return text
    try:
        return datetime.datetime.strptime(str(text).strip(), '%Y-%m-%d').date()
    except (ValueError, TypeError):
        raise ValidationError('%s must be a date in YYYY-MM-DD form' % label)


def add_months(d, months):
    y = d.year + (d.month - 1 + months) // 12
    m = (d.month - 1 + months) % 12 + 1
    last = [31, 29 if (y % 4 == 0 and (y % 100 != 0 or y % 400 == 0)) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    return datetime.date(y, m, min(d.day, last))


# ---------------------------------------------------------------------------------------------------- validators
class Validators(object):
    USER = re.compile(r'^[a-z][a-z0-9_]{2,29}$')
    FILE = re.compile(r'^[A-Za-z0-9._ -]+$')
    MAX_UPLOAD = 1024 * 1024
    CONTENT_TYPES = ('text/plain', 'application/pdf')

    @staticmethod
    def require_text(v, label, maxlen):
        if v is None or not str(v).strip():
            raise ValidationError('%s is required' % label)
        t = str(v).strip() if not type(v).__name__ == 'unicode' else v.strip()
        if len(t) > maxlen:
            raise ValidationError('%s is longer than %d characters' % (label, maxlen))
        return t

    @staticmethod
    def optional_text(v, label, maxlen):
        if v is None or not str(v).strip():
            return None
        return Validators.require_text(v, label, maxlen)

    @staticmethod
    def username(v):
        t = Validators.require_text(v, 'User name', 30)
        if not Validators.USER.match(t):
            raise ValidationError('User name must be lower-case letters, digits or underscore, 3-30 characters')
        return t

    @staticmethod
    def safe_file_name(name):
        n = Validators.require_text(name, 'File name', 100)
        if '/' in n or '\\' in n or '..' in n or not Validators.FILE.match(n):
            raise ValidationError('Unsafe file name')
        return n

    @staticmethod
    def password_strength(pw):
        if pw is None or len(pw) < 10:
            raise ValidationError('Password must be at least 10 characters')
        if not any(ch.isdigit() for ch in pw) or not any(ch.isalpha() for ch in pw):
            raise ValidationError('Password must contain letters and digits')

    @staticmethod
    def csv_cell(v):
        """RFC 4180 quoting plus a spreadsheet formula-injection guard."""
        if v is None:
            return ''
        s = str(v) if not type(v).__name__ == 'unicode' else v
        if s and s[0] in '=+-@':
            s = "'" + s
        if any(ch in s for ch in ',"\r\n'):
            s = '"' + s.replace('"', '""') + '"'
        return s

    @staticmethod
    def date_order(start, end):
        if not end > start:
            raise ValidationError('End date must be after the start date')

    @staticmethod
    def loss_within_term(loss, effective, expiry, today):
        if loss is None:
            raise ValidationError('Loss date is required')
        if loss < effective or loss > expiry:
            raise ValidationError('Loss date is outside the policy term')
        if loss > today:
            raise ValidationError('Loss date cannot be in the future')

    @staticmethod
    def claim_payment(amount, reserve, approval_limit, can_approve):
        Money.require_positive(amount)
        if amount > reserve:
            raise ValidationError('Payment exceeds outstanding reserve')
        if amount > approval_limit and not can_approve:
            raise AccessDenied('Payment above approval limit needs an administrator')


# ---------------------------------------------------------------------------------------------------- status machines
class _Machine(object):
    TABLE = {}

    @classmethod
    def can(cls, frm, to):
        return to in cls.TABLE.get(frm, ())

    @classmethod
    def require(cls, frm, to):
        if not cls.can(frm, to):
            raise ValidationError('Illegal %s status change %s -> %s' % (cls.NAME, frm, to))


class PolicyStatus(_Machine):
    NAME = 'policy'
    ALL = ('QUOTE', 'REFERRED', 'BOUND', 'ACTIVE', 'CANCELLED', 'EXPIRED')
    TABLE = {
        'QUOTE': ('REFERRED', 'BOUND', 'CANCELLED'),
        'REFERRED': ('QUOTE', 'CANCELLED'),
        'BOUND': ('ACTIVE', 'CANCELLED'),
        'ACTIVE': ('CANCELLED', 'EXPIRED'),
        'CANCELLED': ('ACTIVE',),
        'EXPIRED': (),
    }


class ClaimStatus(_Machine):
    NAME = 'claim'
    ALL = ('OPEN', 'INVESTIGATE', 'SETTLED', 'CLOSED', 'DENIED')
    TABLE = {
        'OPEN': ('INVESTIGATE', 'SETTLED', 'DENIED'),
        'INVESTIGATE': ('SETTLED', 'DENIED'),
        'SETTLED': ('CLOSED',),
        'DENIED': ('CLOSED',),
        'CLOSED': (),
    }
    PAYABLE = ('OPEN', 'INVESTIGATE', 'SETTLED')
    WORKABLE = ('OPEN', 'INVESTIGATE')

    @classmethod
    def is_payable(cls, s):
        return s in cls.PAYABLE

    @classmethod
    def is_workable(cls, s):
        return s in cls.WORKABLE


# ---------------------------------------------------------------------------------------------------- rating
class RatingResult(object):
    def __init__(self, premium, referral, reason):
        self.premium = premium
        self.referral = referral
        self.reason = reason


class Rating(object):
    BASE_RATE_BP = 35
    CONSTRUCTION = {'WOOD': 130, 'BRICK': 100, 'CONCRETE': 90, 'STEEL': 85}

    @staticmethod
    def construction_factor(c):
        if c not in Rating.CONSTRUCTION:
            raise ValidationError('Unknown construction type: %s' % c)
        return Rating.CONSTRUCTION[c]

    @staticmethod
    def age_factor(year_built, current_year):
        age = current_year - year_built
        if age < 0:
            raise ValidationError('Year built is in the future')
        if age <= 10:
            return 90
        if age <= 40:
            return 100
        if age <= 70:
            return 115
        return 135

    @staticmethod
    def deductible_credit(deductible, sum_insured):
        if deductible < 0 or deductible >= sum_insured:
            raise ValidationError('Deductible must be between 0 and the sum insured')
        pct = deductible * 100 // sum_insured
        return 90 if pct >= 2 else (95 if pct >= 1 else 100)

    @staticmethod
    def rate(sum_insured, deductible, construction, year_built, current_year, flood_zone, referral_threshold):
        Money.require_positive(sum_insured)
        premium = Money.basis_points(sum_insured, Rating.BASE_RATE_BP)
        premium = premium * Rating.construction_factor(construction) // 100
        premium = premium * Rating.age_factor(year_built, current_year) // 100
        premium = premium * Rating.deductible_credit(deductible, sum_insured) // 100
        if flood_zone:
            premium = premium * 125 // 100
        reason = None
        if sum_insured >= referral_threshold:
            reason = 'Sum insured at or above referral threshold'
        elif flood_zone and Rating.age_factor(year_built, current_year) >= 135:
            reason = 'Old building in flood zone'
        return RatingResult(premium, reason is not None, reason)


# ---------------------------------------------------------------------------------------------------- ledger rules
class LedgerRules(object):
    CASH = 'CASH'
    RECEIVABLE = 'PREMIUM_RECEIVABLE'
    REVENUE = 'PREMIUM_REVENUE'
    CLAIMS_PAID = 'CLAIMS_PAID'
    RECOVERIES = 'RECOVERIES'
    COMMISSION_EXPENSE = 'COMMISSION_EXPENSE'
    COMMISSION_PAYABLE = 'COMMISSION_PAYABLE'
    CEDED_PREMIUM = 'CEDED_PREMIUM_EXPENSE'
    REINSURANCE_PAYABLE = 'REINSURANCE_PAYABLE'
    ACCOUNTS = (CASH, RECEIVABLE, REVENUE, CLAIMS_PAID, RECOVERIES, COMMISSION_EXPENSE, COMMISSION_PAYABLE, CEDED_PREMIUM, REINSURANCE_PAYABLE)
    DEBIT_NORMAL = (CASH, RECEIVABLE, CLAIMS_PAID, COMMISSION_EXPENSE, CEDED_PREMIUM)

    @staticmethod
    def pair(debit_account, credit_account, amount):
        Money.require_positive(amount)
        return [(debit_account, amount, 0), (credit_account, 0, amount)]

    @staticmethod
    def require_balanced(lines):
        """lines: iterable of (account, debit, credit)."""
        lines = list(lines)
        if len(lines) < 2:
            raise ValidationError('A journal needs at least two lines')
        d = c = 0
        for account, debit, credit in lines:
            if account not in LedgerRules.ACCOUNTS:
                raise ValidationError('Unknown ledger account %s' % account)
            if debit < 0 or credit < 0 or (debit > 0) == (credit > 0):
                raise ValidationError('Each ledger line must be a positive debit or a positive credit')
            d += debit
            c += credit
        if d != c:
            raise ValidationError('Journal is out of balance: debits %d, credits %d' % (d, c))

    @staticmethod
    def natural_balance(account, debit, credit):
        return debit - credit if account in LedgerRules.DEBIT_NORMAL else credit - debit


# ---------------------------------------------------------------------------------------------------- finance rules
class FinanceRules(object):
    @staticmethod
    def cede(sum_insured, premium, retention, cession_bp):
        """Returns (ceded_si, ceded_premium): the treaty share of the excess over the retention."""
        Money.require_positive(sum_insured)
        if cession_bp < 1 or cession_bp > 10000:
            raise ValidationError('Cession share must be 1-10000 basis points')
        if sum_insured <= retention:
            return 0, 0
        ceded_si = Money.basis_points(sum_insured - retention, cession_bp)
        return ceded_si, premium * ceded_si // sum_insured

    @staticmethod
    def split_installments(total, n):
        Money.require_positive(total)
        if n < 2 or n > 12:
            raise ValidationError('Installments must be between 2 and 12')
        if total < n:
            raise ValidationError('Amount too small to split')
        base, rem = divmod(total, n)
        return [base + (1 if i < rem else 0) for i in range(n)]

    @staticmethod
    def commission(premium, bp):
        if premium < 0:
            raise ValidationError('Premium cannot be negative')
        return Money.basis_points(premium, bp)

    @staticmethod
    def check_refund(amount, paid, already_refunded, cap):
        Money.require_positive(amount)
        if amount > paid - already_refunded:
            raise ValidationError('Refund exceeds paid amount less earlier refunds')
        if amount > cap:
            raise ValidationError('Refund exceeds the configured maximum')

    @staticmethod
    def check_recovery_receipt(expected, received, incoming):
        Money.require_positive(incoming)
        if received + incoming > expected:
            raise ValidationError('Recovery received would exceed expected amount')

    @staticmethod
    def render(template, values):
        out, i = [], 0
        while i < len(template):
            s = template.find('{{', i)
            if s < 0:
                out.append(template[i:])
                break
            e = template.find('}}', s)
            if e < 0:
                raise ValidationError('Unterminated placeholder')
            out.append(template[i:s])
            key = template[s + 2:e].strip()
            if key not in values:
                raise ValidationError('Unknown placeholder %s' % key)
            out.append(str(values[key]))
            i = e + 2
        return ''.join(out)

    @staticmethod
    def in_moratorium(day, start, end):
        return start <= day <= end
