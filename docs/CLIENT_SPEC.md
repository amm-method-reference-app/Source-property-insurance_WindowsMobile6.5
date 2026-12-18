# PINS Mobile field-agent client: shared design specification

Both mobile editions (Windows Mobile 6.5 / C# and BlackBerry OS 5.0 / Java ME) implement this one design against the same unchanged PINS backend (`backend/pins`, 69 JSON operations). Everything in sections 2 to 4 is checked by `tools/qa/contract-check.py` against the real backend.

## 1. Purpose and era profile

A field-agent handheld client: look up customers and policies, capture a customer or property, issue a quote estimate, lodge a first notice of loss (FNOL), and (for adjusters) set reserves, pay and finalise claims. It works offline by caching what it has read and queuing a small set of safe write operations (the outbox) for replay when connectivity returns.

Era rules (authenticity): no JSON library, no HTTP helper library, no dependency injection framework, no MVC/MVVM framework, no reactive code. Hand-written JSON, hand-written HTTP, plain screen classes.

## 2. Wire protocol (verified against `backend/pins/server.py` and `rules.py`)

* `POST {base}/api/login` body `{"username":..,"password":..}` returns `{"ok":true,"data":{"token","userId","username","role"}}`.
* `POST {base}/api/logout` with header `X-Pins-Token`.
* `POST {base}/api/<group>/<method>` body = JSON object of named arguments, header `X-Pins-Token: <token>`, `Content-Type: application/json`. An operation with no arguments sends `{}`.
* Success: HTTP 200 `{"ok":true,"data":<value>}`. Failure: HTTP 400/401/403/404/500 `{"ok":false,"code":"validation|not_found|denied|auth_required|internal","message":"..."}`.
* Money in requests: a decimal string such as `"2500.00"` (the backend also accepts integer cents). Money in responses: integer cents. Booleans are JSON `true`/`false`. `year_built` is a JSON integer.
* Loopback-only server (`127.0.0.1:8085`). Device and emulator addressing is a documented unverified assumption (see BRING-UP).
* The client never stores the password. The session token is held in memory only.

## 3. Operations the client calls (exact argument names)

| Route | Arguments (in this order) | Response fields the client reads |
| --- | --- | --- |
| `auth/whoami` | none | `userId`, `username`, `role`, `permissions` (array of strings) |
| `customers/search` | `text` | array of `customer_id`, `customer_ref`, `full_name`, `email`, `phone`, `dob` |
| `customers/get` | `customer_id` | `customer_id`, `customer_ref`, `full_name`, `email`, `phone`, `dob`; `properties[]`: `property_id`, `address_line`, `city`, `region_code`, `year_built`, `construction`, `replacement_value`, `flood_zone`; `policies[]`: `policy_id`, `policy_no`, `status`, `sum_insured`, `premium`, `expiry_date` |
| `customers/create` | `name`, `email`, `phone`, `dob` | new id (bare integer) |
| `customers/update` | `customer_id`, `email`, `phone` | null |
| `customers/add_property` | `customer_id`, `address`, `city`, `region`, `year_built`, `construction`, `replacement_value`, `flood_zone` | new id (bare integer) |
| `policies/search` | `status`, `text` | array of `policy_id`, `policy_no`, `customer`, `status`, `sum_insured`, `premium`, `expiry_date` |
| `policies/get` | `policy_id` | `policy_id`, `policy_no`, `customer_id`, `property_id`, `status`, `sum_insured`, `deductible`, `premium`, `effective_date`, `expiry_date`; `events[]`: `event_type`, `detail`, `event_at` |
| `policies/quote` | `property_id`, `sum_insured`, `deductible`, `effective` | new policy id (bare integer) |
| `policies/bind` | `policy_id` | null |
| `policies/activate` | `policy_id` | null |
| `claims/search` | `status`, `fraud_only` | array of `claim_id`, `claim_no`, `policy_id`, `loss_date`, `description`, `status`, `reserve_amt`, `paid_amt`, `fraud_flag`, `adjuster_id` |
| `claims/get` | `claim_id` | same fields as one search row |
| `claims/fnol` | `policy_id`, `loss_date`, `description` | new claim id (bare integer) |
| `claims/set_reserve` | `claim_id`, `reserve` | null |
| `claims/pay` | `claim_id`, `amount` | new payment id (bare integer) |
| `claims/settle` / `claims/deny` / `claims/close` | `claim_id` | null |
| `claims/flag_fraud` | `claim_id`, `flag` (boolean) | null |

Permission gating (from `whoami.permissions`): Customers and Policies need `CUSTOMER_READ`; create/edit customer and property need `CUSTOMER_WRITE`; quote needs `POLICY_QUOTE`; bind/activate need `POLICY_BIND`; Claims screens, FNOL, reserve, settle, deny, close and fraud flag need `CLAIM_WRITE`; pay needs `CLAIM_PAY`. The UI hides or disables what the user lacks; the server still enforces it.

## 4. Source conventions the contract checker reads

* Every backend call goes through ONE method named `Invoke` (C#) or `invoke` (Java) in the API class, written as a literal route plus alternating argument-name string literals and values:
  * C#: `Invoke("customers/create", "name", name, "email", email, "phone", phone, "dob", dob)`
  * Java: `invoke("customers/create", new Object[] { "name", name, "email", email, "phone", phone, "dob", dob })`
  * No-argument operations: `Invoke("auth/whoami")` / `invoke("auth/whoami", new Object[0])`.
* Login and logout use dedicated methods (`Login`/`login`, `Logout`/`logout`) that post to `/api/login` and `/api/logout`.
* Fields are read from a response object only through the JSON wrapper accessors with a string-literal key: `Str("k")`, `Long("k")`, `Bool("k")`, `Arr("k")`, `Obj("k")` (C# capitalised; Java lower-case `str`, `getLong`... exact Java names: `str`, `lng`, `bool`, `arr`, `obj`). Every literal key must be a field the backend really returns (the checker proves it from live responses).
* Operation and argument names exist nowhere else as string literals.

## 5. Client-side rules (mirror of the backend, server stays authoritative)

* Name: required, at most 80 characters. Email: optional, at most 80. Phone: optional, at most 20. Date of birth: `yyyy-MM-dd`, a real calendar date, not in the future.
* Address required (max 120), city required (max 60), region required (max 4), year built whole number 1700 to current year, construction one of `WOOD`, `BRICK`, `CONCRETE`, `STEEL`, replacement value a positive amount.
* Amount text: up to 13 digits, optional fraction of 1 or 2 digits, commas allowed and removed, converted to whole cents with no floating point.
* Quote: sum insured must not exceed 120% of replacement value; deductible at least 0 and below sum insured; effective date `yyyy-MM-dd`.
* FNOL: loss date a real date and not in the future; description required, at most 400 characters.
* Reserve: amount at least 0. Payment: amount above 0 (the server also checks the reserve and the approval limit).
* Rating estimate (display only, labelled "estimate, server premium is authoritative"). Constants must be declared with these exact values and names (C# `PascalCase` consts, Java `UPPER_SNAKE`):
  `BaseRateBp = 35`; construction factors `Wood = 130`, `Brick = 100`, `Concrete = 90`, `Steel = 85`; age factor by age in years: up to 10 -> 90, up to 40 -> 100, up to 70 -> 115, otherwise 135; deductible credit by deductible percent of sum insured (integer division): at least 2 -> 90, at least 1 -> 95, otherwise 100; flood zone multiplies by 125/100; default referral threshold `DefaultReferralThreshold = 50000000` cents. Premium = sum_insured * 35 / 10000, then times construction factor / 100, times age factor / 100, times deductible credit / 100, then times 125/100 when in a flood zone, each step rounded down.
* Status machines the UI respects when offering buttons: claim `OPEN -> INVESTIGATE, SETTLED, DENIED`; `INVESTIGATE -> SETTLED, DENIED`; `SETTLED -> CLOSED`; `DENIED -> CLOSED`. Reserve and fraud flag only while `OPEN` or `INVESTIGATE`. Payment only while `OPEN`, `INVESTIGATE` or `SETTLED`. Policy: bind offered for `QUOTE`; activate for `BOUND`.

## 6. Offline design

Local data (all synthetic cache of what the server returned, plus the outbox):

| Store | Contents |
| --- | --- |
| settings | `server_url`, `timeout_seconds`, `transport` (BlackBerry connection suffix), `last_user`, `last_role`, `last_permissions` (comma list) |
| customer cache | `customer_id` (negative = created offline, not yet on the server), `customer_ref`, `full_name`, `email`, `phone`, `dob`, `cached_at`, `local_flag` Y/N |
| property cache | `property_id` (negative = local), `customer_id`, `address_line`, `city`, `region_code`, `year_built`, `construction`, `replacement_value` (cents), `flood_zone` Y/N |
| policy cache | `policy_id`, `policy_no`, `customer_id` (0 when unknown), `customer`, `status`, `sum_insured`, `premium`, `expiry_date` |
| claim cache | all claim fields from claims/search |
| outbox | `outbox_id`, `op_type`, `payload` (JSON object text), `created_at`, `status`, `attempts`, `last_message` |
| sync log | last 100 lines, newest last |

Outbox operations (only operations that are safe to replay later; money movement is never queued: pay, settle, deny, close, bind, activate and quote are online only):

| `op_type` | payload keys |
| --- | --- |
| `CUSTOMER_CREATE` | `name`, `email`, `phone`, `dob`, `local_id` (negative) |
| `CUSTOMER_UPDATE` | `customer_id`, `email`, `phone`, `base_email`, `base_phone` |
| `PROPERTY_ADD` | `customer_id` (may be negative), `address`, `city`, `region`, `year_built`, `construction`, `replacement_value` (decimal string), `flood_zone` (true/false), `local_id` (the negative id of the device copy; deleted after the server copy exists) |
| `CLAIM_FNOL` | `policy_id`, `loss_date`, `description` |
| `CLAIM_RESERVE` | `claim_id`, `reserve` (decimal string) |
| `CLAIM_FRAUD` | `claim_id`, `flag` |

Status values: `PENDING`, `DONE`, `FAILED`, `CONFLICT`.

Sync algorithm (`SyncEngine`): process PENDING items oldest first. Keep a map local id -> server id. For each item: replace a negative `customer_id` using the map (if the creating item has not succeeded, leave the item PENDING and continue). Execute through the API. Success: mark DONE; for `CUSTOMER_CREATE` record the map entry and rewrite the cached customer and its properties to the server id. Errors:

* network failure (cannot connect, timeout): stop the run, leave this and all later items PENDING, increment `attempts`;
* `auth_required` (401): stop the run, report "sign in again", leave items PENDING;
* `validation`, `not_found` or `denied` (400/404/403): mark FAILED with the server message, continue with the next item;
* for `CUSTOMER_UPDATE` first call `customers/get`; if the server email or phone differs from `base_email`/`base_phone` mark CONFLICT (do not send) and continue.

The user can, per item: retry (FAILED -> PENDING), discard, and for CONFLICT choose "keep server" (mark DONE and refresh the cache) or "overwrite" (set the base values to the server values and set PENDING). After a run the screen shows counts done, failed, conflict and still pending.

Offline identity: the client may start offline using the last signed-in user's cached role and permissions. This is a convenience gate only; the server re-validates everything on sync. There is no local password check (limitation, documented).

## 7. Screens and navigation

Login -> Main menu (Customers, Policies, Claims, Outbox, Settings, Sync now, Sign out). Customer list (search, open, new) -> Customer detail (contact, properties, policies; edit contact, add property, quote for a property, open policy). Policy list -> Policy detail (events; bind, activate, new claim). Quote (estimate button always works offline; submit online only). Claim list (status filter, fraud-only) -> Claim detail (reserve, pay, settle, deny, close, fraud flag). FNOL. Outbox (status, retry, discard, resolve). Settings (server URL, timeout, transport, clear cache with confirmation). Status line everywhere that matters: user, role, ONLINE/OFFLINE, pending count.

Online/offline rule: a read tries the server first; on a network failure it falls back to the cache and says "showing cached data". A queueable write tries the server first only when `Online`; on network failure it is queued and the user is told. Server validation errors are shown and never queued.

## 8. Required honesty markers

Every platform API used from memory (the RIM and SQL CE types, the Compact Framework subset, connection-suffix strings) is listed in `docs/modernization/UNVERIFIED_APIS.md` and flagged in code comments with `UNVERIFIED:`. Nothing in the source claims it was compiled for the target platform.
