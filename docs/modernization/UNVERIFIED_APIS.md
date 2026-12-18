# Unverified APIs and facts (Windows Mobile 6.5 edition)

No Compact Framework, SQL Server Compact or Windows Mobile SDK was available, and nothing was compiled against them. Everything below was written **from memory** and is marked `UNVERIFIED` in the source where it matters. Treat each as a first thing to check when the project is opened in Visual Studio 2008.

| Item | Where | What was assumed |
| --- | --- | --- |
| `System.Data.SqlServerCe` 3.5 types (`SqlCeConnection`, `SqlCeCommand`, `SqlCeEngine`, `SqlCeParameter`) | `SqlCeStore.cs` | Names, `CreateDatabase()`, parameter syntax `@name`; type-checked only against my own stub `tools/qa/SqlCeStub.cs`, which proves nothing about the real assembly |
| SQL CE SQL dialect | `SqlCeStore.cs` | `NVARCHAR`, `INT IDENTITY`, `NTEXT`; no `LIMIT`; no sub-select in `DELETE` (so two statements are used); parameters not allowed in some positions, so some values are inlined after escaping |
| Assembly reference | `PinsMobile.csproj` | `System.Data.SqlServerCe, Version=3.5.1.0, PublicKeyToken=3be235df1c8d2ad3` |
| Project and solution format | `.csproj`, `.sln` | VS2008 smart-device project: `ProjectTypeGuids`, `PlatformFamilyName=PocketPC`, `TargetFrameworkVersion=v3.5`, `NativePlatformName`; never opened in any IDE |
| Compact Framework member availability | all UI files | Only members I believe exist in CF 3.5 WinForms (`ComboBox.DropDownStyle` was removed for that reason); no `Form.WindowState` tricks, no `Application.DoEvents` reliance; `Cursor.Current = Cursors.WaitCursor` used |
| `HttpWebRequest` on CF | `ApiClient.cs` | `Timeout`, `ReadWriteTimeout` absent on CF; only `Timeout` set; `Headers.Add` for `X-Pins-Token`; requests built with `ContentLength` set |
| Default server `http://ppp_peer:8085` | `Session.cs`, settings | Name of the ActiveSync/Mobile Device Center host from the device's side (from memory). The backend binds **127.0.0.1 only**, so a device or emulator cannot reach it without a user-run loopback bridge; see `ACCESS_ROUTES.md` |
| Soft-key menus | `MainForms.cs` etc. | `MainMenu`/`MenuItem` as the left/right soft keys; not shown on a device |
| `Environment.GetFolderPath`/application path | `Program.cs` | `.sdf` location next to the executable via `Assembly.GetExecutingAssembly().GetName().CodeBase` |
| Screen layout | all forms | 240x320 (QVGA) portrait assumed with docked controls; VGA/landscape/square not considered |
| Era dates | docs | From Wikipedia fetched 2026-12-18 (see `DECISIONS.md`); CF-to-OS pairing and SDK requirements were **not** confirmed by any fetched page |

## Not guessed, but also not executed
C# 2.0 language level is *checked* by the desktop 3.5 compiler (`/langversion:ISO-2`), so syntax is real; the *library* surface of the 12 portable files is the desktop framework's, which is a superset of CF's.
