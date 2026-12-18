# Data Model

SQLite 3, file `data/pins-demo.db` (git-ignored). Source: `db/01_schema.sql` (31 tables, including `pins_marker` and `pins_seq`). Money = integer cents. Dates = `YYYY-MM-DD` text, timestamps = UTC `YYYY-MM-DDTHH:MM:SS` text. Foreign keys are enforced (`PRAGMA foreign_keys = ON` on every connection).

## Safety and infrastructure
| Table | Purpose |
| --- | --- |
| `pins_marker` | One row `PINS_DEMO_DATABASE_SYNTHETIC`; every seed/provision/reset/app start checks it |
| `pins_seq` | Counter row `main` (starts 100000): the sequence substitute for all ids |
| `pins_config` | Eight business settings |
| `pins_audit` | Who/what/outcome/time, never passwords |
| `pins_job_run` | Batch job history including FAILED runs |

## Identity
`pins_role` (5 roles) 1-n `pins_permission`; `pins_user` (role_code FK, pw_salt, pw_hash, pw_iterations, failed_logins, locked_until, active_flag); `pins_session` (token, user, created_at, last_seen, ended_at).

## Business entities and relationships
```
pins_customer 1-n pins_property 1-n pins_policy n-1 pins_customer
pins_policy 1-n pins_policy_event, pins_document, pins_correspondence, pins_invoice, pins_claim, pins_cession, pins_task
pins_policy 1-1 pins_commission (UNIQUE policy_id)
pins_claim 1-n pins_claim_payment, pins_recovery
pins_invoice 1-n pins_invoice_payment, pins_refund;  1-1 pins_pay_plan 1-n pins_installment
pins_treaty 1-n pins_cession  (UNIQUE policy_id, treaty_id)
pins_template 1-n pins_correspondence;  pins_user 1-n pins_notification
pins_ledger: journal_id groups balanced entries; ref_type/ref_id point back to the business row (no FK by design)
```

## Constraints that carry business rules
* `pins_policy`: status IN (QUOTE, REFERRED, BOUND, ACTIVE, CANCELLED, EXPIRED); `sum_insured > 0`; `expiry_date > effective_date`.
* `pins_claim`: status list; `reserve_amt >= 0`; `paid_amt >= 0`.
* `pins_invoice`: `amount_paid <= amount_due`; status IN (OPEN, PAID, OVERDUE).
* `pins_recovery`: `received <= expected`; kind IN (SUBROGATION, SALVAGE).
* `pins_ledger`: account in the 9-account chart; each line is either a positive debit or a positive credit.
* `pins_property`: construction list; `year_built` 1700-2100; `replacement_value > 0`.
* `ux_cust_dup` on `(upper(full_name), dob)`.
* `pins_installment`: UNIQUE `(plan_id, seq_no)`.

## Ledger chart
CASH, PREMIUM_RECEIVABLE, PREMIUM_REVENUE, CLAIMS_PAID, RECOVERIES, COMMISSION_EXPENSE, COMMISSION_PAYABLE, CEDED_PREMIUM_EXPENSE, REINSURANCE_PAYABLE. Journals: invoice (Dr receivable / Cr revenue), payment (Dr cash / Cr receivable), claim payment (Dr claims paid / Cr cash), refund (Dr revenue / Cr cash), commission accrual and payment, cession (Dr ceded premium / Cr reinsurance payable), recovery (Dr cash / Cr recoveries).

## Seed profile (default 120 customers, deterministic seed 20121231)
12 users in 5 roles with **no password until `provision`**, 3 letter templates, 2 treaties, 1 moratorium, about 140 policies, 118 invoices with payments, about 36 claims, commissions, notifications, tasks, and balanced opening journals. Tests assert at least 100 customers/policies and 10 users with zero unbalanced journals. Measured with `tools/qa/seed-profile.py` on a default seed: 1,455 rows in total (customers 120, properties 120, policies 140, policy events 140, invoices 118, invoice payments 96, claims 36, claim payments 16, commissions 43, ledger lines 546).

## Modernization notes
SQLite types are loose; money columns rely on CHECKs rather than DECIMAL. The shared id counter serializes all inserts. Ledger rows reference business rows without foreign keys.
