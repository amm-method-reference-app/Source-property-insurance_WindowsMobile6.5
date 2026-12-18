// PINS Mobile (Windows Mobile 6.5 edition) - login, main menu, settings and outbox screens. C# 2.0, Windows Forms (Compact Framework subset).
using System;
using System.Drawing;
using System.Windows.Forms;

namespace Pins.Mobile
{
    public sealed class LoginForm : Form
    {
        private TextBox userBox;
        private TextBox passBox;
        private Label note;

        public LoginForm()
        {
            Text = "PINS Mobile - sign in";
            MinimizeBox = false;
            Panel p = UiKit.NewScroller(this);
            // Added bottom-to-top: the screen shows server note, user, password, Sign in, Work offline, Settings.
            UiKit.AddButton(p, "Settings", new EventHandler(OnSettings));
            UiKit.AddButton(p, "Work offline", new EventHandler(OnOffline));
            UiKit.AddButton(p, "Sign in", new EventHandler(OnSignIn));
            passBox = UiKit.AddField(p, "Password", "", 80);
            passBox.PasswordChar = '*';
            userBox = UiKit.AddField(p, "User name", Session.Store.GetSetting("last_user", ""), 30);
            note = UiKit.AddLabel(p, "Server: " + Session.Api.BaseUrl);
            userBox.Focus();
        }

        private void OnSignIn(object sender, EventArgs e)
        {
            string user = userBox.Text.Trim();
            string pw = passBox.Text;
            if (user.Length == 0 || pw.Length == 0) { UiKit.Problem("Enter a user name and password."); return; }
            UserInfo found = null;
            bool ok = UiKit.Guard(this, delegate() { found = Session.Api.Login(user, pw); });
            passBox.Text = "";                                    // the password is never kept
            if (!ok) { Session.Bench.Online = false; return; }
            Session.User = found;
            Session.RememberUser(found);
            Session.Bench.Online = true;
            DialogResult = DialogResult.OK;
        }

        private void OnOffline(object sender, EventArgs e)
        {
            UserInfo u = Session.RememberedUser();
            if (u == null) { UiKit.Problem("Nobody has signed in on this device yet, so there is no cached identity to work offline with."); return; }
            if (!UiKit.Confirm("Work offline as " + u.UserName + " (" + u.Role + ")? This only opens cached data; the server re-checks everything when you sync.")) { return; }
            Session.User = u;
            Session.Bench.Online = false;
            DialogResult = DialogResult.OK;
        }

        private void OnSettings(object sender, EventArgs e)
        {
            SettingsForm f = new SettingsForm();
            f.ShowDialog();
            f.Dispose();
            note.Text = "Server: " + Session.Api.BaseUrl;
        }
    }

    public sealed class MainForm : Form
    {
        private Label status;
        public bool SignedOut;

        public MainForm()
        {
            Text = "PINS Mobile";
            MinimizeBox = false;
            Panel p = UiKit.NewScroller(this);
            UiKit.AddButton(p, "Sign out", new EventHandler(OnSignOut));
            UiKit.AddButton(p, "Settings", new EventHandler(OnSettings));
            UiKit.AddButton(p, "Sync now", new EventHandler(OnSync));
            UiKit.AddButton(p, "Outbox", new EventHandler(OnOutbox));
            if (Session.Can("CLAIM_WRITE")) { UiKit.AddButton(p, "Claims", new EventHandler(OnClaims)); }
            if (Session.Can("CUSTOMER_READ")) { UiKit.AddButton(p, "Policies", new EventHandler(OnPolicies)); }
            if (Session.Can("CUSTOMER_READ")) { UiKit.AddButton(p, "Customers", new EventHandler(OnCustomers)); }
            status = UiKit.AddLabel(p, "");
            RefreshStatus();
            Activated += new EventHandler(OnActivated);
        }

        private void OnActivated(object sender, EventArgs e) { RefreshStatus(); }

        private void RefreshStatus() { status.Text = Session.StatusLine(); }

        private void OnCustomers(object sender, EventArgs e) { Open(new CustomerListForm()); }

        private void OnPolicies(object sender, EventArgs e) { Open(new PolicyListForm()); }

        private void OnClaims(object sender, EventArgs e) { Open(new ClaimListForm()); }

        private void OnOutbox(object sender, EventArgs e) { Open(new OutboxForm()); }

        private void OnSettings(object sender, EventArgs e) { Open(new SettingsForm()); }

        private void Open(Form f)
        {
            f.ShowDialog();
            f.Dispose();
            RefreshStatus();
        }

        private void OnSync(object sender, EventArgs e)
        {
            if (!Session.Api.SignedIn)
            {
                UiKit.Problem("Sign out and sign in again with the server reachable to sync.");
                return;
            }
            SyncReport report = null;
            UiKit.Guard(this, delegate() { Session.Bench.Online = true; report = Session.Sync.Run(); });
            if (report != null)
            {
                if (report.StoppedOffline || report.NeedsSignIn) { Session.Bench.Online = false; }
                UiKit.Info(report.ToString());
            }
            RefreshStatus();
        }

        private void OnSignOut(object sender, EventArgs e)
        {
            if (Session.Bench.Pending > 0 && !UiKit.Confirm(Session.Bench.Pending + " change(s) are still waiting in the outbox. They stay on the device. Sign out anyway?")) { return; }
            Session.SignOut();
            SignedOut = true;
            Close();
        }
    }

    public sealed class SettingsForm : Form
    {
        private TextBox urlBox;
        private TextBox timeoutBox;

        public SettingsForm()
        {
            Text = "Settings";
            MinimizeBox = false;
            Panel p = UiKit.NewScroller(this);
            UiKit.AddButton(p, "Clear cached data", new EventHandler(OnClear));
            UiKit.AddButton(p, "Save", new EventHandler(OnSave));
            timeoutBox = UiKit.AddField(p, "Timeout (seconds, 5-120)", Session.Store.GetSetting("timeout_seconds", "30"), 3);
            urlBox = UiKit.AddField(p, "Server URL (http://host:port)", Session.Store.GetSetting("server_url", Session.DefaultServer), 200);
        }

        private void OnSave(object sender, EventArgs e)
        {
            int t;
            if (!Int32.TryParse(timeoutBox.Text.Trim(), out t) || t < 5 || t > 120) { UiKit.Problem("Timeout must be a whole number between 5 and 120."); return; }
            string url = urlBox.Text.Trim();
            if (!url.StartsWith("http://") && !url.StartsWith("https://")) { UiKit.Problem("The server URL must start with http:// or https://"); return; }
            if (!UiKit.Guard(this, delegate() { Session.Api.Configure(url, t); })) { return; }
            Session.Store.SetSetting("server_url", url);
            Session.Store.SetSetting("timeout_seconds", t.ToString());
            DialogResult = DialogResult.OK;
        }

        private void OnClear(object sender, EventArgs e)
        {
            if (!UiKit.Confirm("Delete cached customers, policies and claims from this device? Queued changes in the outbox are kept.")) { return; }
            Session.Store.ClearCache();
            UiKit.Info("Cached data cleared.");
        }
    }

    public sealed class OutboxForm : Form
    {
        private ListBox list;
        private OutboxItem[] items;
        private Label detail;

        public OutboxForm()
        {
            Text = "Outbox";
            MinimizeBox = false;
            Panel p = new Panel();
            p.Dock = DockStyle.Bottom;
            p.Height = 118;
            Controls.Add(p);
            UiKit.AddButton(p, "Show sync log", new EventHandler(OnLog));
            UiKit.AddButton(p, "Discard", new EventHandler(OnDiscard));
            UiKit.AddButton(p, "Retry / keep server / overwrite", new EventHandler(OnResolve));
            detail = UiKit.AddLabel(p, "Select an item");
            list = new ListBox();
            list.Dock = DockStyle.Fill;
            list.SelectedIndexChanged += new EventHandler(OnPick);
            Controls.Add(list);
            list.BringToFront();
            Reload();
        }

        private void Reload()
        {
            items = Session.Store.ListOutbox(null);
            list.Items.Clear();
            for (int i = 0; i < items.Length; i++) { list.Items.Add(items[i].ToString()); }
            if (items.Length == 0) { list.Items.Add("(outbox is empty)"); }
        }

        private OutboxItem Selected()
        {
            int i = list.SelectedIndex;
            return (i < 0 || i >= items.Length) ? null : items[i];
        }

        private void OnPick(object sender, EventArgs e)
        {
            OutboxItem it = Selected();
            detail.Text = it == null ? "" : it.OpType + ", tries " + it.Attempts;
        }

        private void OnResolve(object sender, EventArgs e)
        {
            OutboxItem it = Selected();
            if (it == null) { return; }
            if (it.Status == OutboxItem.Failed)
            {
                Session.Sync.Retry(it.OutboxId);
            }
            else if (it.Status == OutboxItem.Conflict)
            {
                bool overwrite = UiKit.Confirm("Overwrite the server values with your edit?\r\nYes = overwrite, No = keep the server values.");
                UiKit.Guard(this, delegate() { Session.Sync.ResolveConflict(it.OutboxId, overwrite); });
            }
            else { UiKit.Info("Nothing to resolve for a " + it.Status + " item."); return; }
            Reload();
        }

        private void OnDiscard(object sender, EventArgs e)
        {
            OutboxItem it = Selected();
            if (it == null || !UiKit.Confirm("Discard this queued change? It will never be sent.")) { return; }
            UiKit.Guard(this, delegate() { Session.Sync.Discard(it.OutboxId); });
            Reload();
        }

        private void OnLog(object sender, EventArgs e)
        {
            string[] lines = Session.Store.ReadLog();
            int from = lines.Length > 12 ? lines.Length - 12 : 0;
            string[] tail = new string[lines.Length - from];
            Array.Copy(lines, from, tail, 0, tail.Length);
            UiKit.Info(tail.Length == 0 ? "The sync log is empty." : String.Join("\r\n", tail));
        }
    }
}
