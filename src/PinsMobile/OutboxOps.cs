// PINS Mobile (Windows Mobile 6.5 edition) - building outbox payloads and the offline-aware operations.
// Payload keys are fixed by docs/CLIENT_SPEC.md section 6. C# 2.0 syntax only.
using System;
using System.Collections;

namespace Pins.Mobile
{
    public static class OpTypes
    {
        public const string CustomerCreate = "CUSTOMER_CREATE";
        public const string CustomerUpdate = "CUSTOMER_UPDATE";
        public const string PropertyAdd = "PROPERTY_ADD";
        public const string ClaimFnol = "CLAIM_FNOL";
        public const string ClaimReserve = "CLAIM_RESERVE";
        public const string ClaimFraud = "CLAIM_FRAUD";
    }

    /// <summary>
    /// Offline-first operations used by the screens. Reads try the server and fall back to the cache; queueable writes
    /// are sent when online, queued when the server cannot be reached, and never queued when the server says no.
    /// </summary>
    public sealed class Workbench
    {
        private readonly IStore store;
        private readonly ApiClient api;
        private bool online;

        public Workbench(IStore store, ApiClient api)
        {
            this.store = store;
            this.api = api;
            online = false;
        }

        public IStore Store { get { return store; } }

        public ApiClient Api { get { return api; } }

        public bool Online { get { return online; } set { online = value; } }

        public int Pending { get { return store.CountOutbox(OutboxItem.Pending); } }

        // ---------------------------------------------------------------- reads
        public Customer[] SearchCustomers(string text, out bool fromCache)
        {
            fromCache = false;
            if (online)
            {
                try
                {
                    Customer[] rows = api.SearchCustomers(text);
                    for (int i = 0; i < rows.Length; i++) { store.SaveCustomer(rows[i]); }
                    return WithLocal(rows, text);
                }
                catch (ApiException ex) { if (!ex.Network) { throw; } online = false; }
            }
            fromCache = true;
            return store.FindCustomers(text);
        }

        /// <summary>Customers created on the device and not yet synced are not in the server answer; keep them visible.</summary>
        private Customer[] WithLocal(Customer[] server, string text)
        {
            ArrayList all = new ArrayList(server);
            Customer[] cached = store.FindCustomers(text);
            for (int i = 0; i < cached.Length; i++) { if (cached[i].Local) { all.Add(cached[i]); } }
            return (Customer[])all.ToArray(typeof(Customer));
        }

        public Customer OpenCustomer(long customerId, out bool fromCache)
        {
            fromCache = false;
            if (online && customerId > 0)
            {
                try
                {
                    Customer c = api.GetCustomer(customerId);
                    store.SaveCustomer(c);
                    for (int i = 0; i < c.Properties.Count; i++) { store.SaveProperty((Property)c.Properties[i]); }
                    for (int i = 0; i < c.Policies.Count; i++) { store.SavePolicy((Policy)c.Policies[i]); }
                    return c;
                }
                catch (ApiException ex) { if (!ex.Network) { throw; } online = false; }
            }
            fromCache = true;
            return store.LoadCustomer(customerId);
        }

        public Policy[] SearchPolicies(string status, string text, out bool fromCache)
        {
            fromCache = false;
            if (online)
            {
                try
                {
                    Policy[] rows = api.SearchPolicies(status, text);
                    for (int i = 0; i < rows.Length; i++) { store.SavePolicy(rows[i]); }
                    return rows;
                }
                catch (ApiException ex) { if (!ex.Network) { throw; } online = false; }
            }
            fromCache = true;
            return store.FindPolicies(status, text);
        }

        public Policy OpenPolicy(long policyId, out bool fromCache)
        {
            fromCache = false;
            if (online)
            {
                try
                {
                    Policy p = api.GetPolicy(policyId);
                    Policy cached = store.LoadPolicy(policyId);
                    if (cached != null) { p.Customer = cached.Customer; }
                    store.SavePolicy(p);
                    return p;
                }
                catch (ApiException ex) { if (!ex.Network) { throw; } online = false; }
            }
            fromCache = true;
            return store.LoadPolicy(policyId);
        }

        public Claim[] SearchClaims(string status, bool fraudOnly, out bool fromCache)
        {
            fromCache = false;
            if (online)
            {
                try
                {
                    Claim[] rows = api.SearchClaims(status, fraudOnly);
                    for (int i = 0; i < rows.Length; i++) { store.SaveClaim(rows[i]); }
                    return rows;
                }
                catch (ApiException ex) { if (!ex.Network) { throw; } online = false; }
            }
            fromCache = true;
            return store.FindClaims(status, fraudOnly);
        }

        public Claim OpenClaim(long claimId, out bool fromCache)
        {
            fromCache = false;
            if (online)
            {
                try
                {
                    Claim c = api.GetClaim(claimId);
                    store.SaveClaim(c);
                    return c;
                }
                catch (ApiException ex) { if (!ex.Network) { throw; } online = false; }
            }
            fromCache = true;
            return store.LoadClaim(claimId);
        }

        // ---------------------------------------------------------------- queueable writes
        /// <summary>Returns true when the change reached the server, false when it was queued. Validation happens first.</summary>
        public bool CreateCustomer(string name, string email, string phone, string dob)
        {
            string n = Validators.RequireText(name, "Name", 80);
            string em = Validators.OptionalText(email, "Email", 80);
            string ph = Validators.OptionalText(phone, "Phone", 20);
            string d = Dates.Format(Validators.PastOrToday(dob, "Date of birth"));
            if (online)
            {
                try
                {
                    long id = api.CreateCustomer(n, em, ph, d);
                    Customer c = new Customer();
                    c.CustomerId = id; c.FullName = n; c.Email = em; c.Phone = ph; c.Dob = d;
                    store.SaveCustomer(c);
                    return true;
                }
                catch (ApiException ex) { if (!ex.Network) { throw; } online = false; }
            }
            long localId = store.NextLocalId();
            Customer local = new Customer();
            local.CustomerId = localId; local.FullName = n; local.Email = em; local.Phone = ph; local.Dob = d; local.Local = true;
            store.SaveCustomer(local);
            store.Enqueue(OpTypes.CustomerCreate, JsonWriter.Object("name", n, "email", em, "phone", ph, "dob", d, "local_id", localId));
            return false;
        }

        public bool UpdateCustomer(Customer existing, string email, string phone)
        {
            string em = Validators.OptionalText(email, "Email", 80);
            string ph = Validators.OptionalText(phone, "Phone", 20);
            string baseEmail = existing.Email;
            string basePhone = existing.Phone;
            if (online && existing.CustomerId > 0)
            {
                try
                {
                    api.UpdateCustomer(existing.CustomerId, em, ph);
                    existing.Email = em; existing.Phone = ph;
                    store.SaveCustomer(existing);
                    return true;
                }
                catch (ApiException ex) { if (!ex.Network) { throw; } online = false; }
            }
            if (existing.CustomerId < 0)
            {
                // Not on the server yet: fold the edit into the pending create instead of queueing a second operation.
                existing.Email = em; existing.Phone = ph;
                store.SaveCustomer(existing);
                FoldIntoPendingCreate(existing);
                return false;
            }
            existing.Email = em; existing.Phone = ph;
            store.SaveCustomer(existing);
            store.Enqueue(OpTypes.CustomerUpdate, JsonWriter.Object("customer_id", existing.CustomerId, "email", em, "phone", ph, "base_email", baseEmail, "base_phone", basePhone));
            return false;
        }

        private void FoldIntoPendingCreate(Customer c)
        {
            OutboxItem[] items = store.ListOutbox(OutboxItem.Pending);
            for (int i = 0; i < items.Length; i++)
            {
                if (items[i].OpType != OpTypes.CustomerCreate) { continue; }
                JsonNode p = JsonNode.Parse(items[i].Payload);
                if (p.Long("local_id") != c.CustomerId) { continue; }
                store.SetOutboxPayload(items[i].OutboxId, JsonWriter.Object("name", c.FullName, "email", c.Email, "phone", c.Phone, "dob", c.Dob, "local_id", c.CustomerId));
                return;
            }
        }

        public bool AddProperty(long customerId, string address, string city, string region, string yearBuilt, string construction, string replacementValue, bool floodZone)
        {
            string a = Validators.RequireText(address, "Address", 120);
            string ci = Validators.RequireText(city, "City", 60);
            string rg = Validators.RequireText(region, "Region", 4);
            int yb = Validators.YearBuilt(yearBuilt);
            string cons = Validators.Construction(construction);
            long rv = Money.ParsePositive(replacementValue, "Replacement value");
            string rvText = Money.ToDecimalString(rv);
            if (online && customerId > 0)
            {
                try
                {
                    long id = api.AddProperty(customerId, a, ci, rg, yb, cons, rvText, floodZone);
                    store.SaveProperty(MakeProperty(id, customerId, a, ci, rg, yb, cons, rv, floodZone));
                    return true;
                }
                catch (ApiException ex) { if (!ex.Network) { throw; } online = false; }
            }
            long localId = store.NextLocalId();
            store.SaveProperty(MakeProperty(localId, customerId, a, ci, rg, yb, cons, rv, floodZone));
            store.Enqueue(OpTypes.PropertyAdd, JsonWriter.Object("customer_id", customerId, "address", a, "city", ci, "region", rg, "year_built", yb,
                "construction", cons, "replacement_value", rvText, "flood_zone", floodZone, "local_id", localId));
            return false;
        }

        private static Property MakeProperty(long id, long customerId, string a, string ci, string rg, int yb, string cons, long rv, bool flood)
        {
            Property p = new Property();
            p.PropertyId = id; p.CustomerId = customerId; p.AddressLine = a; p.City = ci; p.RegionCode = rg;
            p.YearBuilt = yb; p.Construction = cons; p.ReplacementValue = rv; p.FloodZone = flood;
            return p;
        }

        public bool Fnol(Policy policy, string lossDate, string description)
        {
            if (!PolicyRules.CanClaim(policy.Status)) { throw new RuleException("Claims can only be lodged against ACTIVE policies"); }
            string desc = ClaimRules.CheckFnol(lossDate, description);
            string d = Dates.Format(Validators.PastOrToday(lossDate, "Loss date"));
            if (online)
            {
                try { api.Fnol(policy.PolicyId, d, desc); return true; }
                catch (ApiException ex) { if (!ex.Network) { throw; } online = false; }
            }
            store.Enqueue(OpTypes.ClaimFnol, JsonWriter.Object("policy_id", policy.PolicyId, "loss_date", d, "description", desc));
            return false;
        }

        public bool SetReserve(Claim claim, string reserve)
        {
            if (!ClaimRules.IsWorkable(claim.Status)) { throw new RuleException("Claim is already finalised"); }
            long cents = Money.Parse(reserve, "Reserve");
            if (cents < 0) { throw new RuleException("Reserve cannot be negative"); }
            string text = Money.ToDecimalString(cents);
            if (online)
            {
                try
                {
                    api.SetReserve(claim.ClaimId, text);
                    claim.ReserveAmt = cents;
                    if (claim.Status == "OPEN") { claim.Status = "INVESTIGATE"; }
                    store.SaveClaim(claim);
                    return true;
                }
                catch (ApiException ex) { if (!ex.Network) { throw; } online = false; }
            }
            store.Enqueue(OpTypes.ClaimReserve, JsonWriter.Object("claim_id", claim.ClaimId, "reserve", text));
            return false;
        }

        public bool FlagFraud(Claim claim, bool flag)
        {
            if (!ClaimRules.IsWorkable(claim.Status)) { throw new RuleException("Claim is already finalised"); }
            if (online)
            {
                try
                {
                    api.FlagFraud(claim.ClaimId, flag);
                    claim.FraudFlag = flag;
                    store.SaveClaim(claim);
                    return true;
                }
                catch (ApiException ex) { if (!ex.Network) { throw; } online = false; }
            }
            store.Enqueue(OpTypes.ClaimFraud, JsonWriter.Object("claim_id", claim.ClaimId, "flag", flag));
            return false;
        }

        // ---------------------------------------------------------------- online-only operations
        public void RequireOnline()
        {
            if (!online) { throw new RuleException("This action needs a server connection. Money movements and policy changes are never queued."); }
        }

        public long Quote(Property property, string sumInsured, string deductible, string effective)
        {
            RequireOnline();
            if (property.PropertyId < 0) { throw new RuleException("Sync first: this property exists only on the device"); }
            long si = Money.ParsePositive(sumInsured, "Sum insured");
            long ded = Money.Parse(deductible, "Deductible");
            Validators.AnyDate(effective, "Effective date");
            Rating.CheckSumInsured(si, property.ReplacementValue);
            Rating.DeductibleCredit(ded, si);
            return RunOnline(delegate() { return api.Quote(property.PropertyId, Money.ToDecimalString(si), Money.ToDecimalString(ded), effective.Trim()); });
        }

        public void Bind(Policy policy)
        {
            RequireOnline();
            if (!PolicyRules.CanBind(policy.Status)) { throw new RuleException("Only a QUOTE can be bound (status is " + policy.Status + ")"); }
            RunOnline(delegate() { api.Bind(policy.PolicyId); return 0; });
        }

        public void Activate(Policy policy)
        {
            RequireOnline();
            if (!PolicyRules.CanActivate(policy.Status)) { throw new RuleException("Only a BOUND policy can be activated (status is " + policy.Status + ")"); }
            RunOnline(delegate() { api.Activate(policy.PolicyId); return 0; });
        }

        public void Pay(Claim claim, string amount)
        {
            RequireOnline();
            if (!ClaimRules.IsPayable(claim.Status)) { throw new RuleException("Claim is not payable in status " + claim.Status); }
            long cents = Money.ParsePositive(amount, "Payment amount");
            if (cents > claim.ReserveAmt) { throw new RuleException("Payment exceeds outstanding reserve"); }
            RunOnline(delegate() { return api.Pay(claim.ClaimId, Money.ToDecimalString(cents)); });
        }

        public void MoveClaim(Claim claim, string to)
        {
            RequireOnline();
            if (!ClaimRules.CanMove(claim.Status, to)) { throw new RuleException("Illegal claim status change " + claim.Status + " -> " + to); }
            RunOnline(delegate()
            {
                if (to == "SETTLED") { api.Settle(claim.ClaimId); }
                else if (to == "DENIED") { api.Deny(claim.ClaimId); }
                else { api.Close(claim.ClaimId); }
                return 0;
            });
        }

        private delegate long OnlineCall();

        /// <summary>Runs a call that must not be queued. A network failure flips the app offline and tells the user.</summary>
        private long RunOnline(OnlineCall call)
        {
            try { return call(); }
            catch (ApiException ex)
            {
                if (ex.Network) { online = false; throw new RuleException("The server could not be reached. Nothing was changed."); }
                throw;
            }
        }
    }
}
