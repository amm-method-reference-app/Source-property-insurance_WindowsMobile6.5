// PINS Mobile (Windows Mobile 6.5 edition) - console self-test of the portable logic (money, dates, rating, JSON, reply handling).
// STATUS: compile-checked only (scripts/compile-check.ps1, pass 3). NOT RUN: this machine's Windows policy blocks running freshly built programs,
// and the task rules forbid bypassing that. Run it on a PC or in the device emulator: see docs/BRING-UP.md.
// The golden values below were produced by the real backend (backend/pins/rules.py) and are re-verified against it by
// tools/qa/contract-check.py on every run, so a wrong expectation here fails that check even though this program has not been executed.
using System;
using Pins.Mobile;

public static class SelfTest
{
    private static int passed;
    private static int failed;

    private static void Check(bool ok, string what)
    {
        if (ok) { passed++; }
        else { failed++; Console.WriteLine("FAIL  " + what); }
    }

    private static void RatingCase(long si, long ded, string construction, int yearBuilt, int currentYear, bool flood, long premium, bool referral)
    {
        RatingEstimate r = Rating.Estimate(si, ded, construction, yearBuilt, currentYear, flood, Rating.DefaultReferralThreshold);
        Check(r.Premium == premium && r.Referral == referral, "rating " + si + "/" + ded + "/" + construction + "/" + yearBuilt + " expected " + premium + " got " + r.Premium);
    }

    private static void MoneyCase(string text, long cents)
    {
        Check(Money.Parse(text, "Amount") == cents, "money " + text);
    }

    private static void MoneyBad(string text)
    {
        try { Money.Parse(text, "Amount"); Check(false, "money " + text + " should be refused"); }
        catch (RuleException) { passed++; }
    }

    public static int Main()
    {
        RatingCase(25000000L, 250000L, "BRICK", 1995, 2026, false, 83125L, false);
        RatingCase(25000000L, 500000L, "WOOD", 1950, 2026, true, 172756L, true);
        RatingCase(10000000L, 0L, "STEEL", 2020, 2026, false, 26775L, false);
        RatingCase(60000000L, 1200000L, "CONCRETE", 1980, 2026, false, 195615L, true);
        RatingCase(8000000L, 80000L, "WOOD", 1900, 2026, true, 58353L, true);
        RatingCase(30000000L, 300000L, "BRICK", 2010, 2026, false, 99750L, false);

        MoneyCase("1,234.5", 123450L);
        MoneyCase("0.05", 5L);
        MoneyCase("100", 10000L);
        MoneyCase("9999999999999.99", 999999999999999L);
        MoneyBad("12.345");
        MoneyBad("abc");
        MoneyBad(".5");
        MoneyBad("5.");
        Check(Money.ToDecimalString(123450L) == "1234.50", "decimal string");
        Check(Money.Display(123456789L) == "1,234,567.89", "display");

        DateTime d;
        Check(Dates.TryParse("2024-02-29", out d), "leap day accepted");
        Check(!Dates.TryParse("2023-02-29", out d), "non-leap day refused");
        Check(!Dates.TryParse("2024-13-01", out d), "month 13 refused");
        Check(!Dates.TryParse("2024-1-01", out d), "short month refused");

        JsonNode n = JsonNode.Parse("{\"ok\":true,\"data\":{\"id\":7,\"name\":\"A\\\"B\",\"list\":[1,2]}}");
        Check(n.Bool("ok") && n.Obj("data").Long("id") == 7 && n.Obj("data").Str("name") == "A\"B" && n.Obj("data").Arr("list").Count == 2, "json read");
        Check(JsonWriter.Object("a", "x\"y", "b", 5, "c", true, "d", null) == "{\"a\":\"x\\\"y\",\"b\":5,\"c\":true,\"d\":null}", "json write");
        Check(ApiClient.Unwrap(200, "{\"ok\":true,\"data\":42}").AsLong() == 42, "bare number reply");
        try { ApiClient.Unwrap(403, "{\"ok\":false,\"code\":\"denied\",\"message\":\"no\"}"); Check(false, "denied reply should throw"); }
        catch (ApiException ex) { Check(ex.HttpStatus == 403 && ex.Code == "denied" && !ex.Network, "denied reply classified"); }

        Check(ClaimRules.CanMove("OPEN", "SETTLED") && !ClaimRules.CanMove("CLOSED", "OPEN") && !ClaimRules.CanMove("SETTLED", "DENIED"), "claim machine");

        Console.WriteLine(passed + " passed, " + failed + " failed");
        return failed == 0 ? 0 : 1;
    }
}
