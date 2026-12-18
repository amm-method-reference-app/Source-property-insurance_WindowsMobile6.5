// PINS Mobile (Windows Mobile 6.5 edition) - what the application needs from local storage.
// The only implementation shipped is SqlCeStore (SQL Server Compact 3.5). Keeping the SQL in one class
// means everything else compiles without the SQL CE assembly. C# 2.0 syntax only.
using System;
using System.Collections;

namespace Pins.Mobile
{
    public interface IStore
    {
        // settings
        string GetSetting(string key, string defaultValue);
        void SetSetting(string key, string value);

        // customer cache (negative ids = created on the device)
        void SaveCustomer(Customer c);
        Customer[] FindCustomers(string text);
        Customer LoadCustomer(long customerId);       // with Properties and Policies filled in; null if unknown
        void ReplaceCustomerId(long localId, long serverId);
        void DeleteCustomer(long customerId);
        void SaveProperty(Property p);
        void DeleteProperty(long propertyId);
        long NextLocalId();                           // returns -1, -2, ... never reused

        // policy and claim cache
        void SavePolicy(Policy p);
        Policy[] FindPolicies(string status, string text);
        Policy LoadPolicy(long policyId);
        void SaveClaim(Claim c);
        Claim[] FindClaims(string status, bool fraudOnly);
        Claim LoadClaim(long claimId);

        // outbox
        long Enqueue(string opType, string payload);
        OutboxItem[] ListOutbox(string status);       // null = every status
        OutboxItem LoadOutbox(long outboxId);
        void UpdateOutbox(long outboxId, string status, int attempts, string message);
        void SetOutboxPayload(long outboxId, string payload);
        void DeleteOutbox(long outboxId);
        int CountOutbox(string status);

        // sync log (keeps the newest 100 lines)
        void Log(string line);
        string[] ReadLog();

        void ClearCache();                            // customers, properties, policies, claims, log; outbox is kept
    }
}
