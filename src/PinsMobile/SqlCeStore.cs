// PINS Mobile (Windows Mobile 6.5 edition) - SQL Server Compact 3.5 implementation of IStore.
// References System.Data.SqlServerCe (the device assembly ships with SQL Server Compact 3.5 for devices).
// UNVERIFIED: written from memory of the SQL CE 3.5 API; not compiled against the real assembly (see docs/modernization/UNVERIFIED_APIS.md).
// SQL CE limits worth knowing: one statement per command, no LIMIT (use SELECT TOP n), no DROP IF EXISTS, ntext for long text.
using System;
using System.Collections;
using System.Data;
using System.Data.SqlServerCe;
using System.IO;

namespace Pins.Mobile
{
    public sealed class SqlCeStore : IStore, IDisposable
    {
        private readonly string path;
        private SqlCeConnection conn;

        public SqlCeStore(string databasePath)
        {
            path = databasePath;
            if (!File.Exists(path)) { CreateDatabase(); }
            conn = new SqlCeConnection("Data Source=" + path);
            conn.Open();
            EnsureSchema();
        }

        public void Dispose()
        {
            if (conn != null) { conn.Close(); conn.Dispose(); conn = null; }
        }

        private void CreateDatabase()
        {
            string dir = Path.GetDirectoryName(path);
            if (dir != null && dir.Length > 0 && !Directory.Exists(dir)) { Directory.CreateDirectory(dir); }
            SqlCeEngine engine = new SqlCeEngine("Data Source=" + path);
            try { engine.CreateDatabase(); }
            finally { engine.Dispose(); }
        }

        // ---------------------------------------------------------------- schema
        private static readonly string[] SchemaStatements = new string[] {
            "CREATE TABLE pm_setting (skey NVARCHAR(40) PRIMARY KEY, svalue NVARCHAR(400))",
            "CREATE TABLE pm_customer (customer_id BIGINT PRIMARY KEY, customer_ref NVARCHAR(20), full_name NVARCHAR(80) NOT NULL, email NVARCHAR(80), phone NVARCHAR(20), dob NVARCHAR(10), local_flag NCHAR(1) NOT NULL, cached_at NVARCHAR(19) NOT NULL)",
            "CREATE TABLE pm_property (property_id BIGINT PRIMARY KEY, customer_id BIGINT NOT NULL, address_line NVARCHAR(120) NOT NULL, city NVARCHAR(60) NOT NULL, region_code NVARCHAR(4) NOT NULL, year_built INT NOT NULL, construction NVARCHAR(12) NOT NULL, replacement_value BIGINT NOT NULL, flood_zone NCHAR(1) NOT NULL)",
            "CREATE TABLE pm_policy (policy_id BIGINT PRIMARY KEY, policy_no NVARCHAR(20) NOT NULL, customer_id BIGINT NOT NULL, customer NVARCHAR(80), status NVARCHAR(12) NOT NULL, sum_insured BIGINT NOT NULL, deductible BIGINT NOT NULL, premium BIGINT NOT NULL, effective_date NVARCHAR(10), expiry_date NVARCHAR(10), events NTEXT)",
            "CREATE TABLE pm_claim (claim_id BIGINT PRIMARY KEY, claim_no NVARCHAR(20) NOT NULL, policy_id BIGINT NOT NULL, loss_date NVARCHAR(10), description NVARCHAR(400), status NVARCHAR(12) NOT NULL, reserve_amt BIGINT NOT NULL, paid_amt BIGINT NOT NULL, fraud_flag NCHAR(1) NOT NULL, adjuster_id BIGINT NOT NULL)",
            "CREATE TABLE pm_outbox (outbox_id INT IDENTITY(1,1) PRIMARY KEY, op_type NVARCHAR(20) NOT NULL, payload NTEXT NOT NULL, created_at NVARCHAR(19) NOT NULL, status NVARCHAR(10) NOT NULL, attempts INT NOT NULL, last_message NVARCHAR(400))",
            "CREATE TABLE pm_synclog (log_id INT IDENTITY(1,1) PRIMARY KEY, logged_at NVARCHAR(19) NOT NULL, line NVARCHAR(400) NOT NULL)",
            "CREATE INDEX ix_pm_property_customer ON pm_property (customer_id)",
            "CREATE INDEX ix_pm_policy_customer ON pm_policy (customer_id)",
            "CREATE INDEX ix_pm_outbox_status ON pm_outbox (status)"
        };

        private void EnsureSchema()
        {
            if (Scalar("SELECT COUNT(*) FROM INFORMATION_SCHEMA.TABLES WHERE TABLE_NAME = 'pm_setting'") > 0) { return; }
            SqlCeTransaction tx = conn.BeginTransaction();
            try
            {
                for (int i = 0; i < SchemaStatements.Length; i++) { Run(tx, SchemaStatements[i]); }
                tx.Commit();
            }
            catch { tx.Rollback(); throw; }
        }

        // ---------------------------------------------------------------- helpers
        private SqlCeCommand Command(SqlCeTransaction tx, string sql, object[] args)
        {
            SqlCeCommand cmd = conn.CreateCommand();
            cmd.CommandText = sql;
            if (tx != null) { cmd.Transaction = tx; }
            for (int i = 0; i < args.Length; i++) { cmd.Parameters.AddWithValue("@p" + i, args[i] == null ? (object)DBNull.Value : args[i]); }
            return cmd;
        }

        private void Run(SqlCeTransaction tx, string sql, params object[] args)
        {
            SqlCeCommand cmd = Command(tx, sql, args);
            try { cmd.ExecuteNonQuery(); }
            finally { cmd.Dispose(); }
        }

        private void Exec(string sql, params object[] args) { Run(null, sql, args); }

        private long Scalar(string sql, params object[] args)
        {
            SqlCeCommand cmd = Command(null, sql, args);
            try
            {
                object o = cmd.ExecuteScalar();
                return (o == null || o == DBNull.Value) ? 0 : Convert.ToInt64(o);
            }
            finally { cmd.Dispose(); }
        }

        private ArrayList Query(string sql, params object[] args)
        {
            ArrayList rows = new ArrayList();
            SqlCeCommand cmd = Command(null, sql, args);
            try
            {
                SqlCeDataReader r = cmd.ExecuteReader();
                try
                {
                    while (r.Read())
                    {
                        object[] row = new object[r.FieldCount];
                        r.GetValues(row);
                        rows.Add(row);
                    }
                }
                finally { r.Close(); }
            }
            finally { cmd.Dispose(); }
            return rows;
        }

        private static string S(object o) { return o == null || o == DBNull.Value ? null : Convert.ToString(o); }

        private static long L(object o) { return o == null || o == DBNull.Value ? 0 : Convert.ToInt64(o); }

        private static string Stamp() { return DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss"); }

        private static string Like(string text)
        {
            return "%" + (text == null ? "" : text.Trim().Replace("[", "").Replace("%", "").Replace("_", "")) + "%";
        }

        // ---------------------------------------------------------------- settings
        public string GetSetting(string key, string defaultValue)
        {
            ArrayList rows = Query("SELECT svalue FROM pm_setting WHERE skey = @p0", key);
            return rows.Count == 0 ? defaultValue : S(((object[])rows[0])[0]);
        }

        public void SetSetting(string key, string value)
        {
            Exec("DELETE FROM pm_setting WHERE skey = @p0", key);
            Exec("INSERT INTO pm_setting (skey, svalue) VALUES (@p0, @p1)", key, value);
        }

        // ---------------------------------------------------------------- customers
        private const string CustomerCols = "customer_id, customer_ref, full_name, email, phone, dob, local_flag";

        private static Customer ToCustomer(object[] r)
        {
            Customer c = new Customer();
            c.CustomerId = L(r[0]); c.CustomerRef = S(r[1]); c.FullName = S(r[2]); c.Email = S(r[3]); c.Phone = S(r[4]); c.Dob = S(r[5]);
            c.Local = S(r[6]) == "Y";
            return c;
        }

        public void SaveCustomer(Customer c)
        {
            Exec("DELETE FROM pm_customer WHERE customer_id = @p0", c.CustomerId);
            Exec("INSERT INTO pm_customer (customer_id, customer_ref, full_name, email, phone, dob, local_flag, cached_at) VALUES (@p0,@p1,@p2,@p3,@p4,@p5,@p6,@p7)",
                c.CustomerId, c.CustomerRef, c.FullName, c.Email, c.Phone, c.Dob, c.CustomerId < 0 ? "Y" : "N", Stamp());
        }

        public Customer[] FindCustomers(string text)
        {
            string sql = "SELECT TOP (200) " + CustomerCols + " FROM pm_customer";
            object[] args = new object[0];
            if (text != null && text.Trim().Length > 0)
            {
                sql += " WHERE UPPER(full_name) LIKE @p0 OR customer_ref = @p1";
                args = new object[] { Like(text).ToUpper(), text.Trim() };
            }
            ArrayList rows = Query(sql + " ORDER BY full_name", args);
            Customer[] list = new Customer[rows.Count];
            for (int i = 0; i < rows.Count; i++) { list[i] = ToCustomer((object[])rows[i]); }
            return list;
        }
        public Customer LoadCustomer(long customerId)
        {
            ArrayList rows = Query("SELECT " + CustomerCols + " FROM pm_customer WHERE customer_id = @p0", customerId);
            if (rows.Count == 0) { return null; }
            Customer c = ToCustomer((object[])rows[0]);
            ArrayList props = Query("SELECT property_id, customer_id, address_line, city, region_code, year_built, construction, replacement_value, flood_zone FROM pm_property WHERE customer_id = @p0 ORDER BY property_id DESC", customerId);
            for (int i = 0; i < props.Count; i++)
            {
                object[] r = (object[])props[i];
                Property p = new Property();
                p.PropertyId = L(r[0]); p.CustomerId = L(r[1]); p.AddressLine = S(r[2]); p.City = S(r[3]); p.RegionCode = S(r[4]);
                p.YearBuilt = (int)L(r[5]); p.Construction = S(r[6]); p.ReplacementValue = L(r[7]); p.FloodZone = S(r[8]) == "Y";
                c.Properties.Add(p);
            }
            Policy[] pols = PoliciesOf(customerId);
            for (int i = 0; i < pols.Length; i++) { c.Policies.Add(pols[i]); }
            return c;
        }

        public void ReplaceCustomerId(long localId, long serverId)
        {
            SqlCeTransaction tx = conn.BeginTransaction();
            try
            {
                Run(tx, "DELETE FROM pm_customer WHERE customer_id = @p0", serverId);
                Run(tx, "UPDATE pm_customer SET customer_id = @p0, local_flag = 'N' WHERE customer_id = @p1", serverId, localId);
                Run(tx, "UPDATE pm_property SET customer_id = @p0 WHERE customer_id = @p1", serverId, localId);
                Run(tx, "UPDATE pm_policy SET customer_id = @p0 WHERE customer_id = @p1", serverId, localId);
                tx.Commit();
            }
            catch { tx.Rollback(); throw; }
        }

        public void DeleteCustomer(long customerId)
        {
            Exec("DELETE FROM pm_property WHERE customer_id = @p0", customerId);
            Exec("DELETE FROM pm_customer WHERE customer_id = @p0", customerId);
        }

        public void SaveProperty(Property p)
        {
            Exec("DELETE FROM pm_property WHERE property_id = @p0", p.PropertyId);
            Exec("INSERT INTO pm_property (property_id, customer_id, address_line, city, region_code, year_built, construction, replacement_value, flood_zone) VALUES (@p0,@p1,@p2,@p3,@p4,@p5,@p6,@p7,@p8)",
                p.PropertyId, p.CustomerId, p.AddressLine, p.City, p.RegionCode, p.YearBuilt, p.Construction, p.ReplacementValue, p.FloodZone ? "Y" : "N");
        }

        public void DeleteProperty(long propertyId) { Exec("DELETE FROM pm_property WHERE property_id = @p0", propertyId); }

        public long NextLocalId()
        {
            // A counter in the settings table: monotonic, so an id is never reused even after rows are deleted.
            long last = Int64.Parse(GetSetting("last_local_id", "0"));
            long next = last >= 0 ? -1 : last - 1;
            SetSetting("last_local_id", next.ToString());
            return next;
        }

        // ---------------------------------------------------------------- policies
        private const string PolicyCols = "policy_id, policy_no, customer_id, customer, status, sum_insured, deductible, premium, effective_date, expiry_date, events";

        private static Policy ToPolicy(object[] r)
        {
            Policy p = new Policy();
            p.PolicyId = L(r[0]); p.PolicyNo = S(r[1]); p.CustomerId = L(r[2]); p.Customer = S(r[3]); p.Status = S(r[4]);
            p.SumInsured = L(r[5]); p.Deductible = L(r[6]); p.Premium = L(r[7]); p.EffectiveDate = S(r[8]); p.ExpiryDate = S(r[9]);
            string ev = S(r[10]);
            if (ev != null && ev.Length > 0) { string[] lines = ev.Split('\n'); for (int i = 0; i < lines.Length; i++) { p.Events.Add(lines[i]); } }
            return p;
        }

        private Policy[] PoliciesOf(long customerId)
        {
            ArrayList rows = Query("SELECT " + PolicyCols + " FROM pm_policy WHERE customer_id = @p0 ORDER BY policy_id", customerId);
            Policy[] list = new Policy[rows.Count];
            for (int i = 0; i < rows.Count; i++) { list[i] = ToPolicy((object[])rows[i]); }
            return list;
        }

        public void SavePolicy(Policy p)
        {
            string ev = null;
            if (p.Events.Count > 0) { string[] lines = new string[p.Events.Count]; for (int i = 0; i < lines.Length; i++) { lines[i] = (string)p.Events[i]; } ev = String.Join("\n", lines); }
            Exec("DELETE FROM pm_policy WHERE policy_id = @p0", p.PolicyId);
            Exec("INSERT INTO pm_policy (policy_id, policy_no, customer_id, customer, status, sum_insured, deductible, premium, effective_date, expiry_date, events) VALUES (@p0,@p1,@p2,@p3,@p4,@p5,@p6,@p7,@p8,@p9,@p10)",
                p.PolicyId, p.PolicyNo, p.CustomerId, p.Customer, p.Status, p.SumInsured, p.Deductible, p.Premium, p.EffectiveDate, p.ExpiryDate, ev);
        }

        public Policy[] FindPolicies(string status, string text)
        {
            // Filters are added to the SQL text only when used: SQL CE cannot always infer the type of a parameter compared with a literal.
            string sql = "SELECT TOP (200) " + PolicyCols + " FROM pm_policy WHERE 1 = 1";
            ArrayList args = new ArrayList();
            if (status != null && status.Trim().Length > 0) { sql += " AND status = @p" + args.Count; args.Add(status.Trim()); }
            if (text != null && text.Trim().Length > 0)
            {
                sql += " AND (policy_no = @p" + args.Count + " OR UPPER(customer) LIKE @p" + (args.Count + 1) + ")";
                args.Add(text.Trim());
                args.Add(Like(text).ToUpper());
            }
            ArrayList rows = Query(sql + " ORDER BY policy_id", (object[])args.ToArray(typeof(object)));
            Policy[] list = new Policy[rows.Count];
            for (int i = 0; i < rows.Count; i++) { list[i] = ToPolicy((object[])rows[i]); }
            return list;
        }
        public Policy LoadPolicy(long policyId)
        {
            ArrayList rows = Query("SELECT " + PolicyCols + " FROM pm_policy WHERE policy_id = @p0", policyId);
            return rows.Count == 0 ? null : ToPolicy((object[])rows[0]);
        }

        // ---------------------------------------------------------------- claims
        private const string ClaimCols = "claim_id, claim_no, policy_id, loss_date, description, status, reserve_amt, paid_amt, fraud_flag, adjuster_id";

        private static Claim ToClaim(object[] r)
        {
            Claim c = new Claim();
            c.ClaimId = L(r[0]); c.ClaimNo = S(r[1]); c.PolicyId = L(r[2]); c.LossDate = S(r[3]); c.Description = S(r[4]); c.Status = S(r[5]);
            c.ReserveAmt = L(r[6]); c.PaidAmt = L(r[7]); c.FraudFlag = S(r[8]) == "Y"; c.AdjusterId = L(r[9]);
            return c;
        }

        public void SaveClaim(Claim c)
        {
            Exec("DELETE FROM pm_claim WHERE claim_id = @p0", c.ClaimId);
            Exec("INSERT INTO pm_claim (claim_id, claim_no, policy_id, loss_date, description, status, reserve_amt, paid_amt, fraud_flag, adjuster_id) VALUES (@p0,@p1,@p2,@p3,@p4,@p5,@p6,@p7,@p8,@p9)",
                c.ClaimId, c.ClaimNo, c.PolicyId, c.LossDate, c.Description, c.Status, c.ReserveAmt, c.PaidAmt, c.FraudFlag ? "Y" : "N", c.AdjusterId);
        }

        public Claim[] FindClaims(string status, bool fraudOnly)
        {
            string sql = "SELECT TOP (200) " + ClaimCols + " FROM pm_claim WHERE 1 = 1";
            ArrayList args = new ArrayList();
            if (status != null && status.Trim().Length > 0) { sql += " AND status = @p" + args.Count; args.Add(status.Trim()); }
            if (fraudOnly) { sql += " AND fraud_flag = 'Y'"; }
            ArrayList rows = Query(sql + " ORDER BY claim_id", (object[])args.ToArray(typeof(object)));
            Claim[] list = new Claim[rows.Count];
            for (int i = 0; i < rows.Count; i++) { list[i] = ToClaim((object[])rows[i]); }
            return list;
        }
        public Claim LoadClaim(long claimId)
        {
            ArrayList rows = Query("SELECT " + ClaimCols + " FROM pm_claim WHERE claim_id = @p0", claimId);
            return rows.Count == 0 ? null : ToClaim((object[])rows[0]);
        }

        // ---------------------------------------------------------------- outbox
        private const string OutboxCols = "outbox_id, op_type, payload, created_at, status, attempts, last_message";

        private static OutboxItem ToItem(object[] r)
        {
            OutboxItem i = new OutboxItem();
            i.OutboxId = L(r[0]); i.OpType = S(r[1]); i.Payload = S(r[2]); i.CreatedAt = S(r[3]); i.Status = S(r[4]); i.Attempts = (int)L(r[5]); i.LastMessage = S(r[6]);
            return i;
        }

        public long Enqueue(string opType, string payload)
        {
            Exec("INSERT INTO pm_outbox (op_type, payload, created_at, status, attempts) VALUES (@p0,@p1,@p2,'PENDING',0)", opType, payload, Stamp());
            return Scalar("SELECT MAX(outbox_id) FROM pm_outbox");
        }

        public OutboxItem[] ListOutbox(string status)
        {
            ArrayList rows = status == null
                ? Query("SELECT " + OutboxCols + " FROM pm_outbox ORDER BY outbox_id")
                : Query("SELECT " + OutboxCols + " FROM pm_outbox WHERE status = @p0 ORDER BY outbox_id", status);
            OutboxItem[] list = new OutboxItem[rows.Count];
            for (int i = 0; i < rows.Count; i++) { list[i] = ToItem((object[])rows[i]); }
            return list;
        }

        public OutboxItem LoadOutbox(long outboxId)
        {
            ArrayList rows = Query("SELECT " + OutboxCols + " FROM pm_outbox WHERE outbox_id = @p0", outboxId);
            return rows.Count == 0 ? null : ToItem((object[])rows[0]);
        }

        public void UpdateOutbox(long outboxId, string status, int attempts, string message)
        {
            Exec("UPDATE pm_outbox SET status = @p0, attempts = @p1, last_message = @p2 WHERE outbox_id = @p3", status, attempts, message, outboxId);
        }

        public void SetOutboxPayload(long outboxId, string payload)
        {
            Exec("UPDATE pm_outbox SET payload = @p0 WHERE outbox_id = @p1", payload, outboxId);
        }

        public void DeleteOutbox(long outboxId) { Exec("DELETE FROM pm_outbox WHERE outbox_id = @p0", outboxId); }

        public int CountOutbox(string status) { return (int)Scalar("SELECT COUNT(*) FROM pm_outbox WHERE status = @p0", status); }

        // ---------------------------------------------------------------- log and cache control
        public void Log(string line)
        {
            Exec("INSERT INTO pm_synclog (logged_at, line) VALUES (@p0, @p1)", Stamp(), line.Length > 400 ? line.Substring(0, 400) : line);
            long newest = Scalar("SELECT MAX(log_id) FROM pm_synclog");
            Exec("DELETE FROM pm_synclog WHERE log_id <= @p0", newest - 100);
        }

        public string[] ReadLog()
        {
            ArrayList rows = Query("SELECT logged_at, line FROM pm_synclog ORDER BY log_id");
            string[] lines = new string[rows.Count];
            for (int i = 0; i < rows.Count; i++) { object[] r = (object[])rows[i]; lines[i] = S(r[0]) + " " + S(r[1]); }
            return lines;
        }

        public void ClearCache()
        {
            SqlCeTransaction tx = conn.BeginTransaction();
            try
            {
                Run(tx, "DELETE FROM pm_property WHERE property_id > 0");
                Run(tx, "DELETE FROM pm_customer WHERE customer_id > 0");
                Run(tx, "DELETE FROM pm_policy");
                Run(tx, "DELETE FROM pm_claim");
                Run(tx, "DELETE FROM pm_synclog");
                tx.Commit();
            }
            catch { tx.Rollback(); throw; }
        }
    }
}
