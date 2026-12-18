// PINS Mobile (Windows Mobile 6.5 edition) - policy and claim screens. C# 2.0, Windows Forms (Compact Framework subset).
using System;
using System.Drawing;
using System.Windows.Forms;

namespace Pins.Mobile
{
    public sealed class PolicyListForm : Form
    {
        private TextBox search;
        private ComboBox status;
        private ListBox list;
        private Label note;
        private Policy[] rows = new Policy[0];

        public PolicyListForm()
        {
            Text = "Policies";
            MinimizeBox = false;
            Panel top = new Panel();
            top.Dock = DockStyle.Top;
            top.Height = 154;
            Controls.Add(top);
            note = UiKit.AddLabel(top, "");
            UiKit.AddButton(top, "Open", new EventHandler(OnOpen));
            UiKit.AddButton(top, "Search", new EventHandler(OnSearch));
            status = UiKit.AddChoice(top, "Status", new string[] { "(any)", "QUOTE", "REFERRED", "BOUND", "ACTIVE", "CANCELLED", "EXPIRED" }, "(any)");
            search = UiKit.AddField(top, "Policy no. or customer name", "", 80);
            list = new ListBox();
            list.Dock = DockStyle.Fill;
            Controls.Add(list);
            list.BringToFront();
            Reload();
        }

        private void Reload()
        {
            bool cached = false;
            Policy[] found = null;
            string st = status.SelectedIndex <= 0 ? null : (string)status.SelectedItem;
            if (!UiKit.Guard(this, delegate() { found = Session.Bench.SearchPolicies(st, search.Text, out cached); })) { return; }
            rows = found;
            list.Items.Clear();
            for (int i = 0; i < rows.Length; i++) { list.Items.Add(rows[i].ToString() + "  " + rows[i].Customer); }
            note.Text = rows.Length + " found" + (cached ? " - showing cached data" : "");
        }

        private void OnSearch(object sender, EventArgs e) { Reload(); }

        private void OnOpen(object sender, EventArgs e)
        {
            int i = list.SelectedIndex;
            if (i < 0 || i >= rows.Length) { UiKit.Info("Select a policy first."); return; }
            PolicyForm f = new PolicyForm(rows[i].PolicyId);
            f.ShowDialog();
            f.Dispose();
            Reload();
        }
    }

    public sealed class PolicyForm : Form
    {
        private readonly long policyId;
        private Policy policy;
        private ListBox events;
        private Label head;
        private Label note;

        public PolicyForm(long policyId)
        {
            this.policyId = policyId;
            Text = "Policy";
            MinimizeBox = false;
            Panel bottom = new Panel();
            bottom.Dock = DockStyle.Bottom;
            bottom.Height = 80;
            Controls.Add(bottom);
            if (Session.Can("CLAIM_WRITE")) { UiKit.AddButton(bottom, "Lodge claim (FNOL)", new EventHandler(OnClaim)); }
            if (Session.Can("POLICY_BIND")) { UiKit.AddButton(bottom, "Activate", new EventHandler(OnActivate)); }
            if (Session.Can("POLICY_BIND")) { UiKit.AddButton(bottom, "Bind", new EventHandler(OnBind)); }
            Panel top = new Panel();
            top.Dock = DockStyle.Top;
            top.Height = 58;
            Controls.Add(top);
            note = UiKit.AddLabel(top, "");
            head = UiKit.AddLabel(top, "");
            head.Height = 36;
            events = new ListBox();
            events.Dock = DockStyle.Fill;
            Controls.Add(events);
            events.BringToFront();
            Reload();
        }

        private void Reload()
        {
            bool cached = false;
            Policy p = null;
            if (!UiKit.Guard(this, delegate() { p = Session.Bench.OpenPolicy(policyId, out cached); })) { return; }
            if (p == null) { UiKit.Problem("This policy is not in the device cache."); Close(); return; }
            policy = p;
            head.Text = p.PolicyNo + "  " + p.Status + "\r\nInsured " + Money.Display(p.SumInsured) + "  premium " + Money.Display(p.Premium) + "  to " + p.ExpiryDate;
            note.Text = cached ? "Showing cached data" : "Live from the server";
            events.Items.Clear();
            for (int i = 0; i < p.Events.Count; i++) { events.Items.Add(p.Events[i]); }
            if (p.Events.Count == 0) { events.Items.Add("(no events cached)"); }
        }

        private void OnBind(object sender, EventArgs e)
        {
            if (policy == null || !UiKit.Confirm("Bind " + policy.PolicyNo + "? This issues an invoice.")) { return; }
            if (UiKit.Guard(this, delegate() { Session.Bench.Bind(policy); })) { Reload(); }
        }

        private void OnActivate(object sender, EventArgs e)
        {
            if (policy == null || !UiKit.Confirm("Activate " + policy.PolicyNo + "?")) { return; }
            if (UiKit.Guard(this, delegate() { Session.Bench.Activate(policy); })) { Reload(); }
        }

        private void OnClaim(object sender, EventArgs e)
        {
            if (policy == null) { return; }
            if (!PolicyRules.CanClaim(policy.Status)) { UiKit.Problem("Claims can only be lodged against ACTIVE policies."); return; }
            FnolForm f = new FnolForm(policy);
            f.ShowDialog();
            f.Dispose();
        }
    }

    public sealed class FnolForm : Form
    {
        private readonly Policy policy;
        private TextBox lossDate, description;

        public FnolForm(Policy policy)
        {
            this.policy = policy;
            Text = "First notice of loss";
            MinimizeBox = false;
            Panel p = UiKit.NewScroller(this);
            UiKit.AddButton(p, "Lodge claim", new EventHandler(OnSave));
            description = UiKit.AddField(p, "What happened (max 400)", "", 400);
            description.Multiline = true;
            description.Height = 70;
            lossDate = UiKit.AddField(p, "Loss date (yyyy-MM-dd)", Dates.Today(), 10);
            UiKit.AddLabel(p, "Policy " + policy.PolicyNo + " (" + policy.EffectiveDate + " to " + policy.ExpiryDate + ")");
        }

        private void OnSave(object sender, EventArgs e)
        {
            bool sent = false;
            if (!UiKit.Guard(this, delegate() { sent = Session.Bench.Fnol(policy, lossDate.Text, description.Text); })) { return; }
            UiKit.Info(sent ? "Claim lodged on the server." : "Claim saved on the device and queued. The server checks the loss date against the policy term when it syncs.");
            DialogResult = DialogResult.OK;
        }
    }

    public sealed class ClaimListForm : Form
    {
        private ComboBox status;
        private CheckBox fraudOnly;
        private ListBox list;
        private Label note;
        private Claim[] rows = new Claim[0];

        public ClaimListForm()
        {
            Text = "Claims";
            MinimizeBox = false;
            Panel top = new Panel();
            top.Dock = DockStyle.Top;
            top.Height = 140;
            Controls.Add(top);
            note = UiKit.AddLabel(top, "");
            UiKit.AddButton(top, "Open", new EventHandler(OnOpen));
            UiKit.AddButton(top, "Search", new EventHandler(OnSearch));
            fraudOnly = UiKit.AddCheck(top, "Fraud-flagged only", false);
            status = UiKit.AddChoice(top, "Status", new string[] { "(any)", "OPEN", "INVESTIGATE", "SETTLED", "DENIED", "CLOSED" }, "(any)");
            list = new ListBox();
            list.Dock = DockStyle.Fill;
            Controls.Add(list);
            list.BringToFront();
            Reload();
        }

        private void Reload()
        {
            bool cached = false;
            Claim[] found = null;
            string st = status.SelectedIndex <= 0 ? null : (string)status.SelectedItem;
            if (!UiKit.Guard(this, delegate() { found = Session.Bench.SearchClaims(st, fraudOnly.Checked, out cached); })) { return; }
            rows = found;
            list.Items.Clear();
            for (int i = 0; i < rows.Length; i++) { list.Items.Add(rows[i].ToString()); }
            note.Text = rows.Length + " found" + (cached ? " - showing cached data" : "");
        }

        private void OnSearch(object sender, EventArgs e) { Reload(); }

        private void OnOpen(object sender, EventArgs e)
        {
            int i = list.SelectedIndex;
            if (i < 0 || i >= rows.Length) { UiKit.Info("Select a claim first."); return; }
            ClaimForm f = new ClaimForm(rows[i].ClaimId);
            f.ShowDialog();
            f.Dispose();
            Reload();
        }
    }

    public sealed class ClaimForm : Form
    {
        private readonly long claimId;
        private Claim claim;
        private Label head;
        private Label note;
        private TextBox amount;

        public ClaimForm(long claimId)
        {
            this.claimId = claimId;
            Text = "Claim";
            MinimizeBox = false;
            Panel p = UiKit.NewScroller(this);
            if (Session.Can("CLAIM_WRITE"))
            {
                UiKit.AddButton(p, "Close claim (online)", new EventHandler(OnClose));
                UiKit.AddButton(p, "Deny (online)", new EventHandler(OnDeny));
                UiKit.AddButton(p, "Settle (online)", new EventHandler(OnSettle));
                UiKit.AddButton(p, "Toggle fraud flag", new EventHandler(OnFraud));
            }
            if (Session.Can("CLAIM_PAY")) { UiKit.AddButton(p, "Pay amount (online only)", new EventHandler(OnPay)); }
            if (Session.Can("CLAIM_WRITE")) { UiKit.AddButton(p, "Set reserve to amount", new EventHandler(OnReserve)); }
            amount = UiKit.AddField(p, "Amount (e.g. 1250.00)", "", 16);
            note = UiKit.AddLabel(p, "");
            head = UiKit.AddLabel(p, "");
            head.Height = 90;
            Reload();
        }

        private void Reload()
        {
            bool cached = false;
            Claim c = null;
            if (!UiKit.Guard(this, delegate() { c = Session.Bench.OpenClaim(claimId, out cached); })) { return; }
            if (c == null) { UiKit.Problem("This claim is not in the device cache."); Close(); return; }
            claim = c;
            head.Text = c.ClaimNo + "  " + c.Status + (c.FraudFlag ? "  FRAUD FLAG" : "") + "\r\nLoss " + c.LossDate + "\r\nReserve " + Money.Display(c.ReserveAmt) + "  paid " + Money.Display(c.PaidAmt) + "\r\n" + c.Description;
            note.Text = cached ? "Showing cached data" : "Live from the server";
        }

        private void OnReserve(object sender, EventArgs e)
        {
            bool sent = false;
            if (!UiKit.Guard(this, delegate() { sent = Session.Bench.SetReserve(claim, amount.Text); })) { return; }
            UiKit.Info(sent ? "Reserve set on the server." : "Reserve change queued for the next sync.");
            Reload();
        }

        private void OnFraud(object sender, EventArgs e)
        {
            bool sent = false;
            if (!UiKit.Guard(this, delegate() { sent = Session.Bench.FlagFraud(claim, !claim.FraudFlag); })) { return; }
            UiKit.Info(sent ? "Fraud flag updated on the server." : "Fraud flag change queued for the next sync.");
            Reload();
        }

        private void OnPay(object sender, EventArgs e)
        {
            if (!UiKit.Confirm("Pay " + amount.Text + " on " + claim.ClaimNo + "? This posts to the ledger and cannot be undone here.")) { return; }
            if (UiKit.Guard(this, delegate() { Session.Bench.Pay(claim, amount.Text); })) { UiKit.Info("Payment recorded on the server."); Reload(); }
        }

        private void ChangeStatus(string to)
        {
            if (!UiKit.Confirm("Change " + claim.ClaimNo + " from " + claim.Status + " to " + to + "?")) { return; }
            if (UiKit.Guard(this, delegate() { Session.Bench.MoveClaim(claim, to); })) { Reload(); }
        }

        private void OnSettle(object sender, EventArgs e) { ChangeStatus("SETTLED"); }

        private void OnDeny(object sender, EventArgs e) { ChangeStatus("DENIED"); }

        private void OnClose(object sender, EventArgs e) { ChangeStatus("CLOSED"); }
    }
}
