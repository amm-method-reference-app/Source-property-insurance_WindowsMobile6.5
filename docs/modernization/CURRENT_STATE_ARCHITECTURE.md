# Current-state architecture (Windows Mobile 6.5 edition)

```
 Windows Mobile 6.x handheld (not run)                          PC (verified: contract check, 78 backend tests)
+--------------------------------------------+   HTTP/JSON     +-----------------------------------------+
| WinForms screens (14)                      |  POST /api/...  | backend/pins  (Python, stdlib)          |
|   MainForms / CustomerForms / PolicyClaim  | --------------> |   server.py  loopback only, :8085       |
| Workbench   offline-aware operations       |  X-Pins-Token   |   app.py     69-route whitelist         |
| SyncEngine  outbox replay, conflicts       | <-------------- |   auth, services, rules, audit          |
| ApiClient   HttpWebRequest + hand JSON     |  {ok,data|code} |   SQLite  (demo-marker guarded)         |
| IStore -> SqlCeStore  (SQL CE 3.5 .sdf)    |                 +-----------------------------------------+
+--------------------------------------------+
```
Bridge between the two: you provide it (BRING-UP step 2). The server accepts loopback only.

## Components (src/PinsMobile, 14 files)
| File | Responsibility |
| --- | --- |
| `Json.cs` | Hand-written JSON reader (`JsonNode`) and writer (`JsonWriter`); no framework JSON in CF 2.0/3.5 |
| `ApiClient.cs` | The only network class. Every operation goes through `Invoke(route, name, value, ...)`; login/logout; `Unwrap` turns `{ok,data}` / `{ok:false,code,message}` into data or `ApiException` (flag `Network` = unreachable) |
| `Rules.cs` | `Money` (long cents, no floating point), `Dates` (strict yyyy-MM-dd), `Validators`, `Rating` display estimate, `ClaimRules`, `PolicyRules` - client-side mirror of `backend/pins/rules.py` |
| `Models.cs` | Public-field data holders |
| `IStore.cs`, `SqlCeStore.cs` | Local storage contract and its single SQL CE implementation (7 tables: setting, customer, property, policy, claim, outbox, synclog) |
| `OutboxOps.cs` | `Workbench`: reads server-first with cache fallback; queueable writes (create/update customer, add property, FNOL, reserve, fraud flag) are sent when online, queued on network failure, never queued on a server refusal; online-only operations (quote, bind, activate, pay, settle, deny, close) |
| `SyncEngine.cs` | Replays PENDING items oldest first; maps local negative ids to server ids; stops on network or 401; marks FAILED on 400/403/404; CONFLICT for contact edits that collide; retry / discard / resolve |
| `Session.cs`, `Program.cs` | Static session state, entry point (login loop) |
| `MainForms.cs`, `CustomerForms.cs`, `PolicyClaimForms.cs`, `UiKit.cs` | The 14 forms and the layout helpers |

## Period conventions (and where this edition deliberately simplifies)
* Static `Session` instead of dependency injection; forms call the facade directly (no MVVM). Authentic, and a typical modernization finding.
* Network calls run on the UI thread with a wait cursor (`UiKit.Guard`) and a timeout: simple and period-typical, but the UI is unresponsive during a request (listed in KNOWN_LIMITATIONS).
* Code-built docked layouts rather than designer files.
* Offline identity is a convenience gate (the last user's cached permissions); the server re-checks everything on sync. No local password check.

Server side, data model and business rules: unchanged shared backend, see `BUSINESS_RULES.md` and `DATA_MODEL.md`.
