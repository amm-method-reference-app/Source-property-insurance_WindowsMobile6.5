# Status and Evidence (Windows Mobile 6.5 edition)

Three states: **Verified by execution**, **Statically checked / compile-only**, **Not run**. Host: Windows 11 Home, Python 3.14.11, C# compiler 3.5.30729.9151 (`C:\Windows\Microsoft.NET\Framework\v3.5\csc.exe`), desktop System.Windows.Forms 2.0.50727.9157. No Visual Studio, no Compact Framework, no Windows Mobile SDK, no emulator, no SQL CE, no git. Date of the runs: 2026-12-18.

## Verified by execution
| Item | Command | Result |
| --- | --- | --- |
| Client versus live backend | `python -W ignore -I tools/qa/contract-check.py` | A real PINS backend is started on 127.0.0.1 (throw-away demo database); a scripted scenario sends the client's requests over HTTP and walks all 20 operations the client uses; 20 permission-gate probes (role with permission not refused, role without it gets 403). PASS, 0 problems |
| The checker can fail | `... contract-check.py --mutate` | 12 of 12 deliberate breakages caught (route name, argument name, response field, argument JSON type, rating constant, claim status machine, field limit, permission gate, sync reading a key nobody writes, modern language feature, file dropped from the project, payload key mismatch) |
| Backend unit + integration tests | `scripts/test.ps1` (runs `unittest discover` in `tests/py`) | Ran 78 tests, OK (12.5 s) |

What the contract check reads from the client is **text analysis only**: the client code itself is not executed.

## Compile-only (nothing executed)
`scripts/compile-check.ps1`, with the .NET Framework 3.5 C# compiler at `/langversion:ISO-2` (C# 2.0):

| Pass | Files | Result | What it proves |
| --- | --- | --- | --- |
| 1 | 12 portable files (everything except `SqlCeStore.cs` and `Program.cs`) | **Compiled** | Valid C# 2.0; references resolve against the **desktop** System, System.Data, System.Drawing, System.Windows.Forms |
| 2 | all 14 + `tools/qa/SqlCeStub.cs` | **Compiled** | `SqlCeStore.cs`/`Program.cs` are internally consistent with a **from-memory stub** of SQL CE. Proves nothing about the real assembly |
| 3 | 12 portable files + `tests/SelfTest/SelfTest.cs` as an executable | **Compiled, not run** | The self-test is valid code. This host's Windows Application Control blocks running freshly built programs, and bypassing that is not permitted, so the self-test result is **unknown** |

**Not claimed:** compilation of the actual target project (`PinsMobile.csproj`) for the Compact Framework. MSBuild, the smart-device targets and the Compact Framework reference assemblies are absent.

## Not run
The app on any Windows Mobile 6.x device or emulator; the Compact Framework runtime; SQL Server Compact 3.5 storage (`SqlCeStore`) against a real database; WinForms layout on QVGA/VGA screens; the HTTP client against a server from a device; the self-test program; Visual Studio 2008 opening the project and solution; anything touching ActiveSync / Windows Mobile Device Center.

## Defects found and fixed
**Found by running the contract check** (all were in my checker, not in the client): the claim-status-machine parser read the whole `Rules.cs` file and picked up the construction `switch` as if it were a status machine; the minimum-year rule was read from the wrong method; the sync-side payload-key reader mixed several operations together. Each was fixed by narrowing the parser to the right method, not by loosening a rule, and the 12 mutations were re-run afterwards.

**Changed after reading the code against remembered Compact Framework / SQL CE limits (not found by any run)**: `ComboBox.DropDownStyle` removed (believed absent from the Compact Framework); parameter-versus-literal comparisons in `SqlCeStore` replaced by dynamically built SQL; a sub-select inside a DELETE replaced by two statements; `BringToFront` removed from the layout helpers so docked controls stack as intended; a sync item whose customer failed to create is now failed instead of left pending forever; customers created offline stay visible in the list while online. Every judgement about SQL CE and the Compact Framework in this paragraph is from memory and **unverified** (see UNVERIFIED_APIS.md).
## Size (`scripts/count-loc.ps1`, measured after the last source edit)
Application + tests code lines **5,179** = client C# 2,714 + shared Python backend 1,738 + tests 727 (SelfTest.cs 64, backend Python tests 663). QA tooling 830; SQL 104; PowerShell 108; project files 102.
