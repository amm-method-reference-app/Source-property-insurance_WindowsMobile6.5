# Decisions and sources (Windows Mobile 6.5 edition)

Web search was **unavailable** in the session that built this repository (the search tool returned an error). Facts below come from pages fetched directly (Wikipedia, 2026-12-18); each states what the page said and what it did **not** say. Wikipedia is a secondary source: none of this was checked against Microsoft documentation.

## Era and version facts used
| Fact | Source and what it said |
| --- | --- |
| Windows Mobile 5.0 released May 2005 (CE 5.0); 6.0 on 2007-02-12 (CE 5.2); 6.1 announced 2008-04-01; 6.5 to manufacturers 2009-05-11, first devices late October 2009; last update 6.5.3 on 2010-02-02 (the page also mentions 6.5.5, leaked January 2010, and contradicts itself on which is final) | en.wikipedia.org/wiki/Windows_Mobile. Earlier: Pocket PC 2000 on 2000-04-19, Pocket PC 2002 on 2001-10-04, Windows Mobile 2003 on 2003-06-23 |
| .NET Compact Framework 2.0 RTM October 2005; 3.5 RTM 2007-11-19; 3.5 updates through 2011; Visual Studio .NET 2003, 2005 and 2008 named as the tools; CF 3.5 also runs apps built for 1.0 and 2.0; Windows Mobile 2003, 5.0, 6.0, 6.1, 6.5 listed as supported platforms | en.wikipedia.org/wiki/.NET_Compact_Framework. The page does **not** tie each CF version to each OS version |
| SQL Server Compact 3.5 released 2008-02-19; databases are single `.sdf` files up to 4 GB; 3.0 (2006-01-14), 3.1 (2007-02-19), 4.0 (2011-04-13) | en.wikipedia.org/wiki/SQL_Server_Compact. The page does **not** say which Windows Mobile versions run which SQL CE version |
| Not obtained | The Windows Mobile 6 Professional SDK system requirements; whether SQL CE 3.5 for devices needs a separately installed CAB on Windows Mobile 6.5; ActiveSync / Windows Mobile Device Center emulator networking details. All are treated as **unverified** where they appear |

## Choices
| Choice | Reason |
| --- | --- |
| C# 2.0 syntax, .NET Compact Framework 2.0/3.5 profile, Windows Forms, SQL CE 3.5, Windows Mobile 6.x (Professional touch-screen) | The stack the owner asked for, 2007-2010. The era requested was 2000-2010; Windows Mobile 6.x with CF 3.5 and SQL CE 3.5 only exist from 2008, so this edition covers the **late** part of the range. Earlier Pocket PC 2002/2003 stacks (CF 1.0, no SQL CE 3.5) are not represented |
| No LINQ, lambdas, `var`, generics-heavy code, `System.Net.Http`, JSON libraries | They do not exist in the CF 2.0 profile or the era; the compile check runs at `/langversion:ISO-2` and the contract check fails if one is added |
| Hand-written JSON and HTTP (`HttpWebRequest`) | The Compact Framework had no JSON library; `HttpWebRequest` is the period transport |
| SQL CE 3.5 behind an `IStore` interface, one implementation | Keeps every SQL CE call in one file so the rest compiles and is checked without the SQL CE assembly |
| Cache plus outbox, six queueable operation types | Typical period approach to intermittent connectivity. Money movements, bind/activate and quote are never queued because the server must decide them |
| Backend reused unchanged (`backend/`, `db/` byte-identical to the Backbone edition, checked by hash on 2026-12-18) | Required by the brief ("without modifying its functionality") |
| Code-built docked layouts, no designer files | Designer files could not be generated and checked here; code-built layouts are easier to review |

## Deviations from the requested profile
* Era covers 2007-2010, not 2000-2010 (above).
* The historical build and run toolchain (Visual Studio 2008, Windows Mobile 6 Professional SDK, Device Emulator, SQL CE for devices) was not available. **No claim is made that the project opens, builds or runs in them.**
* No installer (`.cab`) is produced.
