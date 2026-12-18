# Backend integration (Windows Mobile 6.5 edition)

The mobile client talks to the existing PINS backend **without changing it**: `backend/` and `db/` are byte-identical to the Backbone edition (hash-compared on 2026-12-18).

## Protocol
Full detail: `docs/CLIENT_SPEC.md` section 2. In short: `POST {base}/api/login`, then `POST {base}/api/<group>/<method>` with a JSON object of named arguments and header `X-Pins-Token`. Success is `{"ok":true,"data":...}`; failure is HTTP 400/401/403/404/500 with `{"ok":false,"code":"validation|not_found|denied|auth_required|internal","message":...}`. Money goes out as decimal strings (`"2500.00"`) and comes back as integer cents.

## How the client classifies replies
| Situation | `ApiException` | Client behaviour |
| --- | --- | --- |
| Cannot connect, timeout, connection lost | `Network = true` | Reads fall back to the cache; queueable writes are queued; online-only actions say "nothing was changed" |
| HTTP 401 / `auth_required` | `IsAuth` | Session forgotten, user told to sign in again, work kept; sync stops and leaves items PENDING |
| 400 / 403 / 404 (validation, denied, not found) | `Network = false` | Message shown; **never queued**; during sync the item becomes FAILED and the run continues |
| Unreadable reply | code `protocol` | Message shown; not queued |

## What is verified, how
`tools/qa/contract-check.py` starts the real backend in-process on an ephemeral 127.0.0.1 port, replays the client's requests, and compares: routes exist, argument names and required arguments, JSON types, response fields the client reads (all must appear in a live reply), integer-id replies, login keys, 20 role/permission probes, rating constants and tiers (age 0..120 years, deductible 0..10 %), claim status machine, field-length limits, minimum year built, outbox payload keys written versus read, project file lists every source, era-profile bans, golden values in the self-test. 12 deliberate breakages are caught. The client is **parsed, not executed**.

## What is not verified
Anything on a device; the Compact Framework `HttpWebRequest` behaviour (timeouts, `Headers.Add`, certificates); the network bridge; behaviour of the server under concurrent handheld traffic.

## Known contract notes
* The server has no paging; lists are capped by its `search.max.rows` setting (default 200). The client does not request more.
* `customers/search` returns no properties or policies; the client fetches `customers/get` when a customer is opened.
* The client keeps the session token in memory only and never stores the password.
