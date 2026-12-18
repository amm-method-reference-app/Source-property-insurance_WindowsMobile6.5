# Static validation results (Windows Mobile 6.5 edition)

Run on 2026-12-18 on the host described in `STATUS.md`. Full reproduction: `powershell -File scripts\test.ps1 -Mutate`.

| Check | State | Result |
| --- | --- | --- |
| `tools/qa/contract-check.py` (client text vs live backend, 20 operations, 20 permission probes) | Verified by execution (of the checker and backend; the client is parsed, not run) | PASS, 0 problems |
| `contract-check.py --mutate` | Verified by execution | 12 of 12 breakages caught |
| Backend tests (`tests/py`) | Verified by execution | 78 tests OK |
| Byte comparison of `backend/`, `db/`, `config/`, `tests/py` with the Backbone edition | Verified by execution | 0 differences |
| C# 2.0 compile, 12 portable files (`/langversion:ISO-2`) | Compile-only | Compiled (desktop framework references) |
| C# compile with SQL CE stub, 14 files | Compile-only | Compiled (stub is from memory) |
| Self-test compile as exe | Compile-only | Compiled; **not run** (execution blocked by host policy) |
| Era-profile scan (no `var`, lambdas, LINQ, `async`, `$""`, generics beyond CF era, designer files) | Statically checked | 0 findings |
| Project-file list lists every source file | Statically checked | PASS |
| UNVERIFIED markers on from-memory APIs | Statically checked | Present |
| No hard-coded credentials | Statically checked | PASS |
| Compile of `PinsMobile.csproj` for Compact Framework | **Not run** | No MSBuild smart-device targets or CF assemblies |
| Self-test execution, device/emulator, SQL CE, UI | **Not run** | Not available / blocked |

Nothing in this table claims that the application builds or runs on Windows Mobile.
