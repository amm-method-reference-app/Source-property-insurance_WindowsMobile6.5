-- PINS demo schema for the Backbone 0.9.2 edition (synthetic training data only).
-- SQLite 3 dialect. Money is stored as integer cents. Dates are ISO text YYYY-MM-DD, timestamps are ISO text in UTC.
-- Applied by tools: python -m pins.dbtool init (refuses an existing file unless it carries the demo marker and is empty).
CREATE TABLE pins_marker (title TEXT PRIMARY KEY, created_at TEXT NOT NULL);
INSERT INTO pins_marker(title, created_at) VALUES ('PINS_DEMO_DATABASE_SYNTHETIC', strftime('%Y-%m-%dT%H:%M:%S','now'));

CREATE TABLE pins_role (role_code TEXT PRIMARY KEY, description TEXT NOT NULL);
CREATE TABLE pins_permission (role_code TEXT NOT NULL REFERENCES pins_role, permission TEXT NOT NULL, PRIMARY KEY (role_code, permission));
CREATE TABLE pins_user (
  user_id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE, role_code TEXT NOT NULL REFERENCES pins_role,
  pw_salt TEXT, pw_hash TEXT, pw_iterations INTEGER NOT NULL DEFAULT 10000,
  failed_logins INTEGER NOT NULL DEFAULT 0, locked_until TEXT, active_flag TEXT NOT NULL DEFAULT 'Y' CHECK (active_flag IN ('Y','N')));
CREATE TABLE pins_session (token TEXT PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES pins_user,
  created_at TEXT NOT NULL, last_seen TEXT NOT NULL, ended_at TEXT);

CREATE TABLE pins_customer (customer_id INTEGER PRIMARY KEY, customer_ref TEXT NOT NULL UNIQUE, full_name TEXT NOT NULL,
  email TEXT, phone TEXT, dob TEXT, created_at TEXT NOT NULL);
CREATE UNIQUE INDEX ux_cust_dup ON pins_customer (upper(full_name), dob);
CREATE TABLE pins_property (property_id INTEGER PRIMARY KEY, customer_id INTEGER NOT NULL REFERENCES pins_customer,
  address_line TEXT NOT NULL, city TEXT NOT NULL, region_code TEXT NOT NULL,
  year_built INTEGER NOT NULL CHECK (year_built BETWEEN 1700 AND 2100),
  construction TEXT NOT NULL CHECK (construction IN ('WOOD','BRICK','CONCRETE','STEEL')),
  replacement_value INTEGER NOT NULL CHECK (replacement_value > 0), flood_zone TEXT NOT NULL DEFAULT 'N' CHECK (flood_zone IN ('Y','N')));
CREATE INDEX ix_prop_cust ON pins_property(customer_id);

CREATE TABLE pins_policy (policy_id INTEGER PRIMARY KEY, policy_no TEXT NOT NULL UNIQUE, customer_id INTEGER NOT NULL REFERENCES pins_customer,
  property_id INTEGER NOT NULL REFERENCES pins_property,
  status TEXT NOT NULL CHECK (status IN ('QUOTE','REFERRED','BOUND','ACTIVE','CANCELLED','EXPIRED')),
  sum_insured INTEGER NOT NULL CHECK (sum_insured > 0), deductible INTEGER NOT NULL CHECK (deductible >= 0),
  premium INTEGER NOT NULL CHECK (premium >= 0), effective_date TEXT NOT NULL, expiry_date TEXT NOT NULL,
  version_no INTEGER NOT NULL DEFAULT 1, created_at TEXT NOT NULL, CHECK (expiry_date > effective_date));
CREATE INDEX ix_pol_cust ON pins_policy(customer_id);
CREATE INDEX ix_pol_status ON pins_policy(status, expiry_date);
CREATE TABLE pins_policy_event (event_id INTEGER PRIMARY KEY, policy_id INTEGER NOT NULL REFERENCES pins_policy,
  event_type TEXT NOT NULL, detail TEXT, event_at TEXT NOT NULL);

CREATE TABLE pins_claim (claim_id INTEGER PRIMARY KEY, claim_no TEXT NOT NULL UNIQUE, policy_id INTEGER NOT NULL REFERENCES pins_policy,
  loss_date TEXT NOT NULL, description TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('OPEN','INVESTIGATE','SETTLED','CLOSED','DENIED')),
  reserve_amt INTEGER NOT NULL DEFAULT 0 CHECK (reserve_amt >= 0), paid_amt INTEGER NOT NULL DEFAULT 0 CHECK (paid_amt >= 0),
  fraud_flag TEXT NOT NULL DEFAULT 'N' CHECK (fraud_flag IN ('Y','N')), adjuster_id INTEGER REFERENCES pins_user, created_at TEXT NOT NULL);
CREATE INDEX ix_claim_pol ON pins_claim(policy_id);
CREATE TABLE pins_claim_payment (payment_id INTEGER PRIMARY KEY, claim_id INTEGER NOT NULL REFERENCES pins_claim,
  amount INTEGER NOT NULL CHECK (amount > 0), paid_by INTEGER NOT NULL REFERENCES pins_user, paid_at TEXT NOT NULL);
CREATE TABLE pins_recovery (recovery_id INTEGER PRIMARY KEY, claim_id INTEGER NOT NULL REFERENCES pins_claim,
  kind TEXT NOT NULL CHECK (kind IN ('SUBROGATION','SALVAGE')), expected INTEGER NOT NULL CHECK (expected > 0),
  received INTEGER NOT NULL DEFAULT 0 CHECK (received >= 0), status TEXT NOT NULL DEFAULT 'OPEN' CHECK (status IN ('OPEN','CLOSED')),
  CHECK (received <= expected));

CREATE TABLE pins_invoice (invoice_id INTEGER PRIMARY KEY, policy_id INTEGER NOT NULL REFERENCES pins_policy,
  amount_due INTEGER NOT NULL CHECK (amount_due > 0), amount_paid INTEGER NOT NULL DEFAULT 0 CHECK (amount_paid >= 0),
  due_date TEXT NOT NULL, status TEXT NOT NULL CHECK (status IN ('OPEN','PAID','OVERDUE')), CHECK (amount_paid <= amount_due));
CREATE INDEX ix_inv_pol ON pins_invoice(policy_id);
CREATE TABLE pins_invoice_payment (pay_id INTEGER PRIMARY KEY, invoice_id INTEGER NOT NULL REFERENCES pins_invoice,
  amount INTEGER NOT NULL CHECK (amount > 0), paid_at TEXT NOT NULL);
CREATE TABLE pins_pay_plan (plan_id INTEGER PRIMARY KEY, invoice_id INTEGER NOT NULL UNIQUE REFERENCES pins_invoice,
  installments INTEGER NOT NULL CHECK (installments BETWEEN 2 AND 12));
CREATE TABLE pins_installment (inst_id INTEGER PRIMARY KEY, plan_id INTEGER NOT NULL REFERENCES pins_pay_plan,
  seq_no INTEGER NOT NULL, amount INTEGER NOT NULL CHECK (amount > 0), due_date TEXT NOT NULL,
  paid_flag TEXT NOT NULL DEFAULT 'N' CHECK (paid_flag IN ('Y','N')), UNIQUE (plan_id, seq_no));
CREATE TABLE pins_refund (refund_id INTEGER PRIMARY KEY, invoice_id INTEGER NOT NULL REFERENCES pins_invoice,
  amount INTEGER NOT NULL CHECK (amount > 0), reason TEXT NOT NULL,
  status TEXT NOT NULL DEFAULT 'REQUESTED' CHECK (status IN ('REQUESTED','APPROVED','REJECTED')),
  requested_by INTEGER NOT NULL REFERENCES pins_user, decided_by INTEGER REFERENCES pins_user);
CREATE TABLE pins_commission (commission_id INTEGER PRIMARY KEY, policy_id INTEGER NOT NULL UNIQUE REFERENCES pins_policy,
  agent_id INTEGER NOT NULL REFERENCES pins_user, amount INTEGER NOT NULL CHECK (amount >= 0),
  status TEXT NOT NULL DEFAULT 'ACCRUED' CHECK (status IN ('ACCRUED','PAID')));

CREATE TABLE pins_treaty (treaty_id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, retention INTEGER NOT NULL CHECK (retention >= 0),
  cession_bp INTEGER NOT NULL CHECK (cession_bp BETWEEN 1 AND 10000), active_flag TEXT NOT NULL DEFAULT 'Y' CHECK (active_flag IN ('Y','N')));
CREATE TABLE pins_cession (cession_id INTEGER PRIMARY KEY, policy_id INTEGER NOT NULL REFERENCES pins_policy,
  treaty_id INTEGER NOT NULL REFERENCES pins_treaty, ceded_si INTEGER NOT NULL, ceded_premium INTEGER NOT NULL, created_at TEXT NOT NULL,
  UNIQUE (policy_id, treaty_id));

CREATE TABLE pins_template (template_code TEXT PRIMARY KEY, subject TEXT NOT NULL, body TEXT NOT NULL);
CREATE TABLE pins_correspondence (corr_id INTEGER PRIMARY KEY, policy_id INTEGER NOT NULL REFERENCES pins_policy,
  template_code TEXT NOT NULL REFERENCES pins_template, rendered TEXT NOT NULL, created_at TEXT NOT NULL);
CREATE TABLE pins_notification (notif_id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES pins_user, message TEXT NOT NULL,
  read_flag TEXT NOT NULL DEFAULT 'N' CHECK (read_flag IN ('Y','N')), created_at TEXT NOT NULL);
CREATE INDEX ix_notif_user ON pins_notification(user_id, read_flag);
CREATE TABLE pins_task (task_id INTEGER PRIMARY KEY, title TEXT NOT NULL, assigned_to INTEGER REFERENCES pins_user,
  related_policy INTEGER REFERENCES pins_policy, due_date TEXT, done_flag TEXT NOT NULL DEFAULT 'N' CHECK (done_flag IN ('Y','N')));
CREATE TABLE pins_document (doc_id INTEGER PRIMARY KEY, policy_id INTEGER REFERENCES pins_policy, file_name TEXT NOT NULL,
  content_type TEXT NOT NULL, content BLOB NOT NULL, uploaded_at TEXT NOT NULL);
CREATE TABLE pins_moratorium (moratorium_id INTEGER PRIMARY KEY, region_code TEXT NOT NULL, start_date TEXT NOT NULL, end_date TEXT NOT NULL,
  reason TEXT NOT NULL, CHECK (end_date >= start_date));

CREATE TABLE pins_config (cfg_key TEXT PRIMARY KEY, cfg_value TEXT NOT NULL);
CREATE TABLE pins_job_run (run_id INTEGER PRIMARY KEY, job_name TEXT NOT NULL, started_at TEXT NOT NULL, finished_at TEXT,
  status TEXT NOT NULL, rows_affected INTEGER NOT NULL DEFAULT 0, message TEXT);
CREATE TABLE pins_audit (audit_id INTEGER PRIMARY KEY, user_id INTEGER, entity TEXT NOT NULL, entity_id TEXT, action TEXT NOT NULL,
  outcome TEXT NOT NULL, detail TEXT, at_ts TEXT NOT NULL);
CREATE INDEX ix_audit_ent ON pins_audit(entity, entity_id);

-- Double-entry ledger: every journal must balance (enforced in LedgerService, re-checked by the LEDGER_CHECK job).
CREATE TABLE pins_ledger (entry_id INTEGER PRIMARY KEY, journal_id INTEGER NOT NULL,
  account TEXT NOT NULL CHECK (account IN ('CASH','PREMIUM_RECEIVABLE','PREMIUM_REVENUE','CLAIMS_PAID','RECOVERIES','COMMISSION_EXPENSE','COMMISSION_PAYABLE','CEDED_PREMIUM_EXPENSE','REINSURANCE_PAYABLE')),
  debit INTEGER NOT NULL DEFAULT 0 CHECK (debit >= 0), credit INTEGER NOT NULL DEFAULT 0 CHECK (credit >= 0),
  ref_type TEXT NOT NULL, ref_id INTEGER NOT NULL, memo TEXT, posted_at TEXT NOT NULL,
  CHECK ((debit = 0 AND credit > 0) OR (credit = 0 AND debit > 0)));
CREATE INDEX ix_ledger_journal ON pins_ledger(journal_id);
CREATE INDEX ix_ledger_ref ON pins_ledger(ref_type, ref_id);

-- Sequence substitute: one counter row (SQLite has no sequences). All ids come from it, so ids are unique across tables.
CREATE TABLE pins_seq (name TEXT PRIMARY KEY, next_val INTEGER NOT NULL);
INSERT INTO pins_seq(name, next_val) VALUES ('main', 100000);

INSERT INTO pins_config VALUES ('session.timeout.minutes','30');
INSERT INTO pins_config VALUES ('lockout.max.failures','5');
INSERT INTO pins_config VALUES ('lockout.minutes','15');
INSERT INTO pins_config VALUES ('search.max.rows','200');
INSERT INTO pins_config VALUES ('uw.referral.sum.insured','50000000');
INSERT INTO pins_config VALUES ('claim.pay.approval.limit','2500000');
INSERT INTO pins_config VALUES ('commission.bp','1000');
INSERT INTO pins_config VALUES ('refund.max.cents','10000000');
