# Functional inventory and workflow trace (Windows Mobile 6.5 edition)

"Verified" below means only what `STATUS.md` says: the **request shape, fields and rules** are checked against the live backend by `tools/qa/contract-check.py`. No screen has been run.

## Forms (14, all in `src/PinsMobile`)
| Form | File | Purpose | Permission gate on its buttons |
| --- | --- | --- | --- |
| `LoginForm` | MainForms.cs | Sign in, work offline (cached identity), settings | - |
| `MainForm` | MainForms.cs | Menu, sync now, sign out, status line | Customers/Policies `CUSTOMER_READ`; Claims `CLAIM_WRITE` |
| `SettingsForm` | MainForms.cs | Server URL, timeout, clear cache | - |
| `OutboxForm` | MainForms.cs | Queued changes: retry, discard, resolve conflict, sync log | - |
| `CustomerListForm`, `CustomerForm` | CustomerForms.cs | Search, detail with properties and policies | New/Edit/Add property: `CUSTOMER_WRITE`; Quote: `POLICY_QUOTE` |
| `CustomerEditForm`, `PropertyForm`, `QuoteForm` | CustomerForms.cs | Create/edit contact, add property, estimate and submit quote | as above |
| `PolicyListForm`, `PolicyForm`, `FnolForm` | PolicyClaimForms.cs | Search, detail with events, bind/activate, lodge claim | Bind/Activate `POLICY_BIND`; FNOL `CLAIM_WRITE` |
| `ClaimListForm`, `ClaimForm` | PolicyClaimForms.cs | Search by status / fraud, reserve, fraud flag, pay, settle, deny, close | Reserve/fraud/settle/deny/close `CLAIM_WRITE`; Pay `CLAIM_PAY` |

## Operations
20 backend operations are called (see `API_CONTRACT.md`). Six are queueable offline: `CUSTOMER_CREATE`, `CUSTOMER_UPDATE`, `PROPERTY_ADD`, `CLAIM_FNOL`, `CLAIM_RESERVE`, `CLAIM_FRAUD`. Online-only: quote, bind, activate, pay, settle, deny, close.

## Workflow traces (entry -> rules -> backend -> storage)
| Workflow | Path | Checked |
| --- | --- | --- |
| Create customer | `CustomerEditForm.OnSave` -> `Workbench.CreateCustomer` (`Validators`: name <= 80, email <= 80, phone <= 20, dob real and not future) -> online: `ApiClient.CreateCustomer` -> `customers/create`; offline: local id (negative), `SqlCeStore.SaveCustomer`, `Enqueue(CUSTOMER_CREATE)` | Request shape and limits against backend; offline path **Not run** |
| Sync a created customer and its property | `MainForm.OnSync` -> `SyncEngine.Run` -> `customers/create`, id map local->server, `ReplaceCustomerId`, then `customers/add_property` with the mapped id | Payload keys written = keys read (contract check); runtime **Not run** |
| Quote | `QuoteForm` -> `Rating.Estimate` (display only) -> `Workbench.Quote` (online only; sum insured <= 120% of replacement value; deductible 0..sum) -> `policies/quote` | Rating constants and tiers equal the backend; 6 golden premiums re-verified against the backend |
| Bind / activate | `PolicyForm` -> `Workbench.Bind/Activate` (status gate `QUOTE`/`BOUND`) -> `policies/bind`, `policies/activate` | Request shapes and gates verified; screens **Not run** |
| Lodge claim | `FnolForm` -> `Workbench.Fnol` (ACTIVE only; loss date real, not future; description <= 400) -> `claims/fnol` or outbox | Shapes and limits verified. The server also checks the loss date against the policy term; the client does **not**, so an offline claim can be refused later (becomes FAILED) |
| Claim money | `ClaimForm` -> `Workbench.SetReserve` (queueable), `Pay` (online; > 0 and <= reserve) -> `claims/set_reserve`, `claims/pay` | Shapes verified; the approval limit and ledger posting are server rules, not mirrored |
| Authorization | Buttons hidden by `Session.Can(...)` from `auth/whoami.permissions`; the server enforces. The checker probes 20 gate/role pairs live | Verified at the server; UI hiding **Not run** |
| Persistence after restart | `SqlCeStore` writes `.sdf` on every change | **Not run** |
