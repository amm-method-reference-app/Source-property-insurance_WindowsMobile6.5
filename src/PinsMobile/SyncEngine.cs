// PINS Mobile (Windows Mobile 6.5 edition) - replays the outbox against the server.
// Algorithm: docs/CLIENT_SPEC.md section 6. C# 2.0 syntax only.
using System;
using System.Collections;

namespace Pins.Mobile
{
    public sealed class SyncEngine
    {
        private readonly IStore store;
        private readonly ApiClient api;

        public SyncEngine(IStore store, ApiClient api)
        {
            this.store = store;
            this.api = api;
        }

        /// <summary>Processes PENDING items oldest first. Stops on a network or sign-in failure; carries on after a business failure.</summary>
        public SyncReport Run()
        {
            SyncReport report = new SyncReport();
            Hashtable idMap = new Hashtable();                    // local negative id (long) -> server id (long)
            OutboxItem[] items = store.ListOutbox(OutboxItem.Pending);
            store.Log("sync start, " + items.Length + " pending");
            for (int i = 0; i < items.Length; i++)
            {
                OutboxItem item = items[i];
                try
                {
                    if (!Apply(item, idMap)) { report.StillPending++; continue; }
                    store.UpdateOutbox(item.OutboxId, OutboxItem.Done, item.Attempts + 1, null);
                    report.Done++;
                    store.Log("done " + item.OpType + " #" + item.OutboxId);
                }
                catch (ConflictException ex)
                {
                    store.UpdateOutbox(item.OutboxId, OutboxItem.Conflict, item.Attempts + 1, ex.Message);
                    report.Conflict++;
                    store.Log("conflict " + item.OpType + " #" + item.OutboxId);
                }
                catch (ApiException ex)
                {
                    if (ex.Network)
                    {
                        store.UpdateOutbox(item.OutboxId, OutboxItem.Pending, item.Attempts + 1, ex.Message);
                        report.StoppedOffline = true;
                        report.StillPending += items.Length - i;
                        store.Log("stopped: " + ex.Message);
                        break;
                    }
                    if (ex.IsAuth)
                    {
                        report.NeedsSignIn = true;
                        report.StillPending += items.Length - i;
                        store.Log("stopped: sign in again");
                        break;
                    }
                    store.UpdateOutbox(item.OutboxId, OutboxItem.Failed, item.Attempts + 1, ex.Message);
                    report.Failed++;
                    store.Log("failed " + item.OpType + " #" + item.OutboxId + ": " + ex.Message);
                }
            }
            store.Log("sync end: " + report);
            return report;
        }

        private sealed class ConflictException : Exception
        {
            public ConflictException(string message) : base(message) { }
        }

        /// <summary>Returns false when the item must wait (its customer has not been created yet).</summary>
        private bool Apply(OutboxItem item, Hashtable idMap)
        {
            JsonNode p = JsonNode.Parse(item.Payload);
            switch (item.OpType)
            {
                case OpTypes.CustomerCreate:
                    {
                        long localId = p.Long("local_id");
                        long serverId = api.CreateCustomer(p.Str("name"), p.Str("email"), p.Str("phone"), p.Str("dob"));
                        idMap[localId] = serverId;
                        store.ReplaceCustomerId(localId, serverId);
                        return true;
                    }
                case OpTypes.PropertyAdd:
                    {
                        long customerId;
                        if (!Resolve(p.Long("customer_id"), idMap, out customerId)) { return Wait(p.Long("customer_id")); }
                        api.AddProperty(customerId, p.Str("address"), p.Str("city"), p.Str("region"), (int)p.Long("year_built"),
                            p.Str("construction"), p.Str("replacement_value"), p.Bool("flood_zone"));
                        store.DeleteProperty(p.Long("local_id"));            // the device copy is replaced by the server copy on the next refresh
                        return true;
                    }
                case OpTypes.CustomerUpdate:
                    {
                        long customerId;
                        if (!Resolve(p.Long("customer_id"), idMap, out customerId)) { return Wait(p.Long("customer_id")); }
                        Customer server = api.GetCustomer(customerId);
                        if (!SameText(server.Email, p.Str("base_email")) || !SameText(server.Phone, p.Str("base_phone")))
                        {
                            throw new ConflictException("Changed on the server since this edit was made: " + server.Email + " / " + server.Phone);
                        }
                        api.UpdateCustomer(customerId, p.Str("email"), p.Str("phone"));
                        return true;
                    }
                case OpTypes.ClaimFnol:
                    api.Fnol(p.Long("policy_id"), p.Str("loss_date"), p.Str("description"));
                    return true;
                case OpTypes.ClaimReserve:
                    api.SetReserve(p.Long("claim_id"), p.Str("reserve"));
                    return true;
                case OpTypes.ClaimFraud:
                    api.FlagFraud(p.Long("claim_id"), p.Bool("flag"));
                    return true;
                default:
                    throw new ApiException("Unknown outbox operation " + item.OpType, false, 400, "validation");
            }
        }

        /// <summary>The customer is not on the server yet. Wait for its create, unless that create has already failed: then this item can never succeed.</summary>
        private bool Wait(long localCustomerId)
        {
            OutboxItem[] failed = store.ListOutbox(OutboxItem.Failed);
            for (int i = 0; i < failed.Length; i++)
            {
                if (failed[i].OpType == OpTypes.CustomerCreate && JsonNode.Parse(failed[i].Payload).Long("local_id") == localCustomerId)
                {
                    throw new ApiException("The customer this belongs to could not be created (see the failed item above it)", false, 400, "validation");
                }
            }
            return false;
        }

        private static bool Resolve(long id, Hashtable idMap, out long resolved)
        {
            resolved = id;
            if (id > 0) { return true; }
            if (!idMap.ContainsKey(id)) { return false; }
            resolved = (long)idMap[id];
            return true;
        }

        private static bool SameText(string a, string b)
        {
            return (a == null ? "" : a) == (b == null ? "" : b);
        }

        // ---------------------------------------------------------------- user decisions on problem items
        public void Retry(long outboxId)
        {
            OutboxItem it = store.LoadOutbox(outboxId);
            if (it == null || it.Status != OutboxItem.Failed) { throw new RuleException("Only a FAILED item can be retried"); }
            store.UpdateOutbox(outboxId, OutboxItem.Pending, it.Attempts, null);
        }

        public void Discard(long outboxId)
        {
            OutboxItem it = store.LoadOutbox(outboxId);
            if (it == null) { return; }
            if (it.Status == OutboxItem.Pending && it.OpType == OpTypes.CustomerCreate) { throw new RuleException("Discarding a pending new customer would orphan its other queued items"); }
            store.DeleteOutbox(outboxId);
        }

        /// <summary>Conflict resolution: keep the server's values (drop our edit) or overwrite them with ours.</summary>
        public void ResolveConflict(long outboxId, bool overwrite)
        {
            OutboxItem it = store.LoadOutbox(outboxId);
            if (it == null || it.Status != OutboxItem.Conflict) { throw new RuleException("This item has no conflict to resolve"); }
            JsonNode p = JsonNode.Parse(it.Payload);
            long customerId = p.Long("customer_id");
            Customer server = api.GetCustomer(customerId);
            store.SaveCustomer(server);
            if (!overwrite)
            {
                store.UpdateOutbox(outboxId, OutboxItem.Done, it.Attempts, "kept the server values");
                return;
            }
            store.SetOutboxPayload(outboxId, JsonWriter.Object("customer_id", customerId, "email", p.Str("email"), "phone", p.Str("phone"),
                "base_email", server.Email, "base_phone", server.Phone));
            store.UpdateOutbox(outboxId, OutboxItem.Pending, it.Attempts, null);
        }
    }
}
