# Dependency inventory (Windows Mobile 6.5 edition)

Nothing third-party is bundled in this repository. Every platform component below is a Microsoft product used under its own licence and is **not** distributed here.

## Client
| Component | Version / profile | Purpose | Bundled | Observed on the build host |
| --- | --- | --- | --- | --- |
| .NET Compact Framework | 3.5 (project targets v3.5; code is C# 2.0 language level) | Runtime, WinForms subset, `HttpWebRequest` | No | **Absent** |
| Windows Mobile 6 Professional SDK | 6.x | Compact Framework references, Device Emulator | No | **Absent** |
| SQL Server Compact 3.5 for devices | 3.5.x (`System.Data.SqlServerCe` 3.5.1.0, token `3be235df1c8d2ad3`: from memory, unverified) | Local `.sdf` database | No | **Absent** |
| Visual Studio 2008 smart-device tools | VS2008 | Project/solution format | No | **Absent** |
| .NET Framework 3.5 C# compiler (desktop) | 3.5.30729.9151 | Compile-only check | No | Present |
| Python | 3.14.11 here; backend written for 2.7/3.x subset | Backend and QA tools | No | Present |

## Backend (shared, unchanged)
Python standard library only; SQLite 3 via `sqlite3`. No pip packages.

## Obsolescence notes (for modernization)
Windows Mobile 6.x, the Compact Framework and SQL CE 3.5 are out of support (SQL CE page lists support dates of 2018 for 3.5; Windows Mobile ended 2010-2020 by device). The backend's PBKDF2-SHA1 at 10,000 iterations and plain HTTP are demo-grade.
