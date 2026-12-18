# Routes to a runnable environment (Windows Mobile 6.5 edition)

Nothing here has been done on your behalf: no forms submitted, no mail sent, no downloads made.

## Official routes
| Route | Notes |
| --- | --- |
| Your own organisation's MSDN / Visual Studio subscription | Visual Studio 2008 and the Windows Mobile 6 SDK were distributed to subscribers; availability today depends on the subscription. Check Microsoft's current download and lifecycle pages: the products are out of support and some downloads have been withdrawn |
| Microsoft's lifecycle and download pages | Use only official Microsoft sources. Treat any downloaded installer as untrusted until its publisher signature and hash are checked |
| A virtual machine with an old Windows (XP SP3 / 7) and Visual Studio 2008 | Keep it isolated from your network; the toolchain is unsupported and unpatched |
| A physical Windows Mobile 6.x device | Rare today; needs the Device Center bridge in BRING-UP.md step 2 |

Not recommended and not suggested by this repository: cracked or unofficial installers, or "abandonware" mirrors of unknown provenance.

## Draft request to your IT or licensing contact (edit the placeholders)
> Subject: Access to Visual Studio 2008 and the Windows Mobile 6 SDK for a legacy-modernization sample
>
> Hello <name>, I am <your name> at <company> (<email>). For a Method-as-Code modernization exercise I need to build and run a small C# sample for Windows Mobile 6.5 (.NET Compact Framework 3.5, SQL Server Compact 3.5) in an isolated VM. Could you tell me whether our subscription includes Visual Studio 2008 with the smart-device tools and the Windows Mobile 6 Professional SDK, and how to obtain them under our licence? The sample uses synthetic data only and no network access beyond loopback.
