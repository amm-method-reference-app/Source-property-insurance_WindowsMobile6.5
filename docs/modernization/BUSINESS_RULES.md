# Business Rules

Each rule names where it is enforced and the test that covers it. The rules live entirely in the shared Python backend, so they are identical in the Backbone and Knockout web editions of this application and independent of the mobile client. The mobile client re-implements only a small display-side subset (see CLIENT_SPEC.md section 5); the server stays authoritative. "Rules" = `backend/pins/rules.py`; "SVC" = a service method; "DB" = SQL constraint. All amounts are integer cents.

| ID | Rule | Enforced in | Tests |
| --- | --- | --- | --- |
| BR-01 | Money accepts digits with at most 2 decimals; negatives, exponents and 3 decimals are refused; JSON fractions refused | Rules `Money.parse`, `as_cents` | `MoneyTests` |
| BR-02 | Premium = sum insured x 35 bp x construction (WOOD 130, BRICK 100, CONCRETE 90, STEEL 85) x age band (<=10y 90, <=40y 100, <=70y 115, older 135) x deductible credit (>=2% 90, >=1% 95) x flood 125%, each step rounded down | Rules `Rating.rate` | `RatingTests` |
| BR-03 | Deductible must be 0 or more and below the sum insured; year built not in the future | Rules `Rating` | `RatingTests.test_bad_inputs` |
| BR-04 | Sum insured may not exceed 120% of the property's replacement value (quote and endorsement) | SVC `PolicyService.quote/endorse` | `test_quote_rules` |
| BR-05 | Referral to underwriting when sum insured >= `uw.referral.sum.insured` (500,000.00) or a flood-zone building older than 70 years; creates a task and notifies every active underwriter | Rules + SVC | `RatingTests.test_referral_rules`, `test_referral_flow...` |
| BR-06 | Policy status machine: QUOTE->REFERRED/BOUND/CANCELLED; REFERRED->QUOTE/CANCELLED; BOUND->ACTIVE/CANCELLED; ACTIVE->CANCELLED/EXPIRED; CANCELLED->ACTIVE; EXPIRED terminal. Updates are compare-and-set on the old status | Rules `PolicyStatus`, SVC `_set_status` | `StatusTests`, `test_full_policy_life_cycle` |
| BR-07 | Binding creates one invoice (due in 30 days) and a balanced ledger journal (Dr receivable, Cr revenue) | SVC `bind` | `test_full_policy_life_cycle` |
| BR-08 | No new business effective inside an active moratorium for the property's region | SVC `quote` | `test_moratorium_blocks_new_business` |
| BR-09 | Only ACTIVE policies can be endorsed; endorsement re-rates the premium | SVC `endorse` | `test_full_policy_life_cycle` |
| BR-10 | Renewal allowed for ACTIVE or EXPIRED policies; creates a new QUOTE starting at the old expiry | SVC `renew` | `test_full_policy_life_cycle` |
| BR-11 | Claims only against ACTIVE policies; loss date inside the term and not in the future | Rules `loss_within_term`, SVC `fnol` | `test_fnol_rules` |
| BR-12 | Claim status machine: OPEN->INVESTIGATE/SETTLED/DENIED; INVESTIGATE->SETTLED/DENIED; SETTLED/DENIED->CLOSED; setting a reserve moves OPEN to INVESTIGATE | Rules `ClaimStatus`, SVC | `StatusTests`, `test_claim_workflow_and_ledger` |
| BR-13 | Payment must be positive, within the outstanding reserve, and the claim OPEN/INVESTIGATE/SETTLED; above `claim.pay.approval.limit` (25,000.00) only an ADMIN may pay | Rules `claim_payment`, SVC `pay` | `test_payment_above_limit_needs_admin` |
| BR-14 | Assignee must be an active ADJUSTER; finalised claims cannot be assigned or re-reserved | SVC `assign`, `set_reserve` | `test_permissions_and_assignment` |
| BR-15 | Recovery received may never exceed expected; a fully received recovery closes | Rules + DB CHECK | `test_recovery_cannot_exceed_expected` |
| BR-16 | Invoice payments cannot exceed the open balance; status becomes PAID, OVERDUE (past due) or OPEN | SVC `apply_payment` | `test_payments_and_overpayment` |
| BR-17 | Payment plans split the open balance into 2-12 installments that sum exactly (remainder spread one cent at a time); installments are paid in sequence; one plan per invoice | Rules `split_installments`, SVC | `test_payment_plan_installments_in_order` |
| BR-18 | Refund <= paid minus earlier non-rejected refunds and <= `refund.max.cents`; the approver must hold REFUND_APPROVE and differ from the requester | Rules `check_refund`, SVC `decide_refund` | `test_refund_four_eyes`, `test_admin_cannot_approve_own_refund` |
| BR-19 | Commission = premium x `commission.bp` (1000 bp = 10%), accrued once per ACTIVE policy; payment is a second balanced journal | SVC | `test_commissions_accrue_once` |
| BR-20 | Cession = treaty share of the sum insured above retention; premium pro rata; once per policy/treaty; only BOUND/ACTIVE policies; nothing ceded at or below retention | Rules `cede`, SVC | `FinanceRuleTests.test_cession`, `test_cession` |
| BR-21 | Every journal balances and has at least two lines of positive debit or credit on a known account; `LEDGER_CHECK` fails a job run if any journal is unbalanced | Rules `LedgerRules`, DB CHECK | `LedgerRuleTests`, `test_failed_job_is_logged` |
| BR-22 | Duplicate customers (same name ignoring case + date of birth) are refused; DOB not in the future | SVC + unique index | `test_duplicate_customer_refused` |
| BR-23 | Uploads: text/plain or application/pdf, 1 byte to 1 MB, file name limited to letters, digits, dot, space, dash, no path parts; every download is audited | Rules + SVC | `test_documents` |
| BR-24 | CSV cells are RFC 4180 quoted and a leading `= + - @` is neutralised; reports show a generated time and an empty-result line | Rules `csv_cell`, SVC | `test_csv_escaping...`, `test_csv_report` |
| BR-25 | Passwords: 10+ characters with letters and digits; 5 failed logins lock the account 15 minutes; unknown/locked/wrong give the same message; 30-minute idle timeout | Rules + AuthService | `AuthTests` |
| BR-26 | An administrator cannot deactivate their own account; user names are 3-30 lower-case letters, digits or underscore | SVC | `test_user_management` |
| BR-27 | Search results are capped by `search.max.rows` | SVC | `test_search_is_bounded...` |
| BR-28 | Template merge fields are `{{name}}`; unknown or unterminated placeholders are errors | Rules `render` | `test_template_render` |

Configuration keys (table `pins_config`): `session.timeout.minutes`, `lockout.max.failures`, `lockout.minutes`, `search.max.rows`, `uw.referral.sum.insured`, `claim.pay.approval.limit`, `commission.bp`, `refund.max.cents`.

Role -> permission grants are in `dbtool.PERMS`; the static check fails if code requires an ungranted permission or the seed grants one nothing uses.
