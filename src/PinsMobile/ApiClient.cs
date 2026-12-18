// PINS Mobile (Windows Mobile 6.5 edition) - the only class that talks to the PINS backend.
// Plain HttpWebRequest (present in .NET Compact Framework 2.0/3.5). Every backend operation goes through Invoke().
// Wire protocol: docs/CLIENT_SPEC.md section 2. C# 2.0 syntax only.
using System;
using System.IO;
using System.Net;
using System.Text;

namespace Pins.Mobile
{
    /// <summary>A failure talking to the server. Network = true means "could not reach it" (safe to queue and retry).</summary>
    public class ApiException : Exception
    {
        public readonly bool Network;
        public readonly int HttpStatus;
        public readonly string Code;

        public ApiException(string message, bool network, int httpStatus, string code) : base(message)
        {
            Network = network;
            HttpStatus = httpStatus;
            Code = code;
        }

        public bool IsAuth { get { return HttpStatus == 401 || Code == "auth_required"; } }
    }

    public sealed class ApiClient
    {
        private string baseUrl;
        private int timeoutMs;
        private string token;

        public ApiClient(string serverUrl, int timeoutSeconds)
        {
            Configure(serverUrl, timeoutSeconds);
        }

        public void Configure(string serverUrl, int timeoutSeconds)
        {
            if (serverUrl == null || serverUrl.Trim().Length == 0) { throw new RuleException("Server URL is required"); }
            baseUrl = serverUrl.Trim().TrimEnd('/');
            timeoutMs = (timeoutSeconds < 5 ? 5 : timeoutSeconds) * 1000;
        }

        public bool SignedIn { get { return token != null; } }

        public string BaseUrl { get { return baseUrl; } }

        // ---------------------------------------------------------------- session
        public UserInfo Login(string userName, string password)
        {
            string body = JsonWriter.Object("username", userName, "password", password);
            JsonNode data = Post("/api/login", body, null);
            token = data.Str("token");
            if (token == null) { throw new ApiException("The server did not return a session", false, 200, "protocol"); }
            return WhoAmI();
        }

        public void Logout()
        {
            if (token == null) { return; }
            try { Post("/api/logout", "{}", token); }
            catch (ApiException) { /* signing out must always succeed on the handheld */ }
            token = null;
        }

        public void ForgetSession() { token = null; }

        public UserInfo WhoAmI()
        {
            JsonNode d = Invoke("auth/whoami");
            UserInfo u = new UserInfo();
            u.UserId = d.Long("userId");
            u.UserName = d.Str("username");
            u.Role = d.Str("role");
            JsonNode perms = d.Arr("permissions");
            u.Permissions = new string[perms.Count];
            for (int i = 0; i < perms.Count; i++) { u.Permissions[i] = perms.At(i).AsString(); }
            return u;
        }

        // ---------------------------------------------------------------- customers
        public Customer[] SearchCustomers(string text)
        {
            JsonNode rows = Invoke("customers/search", "text", text);
            Customer[] list = new Customer[rows.Count];
            for (int i = 0; i < rows.Count; i++) { list[i] = ReadCustomer(rows.At(i)); }
            return list;
        }

        public Customer GetCustomer(long customerId)
        {
            JsonNode d = Invoke("customers/get", "customer_id", customerId);
            Customer c = ReadCustomer(d);
            JsonNode props = d.Arr("properties");
            for (int i = 0; i < props.Count; i++)
            {
                JsonNode p = props.At(i);
                Property pr = new Property();
                pr.PropertyId = p.Long("property_id");
                pr.CustomerId = c.CustomerId;
                pr.AddressLine = p.Str("address_line");
                pr.City = p.Str("city");
                pr.RegionCode = p.Str("region_code");
                pr.YearBuilt = (int)p.Long("year_built");
                pr.Construction = p.Str("construction");
                pr.ReplacementValue = p.Long("replacement_value");
                pr.FloodZone = p.Str("flood_zone") == "Y";
                c.Properties.Add(pr);
            }
            JsonNode pols = d.Arr("policies");
            for (int i = 0; i < pols.Count; i++)
            {
                JsonNode p = pols.At(i);
                Policy po = new Policy();
                po.PolicyId = p.Long("policy_id");
                po.PolicyNo = p.Str("policy_no");
                po.CustomerId = c.CustomerId;
                po.Customer = c.FullName;
                po.Status = p.Str("status");
                po.SumInsured = p.Long("sum_insured");
                po.Premium = p.Long("premium");
                po.ExpiryDate = p.Str("expiry_date");
                c.Policies.Add(po);
            }
            return c;
        }

        private static Customer ReadCustomer(JsonNode n)
        {
            Customer c = new Customer();
            c.CustomerId = n.Long("customer_id");
            c.CustomerRef = n.Str("customer_ref");
            c.FullName = n.Str("full_name");
            c.Email = n.Str("email");
            c.Phone = n.Str("phone");
            c.Dob = n.Str("dob");
            return c;
        }

        public long CreateCustomer(string name, string email, string phone, string dob)
        {
            return Invoke("customers/create", "name", name, "email", email, "phone", phone, "dob", dob).AsLong();
        }

        public void UpdateCustomer(long customerId, string email, string phone)
        {
            Invoke("customers/update", "customer_id", customerId, "email", email, "phone", phone);
        }

        public long AddProperty(long customerId, string address, string city, string region, int yearBuilt, string construction, string replacementValue, bool floodZone)
        {
            return Invoke("customers/add_property", "customer_id", customerId, "address", address, "city", city, "region", region,
                "year_built", yearBuilt, "construction", construction, "replacement_value", replacementValue, "flood_zone", floodZone).AsLong();
        }

        // ---------------------------------------------------------------- policies
        public Policy[] SearchPolicies(string status, string text)
        {
            JsonNode rows = Invoke("policies/search", "status", status, "text", text);
            Policy[] list = new Policy[rows.Count];
            for (int i = 0; i < rows.Count; i++)
            {
                JsonNode p = rows.At(i);
                Policy po = new Policy();
                po.PolicyId = p.Long("policy_id");
                po.PolicyNo = p.Str("policy_no");
                po.Customer = p.Str("customer");
                po.Status = p.Str("status");
                po.SumInsured = p.Long("sum_insured");
                po.Premium = p.Long("premium");
                po.ExpiryDate = p.Str("expiry_date");
                list[i] = po;
            }
            return list;
        }

        public Policy GetPolicy(long policyId)
        {
            JsonNode p = Invoke("policies/get", "policy_id", policyId);
            Policy po = new Policy();
            po.PolicyId = p.Long("policy_id");
            po.PolicyNo = p.Str("policy_no");
            po.CustomerId = p.Long("customer_id");
            po.Status = p.Str("status");
            po.SumInsured = p.Long("sum_insured");
            po.Deductible = p.Long("deductible");
            po.Premium = p.Long("premium");
            po.EffectiveDate = p.Str("effective_date");
            po.ExpiryDate = p.Str("expiry_date");
            JsonNode ev = p.Arr("events");
            for (int i = 0; i < ev.Count; i++)
            {
                JsonNode e = ev.At(i);
                po.Events.Add(e.Str("event_at") + "  " + e.Str("event_type") + "  " + e.Str("detail"));
            }
            return po;
        }

        public long Quote(long propertyId, string sumInsured, string deductible, string effective)
        {
            return Invoke("policies/quote", "property_id", propertyId, "sum_insured", sumInsured, "deductible", deductible, "effective", effective).AsLong();
        }

        public void Bind(long policyId) { Invoke("policies/bind", "policy_id", policyId); }

        public void Activate(long policyId) { Invoke("policies/activate", "policy_id", policyId); }

        // ---------------------------------------------------------------- claims
        public Claim[] SearchClaims(string status, bool fraudOnly)
        {
            JsonNode rows = Invoke("claims/search", "status", status, "fraud_only", fraudOnly);
            Claim[] list = new Claim[rows.Count];
            for (int i = 0; i < rows.Count; i++) { list[i] = ReadClaim(rows.At(i)); }
            return list;
        }

        public Claim GetClaim(long claimId)
        {
            return ReadClaim(Invoke("claims/get", "claim_id", claimId));
        }

        private static Claim ReadClaim(JsonNode n)
        {
            Claim c = new Claim();
            c.ClaimId = n.Long("claim_id");
            c.ClaimNo = n.Str("claim_no");
            c.PolicyId = n.Long("policy_id");
            c.LossDate = n.Str("loss_date");
            c.Description = n.Str("description");
            c.Status = n.Str("status");
            c.ReserveAmt = n.Long("reserve_amt");
            c.PaidAmt = n.Long("paid_amt");
            c.FraudFlag = n.Str("fraud_flag") == "Y";
            c.AdjusterId = n.Long("adjuster_id");
            return c;
        }

        public long Fnol(long policyId, string lossDate, string description)
        {
            return Invoke("claims/fnol", "policy_id", policyId, "loss_date", lossDate, "description", description).AsLong();
        }

        public void SetReserve(long claimId, string reserve) { Invoke("claims/set_reserve", "claim_id", claimId, "reserve", reserve); }

        public long Pay(long claimId, string amount) { return Invoke("claims/pay", "claim_id", claimId, "amount", amount).AsLong(); }

        public void Settle(long claimId) { Invoke("claims/settle", "claim_id", claimId); }

        public void Deny(long claimId) { Invoke("claims/deny", "claim_id", claimId); }

        public void Close(long claimId) { Invoke("claims/close", "claim_id", claimId); }

        public void FlagFraud(long claimId, bool flag) { Invoke("claims/flag_fraud", "claim_id", claimId, "flag", flag); }

        // ---------------------------------------------------------------- transport
        /// <summary>Invoke("group/method", "arg", value, "arg2", value2 ...). Returns the "data" member of the reply.</summary>
        public JsonNode Invoke(string route, params object[] nameValues)
        {
            if (token == null) { throw new ApiException("Not signed in", false, 401, "auth_required"); }
            return Post("/api/" + route, JsonWriter.Object(nameValues), token);
        }

        private JsonNode Post(string path, string body, string sessionToken)
        {
            byte[] bytes = Encoding.UTF8.GetBytes(body);
            HttpWebRequest req;
            try { req = (HttpWebRequest)WebRequest.Create(baseUrl + path); }
            catch (UriFormatException) { throw new RuleException("The server URL is not valid"); }
            req.Method = "POST";
            req.ContentType = "application/json";
            req.ContentLength = bytes.Length;
            req.Timeout = timeoutMs;
            req.ReadWriteTimeout = timeoutMs;
            if (sessionToken != null) { req.Headers.Add("X-Pins-Token", sessionToken); }
            int status = 0;
            string text;
            try
            {
                Stream rs = req.GetRequestStream();
                try { rs.Write(bytes, 0, bytes.Length); }
                finally { rs.Close(); }
                HttpWebResponse resp = (HttpWebResponse)req.GetResponse();
                try { status = (int)resp.StatusCode; text = ReadAll(resp); }
                finally { resp.Close(); }
            }
            catch (WebException ex)
            {
                HttpWebResponse err = ex.Response as HttpWebResponse;
                if (err == null) { throw new ApiException("Cannot reach the server: " + ex.Message, true, 0, "network"); }
                try { status = (int)err.StatusCode; text = ReadAll(err); }
                finally { err.Close(); }
            }
            catch (IOException ex) { throw new ApiException("Connection lost: " + ex.Message, true, 0, "network"); }
            return Unwrap(status, text);
        }

        private static string ReadAll(HttpWebResponse resp)
        {
            StreamReader r = new StreamReader(resp.GetResponseStream(), Encoding.UTF8);
            try { return r.ReadToEnd(); }
            finally { r.Close(); }
        }

        /// <summary>Public so the reply handling can be exercised without a socket.</summary>
        public static JsonNode Unwrap(int status, string text)
        {
            JsonNode root;
            try { root = JsonNode.Parse(text); }
            catch (JsonException) { throw new ApiException("The server sent an unreadable reply (HTTP " + status + ")", false, status, "protocol"); }
            if (root.Bool("ok")) { return root.Child("data"); }
            string message = root.Str("message");
            throw new ApiException(message == null ? "The server refused the request (HTTP " + status + ")" : message, false, status, root.Str("code"));
        }
    }
}
