// PINS Mobile (Windows Mobile 6.5 edition) - plain data holders. Public fields, no framework, C# 2.0.
using System;
using System.Collections;

namespace Pins.Mobile
{
    public sealed class UserInfo
    {
        public long UserId;
        public string UserName;
        public string Role;
        public string[] Permissions = new string[0];

        public bool Can(string permission)
        {
            for (int i = 0; i < Permissions.Length; i++) { if (Permissions[i] == permission) { return true; } }
            return false;
        }
    }

    public sealed class Customer
    {
        public long CustomerId;          // negative = created on this device, not yet on the server
        public string CustomerRef;
        public string FullName;
        public string Email;
        public string Phone;
        public string Dob;
        public bool Local;
        public ArrayList Properties = new ArrayList();   // of Property
        public ArrayList Policies = new ArrayList();     // of Policy

        public override string ToString() { return (Local ? "* " : "") + FullName + (CustomerRef == null ? "" : "  " + CustomerRef); }
    }

    public sealed class Property
    {
        public long PropertyId;          // negative = local
        public long CustomerId;
        public string AddressLine;
        public string City;
        public string RegionCode;
        public int YearBuilt;
        public string Construction;
        public long ReplacementValue;    // cents
        public bool FloodZone;

        public override string ToString() { return AddressLine + ", " + City + " (" + Construction + ", " + YearBuilt + ")"; }
    }

    public sealed class Policy
    {
        public long PolicyId;
        public string PolicyNo;
        public long CustomerId;
        public string Customer;
        public string Status;
        public long SumInsured;          // cents
        public long Deductible;          // cents
        public long Premium;             // cents
        public string EffectiveDate;
        public string ExpiryDate;
        public ArrayList Events = new ArrayList();       // of string "TYPE  detail  time"

        public override string ToString() { return PolicyNo + "  " + Status + "  " + Money.Display(Premium); }
    }

    public sealed class Claim
    {
        public long ClaimId;
        public string ClaimNo;
        public long PolicyId;
        public string LossDate;
        public string Description;
        public string Status;
        public long ReserveAmt;          // cents
        public long PaidAmt;             // cents
        public bool FraudFlag;
        public long AdjusterId;

        public override string ToString() { return ClaimNo + "  " + Status + (FraudFlag ? "  FRAUD?" : "") + "  res " + Money.Display(ReserveAmt); }
    }

    public sealed class OutboxItem
    {
        public const string Pending = "PENDING";
        public const string Done = "DONE";
        public const string Failed = "FAILED";
        public const string Conflict = "CONFLICT";

        public long OutboxId;
        public string OpType;
        public string Payload;           // JSON object text, built with JsonWriter
        public string CreatedAt;
        public string Status;
        public int Attempts;
        public string LastMessage;

        public override string ToString() { return Status + "  " + OpType + "  " + CreatedAt + (LastMessage == null ? "" : "  " + LastMessage); }
    }

    public sealed class SyncReport
    {
        public int Done;
        public int Failed;
        public int Conflict;
        public int StillPending;
        public bool StoppedOffline;
        public bool NeedsSignIn;

        public override string ToString()
        {
            return "Done " + Done + ", failed " + Failed + ", conflicts " + Conflict + ", pending " + StillPending
                + (StoppedOffline ? " (stopped: server unreachable)" : "") + (NeedsSignIn ? " (sign in again)" : "");
        }
    }
}
