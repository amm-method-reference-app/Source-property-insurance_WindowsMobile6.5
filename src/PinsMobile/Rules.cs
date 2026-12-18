// PINS Mobile (Windows Mobile 6.5 edition) - client-side business rules.
// These mirror backend/pins/rules.py so the handheld can reject bad input before a round trip.
// The server stays authoritative; see docs/CLIENT_SPEC.md section 5. C# 2.0 syntax only.
using System;
using System.Globalization;
using System.Text;

namespace Pins.Mobile
{
    /// <summary>Thrown for input the client refuses. The message is shown to the user as is.</summary>
    public class RuleException : Exception
    {
        public RuleException(string message) : base(message) { }
    }

    /// <summary>Money is always whole cents (long). No floating point anywhere.</summary>
    public static class Money
    {
        public static long Parse(string text, string label)
        {
            if (text == null) { throw new RuleException(label + " is required"); }
            string t = text.Trim().Replace(",", "");
            if (t.Length == 0) { throw new RuleException(label + " is required"); }
            int dot = t.IndexOf('.');
            string whole = dot < 0 ? t : t.Substring(0, dot);
            string frac = dot < 0 ? "" : t.Substring(dot + 1);
            if (whole.Length < 1 || whole.Length > 13 || frac.Length > 2 || (dot >= 0 && frac.Length == 0)) { throw new RuleException(label + " is not a valid amount"); }
            for (int i = 0; i < whole.Length; i++) { if (whole[i] < '0' || whole[i] > '9') { throw new RuleException(label + " is not a valid amount"); } }
            for (int i = 0; i < frac.Length; i++) { if (frac[i] < '0' || frac[i] > '9') { throw new RuleException(label + " is not a valid amount"); } }
            long cents = Int64.Parse(whole, CultureInfo.InvariantCulture) * 100;
            if (frac.Length > 0) { cents += Int64.Parse((frac + "0").Substring(0, 2), CultureInfo.InvariantCulture); }
            return cents;
        }

        public static long ParsePositive(string text, string label)
        {
            long c = Parse(text, label);
            if (c <= 0) { throw new RuleException(label + " must be greater than zero"); }
            return c;
        }

        /// <summary>Decimal string with exactly two places, as the backend's Money.parse accepts it.</summary>
        public static string ToDecimalString(long cents)
        {
            string sign = cents < 0 ? "-" : "";
            long c = cents < 0 ? -cents : cents;
            return sign + (c / 100).ToString(CultureInfo.InvariantCulture) + "." + (c % 100).ToString("00", CultureInfo.InvariantCulture);
        }

        /// <summary>Display form with thousands separators, e.g. 1,234.50.</summary>
        public static string Display(long cents)
        {
            string sign = cents < 0 ? "-" : "";
            long c = cents < 0 ? -cents : cents;
            string whole = (c / 100).ToString(CultureInfo.InvariantCulture);
            StringBuilder sb = new StringBuilder();
            for (int i = 0; i < whole.Length; i++)
            {
                if (i > 0 && (whole.Length - i) % 3 == 0) { sb.Append(','); }
                sb.Append(whole[i]);
            }
            return sign + sb.ToString() + "." + (c % 100).ToString("00", CultureInfo.InvariantCulture);
        }
    }

    public static class Dates
    {
        /// <summary>Strict yyyy-MM-dd. Returns false for anything else, including impossible dates.</summary>
        public static bool TryParse(string text, out DateTime date)
        {
            date = DateTime.MinValue;
            if (text == null) { return false; }
            string t = text.Trim();
            if (t.Length != 10 || t[4] != '-' || t[7] != '-') { return false; }
            int y, m, d;
            try
            {
                y = Int32.Parse(t.Substring(0, 4), CultureInfo.InvariantCulture);
                m = Int32.Parse(t.Substring(5, 2), CultureInfo.InvariantCulture);
                d = Int32.Parse(t.Substring(8, 2), CultureInfo.InvariantCulture);
            }
            catch (FormatException) { return false; }
            if (y < 1 || y > 9999 || m < 1 || m > 12 || d < 1 || d > DateTime.DaysInMonth(y, m)) { return false; }
            date = new DateTime(y, m, d);
            return true;
        }

        public static string Format(DateTime d) { return d.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture); }

        public static string Today() { return Format(DateTime.Now); }
    }

    public static class Validators
    {
        public static string RequireText(string v, string label, int maxLength)
        {
            if (v == null || v.Trim().Length == 0) { throw new RuleException(label + " is required"); }
            string t = v.Trim();
            if (t.Length > maxLength) { throw new RuleException(label + " is longer than " + maxLength + " characters"); }
            return t;
        }

        public static string OptionalText(string v, string label, int maxLength)
        {
            if (v == null || v.Trim().Length == 0) { return null; }
            return RequireText(v, label, maxLength);
        }

        public static DateTime PastOrToday(string text, string label)
        {
            DateTime d;
            if (!Dates.TryParse(text, out d)) { throw new RuleException(label + " must be a date in yyyy-MM-dd form"); }
            if (d.Date > DateTime.Now.Date) { throw new RuleException(label + " cannot be in the future"); }
            return d;
        }

        public static DateTime AnyDate(string text, string label)
        {
            DateTime d;
            if (!Dates.TryParse(text, out d)) { throw new RuleException(label + " must be a date in yyyy-MM-dd form"); }
            return d;
        }

        public static int YearBuilt(string text)
        {
            int y;
            if (text == null || !Int32.TryParse(text.Trim(), NumberStyles.None, CultureInfo.InvariantCulture, out y)) { throw new RuleException("Year built must be a number"); }
            if (y < 1700 || y > DateTime.Now.Year) { throw new RuleException("Year built must be between 1700 and the current year"); }
            return y;
        }

        public static string Construction(string v)
        {
            if (v == null) { throw new RuleException("Construction is required"); }
            string t = v.Trim().ToUpper(CultureInfo.InvariantCulture);
            if (t != "WOOD" && t != "BRICK" && t != "CONCRETE" && t != "STEEL") { throw new RuleException("Unknown construction type: " + v); }
            return t;
        }
    }

    public sealed class RatingEstimate
    {
        public long Premium;
        public bool Referral;
        public string Reason;
    }

    /// <summary>Display-only premium estimate. Constants must equal backend/pins/rules.py (checked by tools/qa/contract-check.py).</summary>
    public static class Rating
    {
        public const int BaseRateBp = 35;
        public const int Wood = 130;
        public const int Brick = 100;
        public const int Concrete = 90;
        public const int Steel = 85;
        public const long DefaultReferralThreshold = 50000000;

        public static int ConstructionFactor(string construction)
        {
            switch (Validators.Construction(construction))
            {
                case "WOOD": return Wood;
                case "BRICK": return Brick;
                case "CONCRETE": return Concrete;
                default: return Steel;
            }
        }

        public static int AgeFactor(int yearBuilt, int currentYear)
        {
            int age = currentYear - yearBuilt;
            if (age < 0) { throw new RuleException("Year built is in the future"); }
            if (age <= 10) { return 90; }
            if (age <= 40) { return 100; }
            if (age <= 70) { return 115; }
            return 135;
        }

        public static int DeductibleCredit(long deductible, long sumInsured)
        {
            if (deductible < 0 || deductible >= sumInsured) { throw new RuleException("Deductible must be between 0 and the sum insured"); }
            long pct = deductible * 100 / sumInsured;
            if (pct >= 2) { return 90; }
            if (pct >= 1) { return 95; }
            return 100;
        }

        public static RatingEstimate Estimate(long sumInsured, long deductible, string construction, int yearBuilt, int currentYear, bool floodZone, long referralThreshold)
        {
            if (sumInsured <= 0) { throw new RuleException("Sum insured must be greater than zero"); }
            long premium = sumInsured * BaseRateBp / 10000;
            premium = premium * ConstructionFactor(construction) / 100;
            premium = premium * AgeFactor(yearBuilt, currentYear) / 100;
            premium = premium * DeductibleCredit(deductible, sumInsured) / 100;
            if (floodZone) { premium = premium * 125 / 100; }
            RatingEstimate r = new RatingEstimate();
            r.Premium = premium;
            if (sumInsured >= referralThreshold) { r.Referral = true; r.Reason = "Sum insured at or above referral threshold"; }
            else if (floodZone && AgeFactor(yearBuilt, currentYear) >= 135) { r.Referral = true; r.Reason = "Old building in flood zone"; }
            return r;
        }

        public static void CheckSumInsured(long sumInsured, long replacementValue)
        {
            if (sumInsured > replacementValue * 120 / 100) { throw new RuleException("Sum insured exceeds 120% of replacement value"); }
        }
    }

    public static class ClaimRules
    {
        public static bool IsWorkable(string status) { return status == "OPEN" || status == "INVESTIGATE"; }

        public static bool IsPayable(string status) { return status == "OPEN" || status == "INVESTIGATE" || status == "SETTLED"; }

        public static bool CanMove(string from, string to)
        {
            switch (from)
            {
                case "OPEN": return to == "INVESTIGATE" || to == "SETTLED" || to == "DENIED";
                case "INVESTIGATE": return to == "SETTLED" || to == "DENIED";
                case "SETTLED": return to == "CLOSED";
                case "DENIED": return to == "CLOSED";
                default: return false;
            }
        }

        public static string CheckFnol(string lossDate, string description)
        {
            Validators.PastOrToday(lossDate, "Loss date");
            return Validators.RequireText(description, "Description", 400);
        }
    }

    public static class PolicyRules
    {
        public static bool CanBind(string status) { return status == "QUOTE"; }

        public static bool CanActivate(string status) { return status == "BOUND"; }

        public static bool CanClaim(string status) { return status == "ACTIVE"; }
    }
}
