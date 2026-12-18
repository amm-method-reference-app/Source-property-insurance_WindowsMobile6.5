# Known limitations (Windows Mobile 6.5 edition)

## Verification limits (most important)
1. **Not compiled for the real target.** The project was never built against the Compact Framework or the real SQL CE assembly (neither is installed). Only compile-only checks on the desktop 3.5 compiler were done; see `STATIC_VALIDATION.md`.
2. **Not run anywhere.** No emulator, device or UI was started. The C# self-test compiled but could not be run: Windows Application Control on this machine blocks freshly built executables, and no workaround was attempted.
3. The SQL CE store, the HTTP client on CF, and every screen are therefore **unverified**.

## Design limits
4. **Network calls run on the UI thread** (Compact Framework 2.0-era style with a wait cursor). A slow server freezes the form until the timeout (default 15 s).
5. **Offline identity gate:** offline sign-in accepts a previously cached identity without a password check (the password is never stored). It exposes only cached data and queues work, which the server still authorizes at sync, but anyone holding the handheld could browse the cache. A real design needs device encryption or a PIN.
6. Offline claims are not checked against policy term or status; the server can reject them later (they then show as FAILED in the outbox).
7. Customer contact edits conflict-check against `base_email`/`base_phone` only; no other field is compared.
8. Money movements, quote, bind and activate are online-only by design.
9. Rating shown on the quote form is an **estimate** mirroring server constants; the server's premium is authoritative.
10. No paging: lists show at most the server's configured maximum (default 200).
11. Documents, billing, reinsurance, underwriting queues, reports, administration and batch jobs of the web editions are **not** part of the mobile client (it covers customers, policies and claims only).
12. QVGA portrait layout only; no landscape, high-DPI or square-screen handling.

## Security limits
13. Plain HTTP over loopback or a bridge; no TLS. The token is kept in memory only; the `.sdf` database is unencrypted and holds synthetic data only.
14. The backend's demo-grade password hashing (PBKDF2-SHA1, 10,000 iterations) is unchanged by design. Demo passwords come from `PINS_DEMO_PASSWORD`.
15. A device cannot reach the backend (bound to 127.0.0.1 only) without a user-run bridge; the repository supplies none.

## Era limits
16. Covers roughly 2007-2010 (CF 3.5 and SQL CE 3.5), not the full 2000-2010 range of the request; earlier Pocket PC / eVC / CF 1.0 stacks were not attempted.

## Repository limits
17. No `LICENSE` file is included; the owner must choose one before publishing. No git history; nothing was committed or pushed.
18. Token and time usage for the build are unavailable (see `docs/token-usage-and-time.html`).
