# Bring-up guide (Windows Mobile 6.5 edition)

Nothing in this guide has been run: the repository was produced on a PC without Visual Studio, the Compact Framework, the Windows Mobile SDK or an emulator. **Send the first real error you meet back** so fixes use real output.

## 1. Start the backend (on a PC with Python 3; this part is verified)
```powershell
$env:PINS_DEMO_PASSWORD = '<choose a 10+ character password with letters and digits>'
./scripts/setup.ps1      # data/pins-demo.db: 120 customers, 12 users demo01..demo12 (demo05 = administrator)
./scripts/run.ps1        # http://127.0.0.1:8085, loopback only
```
Sign in as `demo01` (agent), `demo03` (underwriter), `demo06` (adjuster) or `demo05` (administrator) with the password you chose.

## 2. Let the handheld reach the backend (UNVERIFIED)
The server binds to the PC's loopback and has no option to change that (deliberate). A device or emulator therefore cannot connect directly. You must provide a bridge yourself, for example a local port forward from a non-loopback address of the PC to 127.0.0.1:8085, restricted by firewall to the emulator or device. Then set the app's **Settings > Server URL** to that address. The default `http://ppp_peer:8085` is a guess at the Device Emulator's cradled-host name and is **unverified**. Do not expose the server to a network: it holds synthetic data but has demo-grade security (see KNOWN_LIMITATIONS).

## 3. Toolchain to build and run the app (historical profile; none installed here)
| Need | Notes |
| --- | --- |
| Visual Studio 2008 (Professional or higher) with the smart-device development tools | Opens `src/PinsMobile.sln`. Project format is from memory: if it does not open, create a new *Smart Device > Windows Mobile 6 Professional* C# project and add the 14 files from `src/PinsMobile/` |
| Windows Mobile 6 Professional SDK | Provides the Compact Framework references and the Device Emulator images |
| .NET Compact Framework 3.5 on the target | The project targets v3.5. Retargeting to v2.0 should work (no 3.5 API is used) but is untested |
| SQL Server Compact 3.5 for devices | The device assembly `System.Data.SqlServerCe` (3.5.x) must be referenced and the SQL CE device CAB installed on the device or emulator. File names and versions: check the installed SQL CE 3.5 SDK |
| ActiveSync (XP) or Windows Mobile Device Center (Vista/7) | For the cradle connection and deployment |

## 4. Build and first run
1. Open the solution, select *Windows Mobile 6 Professional Emulator*, build. Expect first-build errors in `SqlCeStore.cs` (assembly version or API differences) and possibly in the project file.
2. Deploy and start. The app creates `pinsmobile.sdf` next to the executable on first start.
3. Sign in online, open Customers, then use **Outbox > Show sync log** to follow sync activity.

## 5. Offline test script (manual)
1. Sign in as `demo01` online. Search customers (they are cached).
2. Turn the connection off (stop the bridge). Choose **Sign out**, then **Work offline**.
3. Create a customer and add a property to it: both are saved on the device and show in **Outbox** as PENDING. Edit its phone number: the pending create is updated, no second item is queued.
4. Restore the connection, sign in, **Sync now**. Expect `Done 2` and the customer to get a server reference (e.g. `C0000....`).
5. Conflict: with the connection on, change a customer's phone on the PC (another session), then edit the same customer's phone on the device while offline, then sync: expect CONFLICT; resolve it from the Outbox.

## 6. Run the self-test (`tests/SelfTest/SelfTest.cs`)
Compile on any PC with the .NET Framework 3.5 compiler and run it there (Windows policies on some machines block running freshly built programs):
`csc /target:exe /langversion:ISO-2 /out:SelfTest.exe /r:System.dll src\PinsMobile\Json.cs src\PinsMobile\Rules.cs src\PinsMobile\Models.cs src\PinsMobile\ApiClient.cs tests\SelfTest\SelfTest.cs` then `SelfTest.exe`. (That exact file list compiles with the .NET Framework 3.5 compiler on the host that built this repository; running it was blocked there.) Expect `N passed, 0 failed`. Its golden values are checked against the real backend by `tools/qa/contract-check.py`.
