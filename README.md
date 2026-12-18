# PINS Mobile - Windows Mobile 6.5 edition (C# / .NET Compact Framework 3.5 / SQL Server Compact 3.5)

A synthetic **field-agent handheld client** for the PINS property-insurance training backend. It is a legacy-application sample for Method as Code modernization (target: native SwiftUI / Jetpack Compose, or Flutter / React Native). Era profile: Windows Mobile 6.x, 2007-2010 (requested 2000-2010; see `docs/DECISIONS.md`).

> **Status: source-complete, not run on any Windows Mobile device or emulator.** What has actually been done:
>
> | State | What |
> | --- | --- |
> | **Verified by execution** | Backend contract check (a live PINS backend is started and the client's requests, fields and rules are compared with it), 12 of 12 deliberate breakages caught; the backend's 78 Python tests pass |
> | **Compile-only** | The 12 portable C# files compile with the .NET Framework 3.5 C# compiler at C# 2.0 language level against the **desktop** framework. `SqlCeStore.cs` and `Program.cs` compile only against a from-memory stub of SQL CE. Nothing was compiled against the Compact Framework, the Windows Mobile SDK or the real SQL CE assembly |
> | **Not run** | The app on a device or emulator; the C# self-test (compiled, never executed: this host blocks running freshly built programs); SQL CE storage; WinForms screens |
>
> Details: [docs/STATUS.md](docs/STATUS.md), [docs/modernization/STATIC_VALIDATION.md](docs/modernization/STATIC_VALIDATION.md).

## What it does
Sign in; search and open customers; create and edit customers; add properties; estimate a premium on the device and submit a quote; list and open policies; bind and activate; lodge a first notice of loss (FNOL); work claims (reserve, fraud flag, pay, settle, deny, close). Everything is cached in SQL CE; a **cache-and-outbox** design lets six safe operations be captured offline and replayed later (`Sync now`), with conflict handling for contact edits. Money movements and policy status changes are online-only by design.

14 forms, 20 backend operations called, 6 queueable operation types. See [docs/modernization/FUNCTIONAL_INVENTORY.md](docs/modernization/FUNCTIONAL_INVENTORY.md).

## Layout
```
src/PinsMobile/            14 C# files + PinsMobile.csproj (VS2008 smart-device project), src/PinsMobile.sln
tests/SelfTest/            console self-test of money, dates, rating, JSON, reply handling (compiled, not run)
tests/py/                  the backend's 78 Python tests (unchanged)
backend/ db/ config/       the shared PINS backend (Python, SQLite) - byte-identical to the Backbone and Knockout editions
tools/qa/                  contract-check.py (live backend vs client), SqlCeStub.cs (compile-only stand-in)
scripts/                   setup / run / test / compile-check / count-loc (PowerShell)
docs/                      spec, status, bring-up, decisions, access routes, modernization notes, two HTML pages
```

## Quick start (on a PC with Python 3; the .NET Framework 3.5 C# compiler for the compile check)
```powershell
$env:PINS_DEMO_PASSWORD = '<choose a 10+ character password with letters and digits>'   # never stored
./scripts/setup.ps1            # creates data/pins-demo.db, seeds 120 synthetic customers, provisions 12 demo users
./scripts/run.ps1              # backend on http://127.0.0.1:8085 (loopback only)
./scripts/test.ps1 -Mutate     # contract check (+12 mutations), 78 backend tests, compile-only check
```
Building and running the handheld app needs the original toolchain: [docs/BRING-UP.md](docs/BRING-UP.md). **The backend listens on the PC's loopback only and this repository does not change that**, so a device or emulator cannot reach it without a bridge you set up yourself: [docs/BRING-UP.md](docs/BRING-UP.md) step 2.

## Documents
[STATUS](docs/STATUS.md) - [BRING-UP](docs/BRING-UP.md) - [DECISIONS and sources](docs/DECISIONS.md) - [ACCESS_ROUTES (licences, draft request)](docs/ACCESS_ROUTES.md) - [CLIENT_SPEC](docs/CLIENT_SPEC.md) - [Architecture](docs/modernization/CURRENT_STATE_ARCHITECTURE.md) - [Functional inventory and workflow trace](docs/modernization/FUNCTIONAL_INVENTORY.md) - [Backend integration](docs/modernization/BACKEND_INTEGRATION.md) - [API contract (generated)](docs/modernization/API_CONTRACT.md) - [Dependencies](docs/modernization/DEPENDENCY_INVENTORY.md) - [Unverified APIs](docs/modernization/UNVERIFIED_APIS.md) - [Known limitations](docs/modernization/KNOWN_LIMITATIONS.md) - [Static validation](docs/modernization/STATIC_VALIDATION.md) - [Business rules](docs/modernization/BUSINESS_RULES.md) - [Data model](docs/modernization/DATA_MODEL.md) - [Project summary (HTML)](docs/project-summary.html) - [Token usage and time (HTML)](docs/token-usage-and-time.html)

## Size (`scripts/count-loc.ps1`, code lines = non-blank, non-comment-only)
Application + tests **5,179** (client C# 2,714; shared Python backend 1,738; tests 727). QA tooling 830; SQL 104; PowerShell 108; project files 102. The client written for this edition is 2,714 lines, below the ~10,000 default; nothing was padded.

## Licence
No `LICENSE` file is included. Choose one before publishing. All data is synthetic; no real people, accounts or credentials. SQL Server Compact, the .NET Compact Framework and the Windows Mobile SDK are **not** bundled and are Microsoft products under their own terms.
