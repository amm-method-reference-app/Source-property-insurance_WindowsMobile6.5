// PINS Mobile (Windows Mobile 6.5 edition) - customer screens, property capture and quote. C# 2.0, Windows Forms (Compact Framework subset).
using System;
using System.Drawing;
using System.Windows.Forms;

namespace Pins.Mobile
{
    public sealed class CustomerListForm : Form
    {
        private TextBox search;
        private ListBox list;
        private Label note;
        private Customer[] rows = new Customer[0];

        public CustomerListForm()
        {
            Text = "Customers";
            MinimizeBox = false;
            Panel top = new Panel();
            top.Dock = DockStyle.Top;
            top.Height = 140;
            Controls.Add(top);
            note = UiKit.AddLabel(top, "");
            if (Session.Can("CUSTOMER_WRITE")) { UiKit.AddButton(top, "New customer", new EventHandler(OnNew)); }
            UiKit.AddButton(top, "Open", new EventHandler(OnOpen));
            UiKit.AddButton(top, "Search", new EventHandler(OnSearch));
            search = UiKit.AddField(top, "Name or reference", "", 80);
            list = new ListBox();
            list.Dock = DockStyle.Fill;
            Controls.Add(list);
            list.BringToFront();
            Reload();
        }

        private void Reload()
        {
            bool cached = false;
            Customer[] found = null;
            if (!UiKit.Guard(this, delegate() { found = Session.Bench.SearchCustomers(search.Text, out cached); })) { return; }
            rows = found;
            list.Items.Clear();
            for (int i = 0; i < rows.Length; i++) { list.Items.Add(rows[i].ToString()); }
            note.Text = rows.Length + " found" + (cached ? " - showing cached data" : "");
        }

        private void OnSearch(object sender, EventArgs e) { Reload(); }

        private void OnNew(object sender, EventArgs e)
        {
            CustomerEditForm f = new CustomerEditForm(null);
            f.ShowDialog();
            f.Dispose();
            Reload();
        }

        private void OnOpen(object sender, EventArgs e)
        {
            int i = list.SelectedIndex;
            if (i < 0 || i >= rows.Length) { UiKit.Info("Select a customer first."); return; }
            CustomerForm f = new CustomerForm(rows[i].CustomerId);
            f.ShowDialog();
            f.Dispose();
            Reload();
        }
    }

    /// <summary>Create (existing == null) or edit contact details.</summary>
    public sealed class CustomerEditForm : Form
    {
        private readonly Customer existing;
        private TextBox name, email, phone, dob;

        public CustomerEditForm(Customer existing)
        {
            this.existing = existing;
            Text = existing == null ? "New customer" : "Edit contact";
            MinimizeBox = false;
            Panel p = UiKit.NewScroller(this);
            UiKit.AddButton(p, "Save", new EventHandler(OnSave));
            dob = UiKit.AddField(p, "Date of birth (yyyy-MM-dd)", existing == null ? "" : existing.Dob, 10);
            phone = UiKit.AddField(p, "Phone", existing == null ? "" : existing.Phone, 20);
            email = UiKit.AddField(p, "Email", existing == null ? "" : existing.Email, 80);
            name = UiKit.AddField(p, "Full name", existing == null ? "" : existing.FullName, 80);
            if (existing != null) { name.ReadOnly = true; dob.ReadOnly = true; }
        }

        private void OnSave(object sender, EventArgs e)
        {
            bool sent = false;
            bool ok = UiKit.Guard(this, delegate()
            {
                sent = existing == null
                    ? Session.Bench.CreateCustomer(name.Text, email.Text, phone.Text, dob.Text)
                    : Session.Bench.UpdateCustomer(existing, email.Text, phone.Text);
            });
            if (!ok) { return; }
            UiKit.Info(sent ? "Saved on the server." : "Saved on the device and queued for the next sync.");
            DialogResult = DialogResult.OK;
        }
    }

    public sealed class CustomerForm : Form
    {
        private readonly long customerId;
        private Customer customer;
        private ListBox list;
        private Label head;
        private Label note;

        public CustomerForm(long customerId)
        {
            this.customerId = customerId;
            Text = "Customer";
            MinimizeBox = false;
            Panel bottom = new Panel();
            bottom.Dock = DockStyle.Bottom;
            bottom.Height = 106;
            Controls.Add(bottom);
            UiKit.AddButton(bottom, "Open selected policy", new EventHandler(OnPolicy));
            if (Session.Can("POLICY_QUOTE")) { UiKit.AddButton(bottom, "Quote selected property", new EventHandler(OnQuote)); }
            if (Session.Can("CUSTOMER_WRITE")) { UiKit.AddButton(bottom, "Add property", new EventHandler(OnAddProperty)); }
            if (Session.Can("CUSTOMER_WRITE")) { UiKit.AddButton(bottom, "Edit contact", new EventHandler(OnEdit)); }
            Panel top = new Panel();
            top.Dock = DockStyle.Top;
            top.Height = 40;
            Controls.Add(top);
            note = UiKit.AddLabel(top, "");
            head = UiKit.AddLabel(top, "");
            list = new ListBox();
            list.Dock = DockStyle.Fill;
            Controls.Add(list);
            list.BringToFront();
            Reload();
        }

        private void Reload()
        {
            bool cached = false;
            Customer c = null;
            if (!UiKit.Guard(this, delegate() { c = Session.Bench.OpenCustomer(customerId, out cached); })) { return; }
            if (c == null) { UiKit.Problem("This customer is not in the device cache. Connect and search again."); Close(); return; }
            customer = c;
            head.Text = c.FullName + "  " + c.Email + "  " + c.Phone;
            note.Text = cached ? "Showing cached data" : "Live from the server";
            list.Items.Clear();
            for (int i = 0; i < c.Properties.Count; i++) { list.Items.Add("PROPERTY  " + c.Properties[i]); }
            for (int i = 0; i < c.Policies.Count; i++) { list.Items.Add("POLICY    " + c.Policies[i]); }
        }

        private Property SelectedProperty()
        {
            int i = list.SelectedIndex;
            return (customer != null && i >= 0 && i < customer.Properties.Count) ? (Property)customer.Properties[i] : null;
        }

        private Policy SelectedPolicy()
        {
            int i = list.SelectedIndex - (customer == null ? 0 : customer.Properties.Count);
            return (customer != null && i >= 0 && i < customer.Policies.Count) ? (Policy)customer.Policies[i] : null;
        }

        private void OnEdit(object sender, EventArgs e)
        {
            if (customer == null) { return; }
            CustomerEditForm f = new CustomerEditForm(customer);
            f.ShowDialog();
            f.Dispose();
            Reload();
        }

        private void OnAddProperty(object sender, EventArgs e)
        {
            if (customer == null) { return; }
            PropertyForm f = new PropertyForm(customer.CustomerId);
            f.ShowDialog();
            f.Dispose();
            Reload();
        }

        private void OnQuote(object sender, EventArgs e)
        {
            Property p = SelectedProperty();
            if (p == null) { UiKit.Info("Select a property row first."); return; }
            QuoteForm f = new QuoteForm(p);
            f.ShowDialog();
            f.Dispose();
            Reload();
        }

        private void OnPolicy(object sender, EventArgs e)
        {
            Policy p = SelectedPolicy();
            if (p == null) { UiKit.Info("Select a policy row first."); return; }
            PolicyForm f = new PolicyForm(p.PolicyId);
            f.ShowDialog();
            f.Dispose();
            Reload();
        }
    }

    public sealed class PropertyForm : Form
    {
        private readonly long customerId;
        private TextBox address, city, region, year, value;
        private ComboBox construction;
        private CheckBox flood;

        public PropertyForm(long customerId)
        {
            this.customerId = customerId;
            Text = "Add property";
            MinimizeBox = false;
            Panel p = UiKit.NewScroller(this);
            UiKit.AddButton(p, "Save", new EventHandler(OnSave));
            flood = UiKit.AddCheck(p, "In a flood zone", false);
            value = UiKit.AddField(p, "Replacement value (e.g. 300000.00)", "", 16);
            construction = UiKit.AddChoice(p, "Construction", new string[] { "BRICK", "WOOD", "CONCRETE", "STEEL" }, "BRICK");
            year = UiKit.AddField(p, "Year built", "", 4);
            region = UiKit.AddField(p, "Region code (e.g. N1)", "", 4);
            city = UiKit.AddField(p, "City", "", 60);
            address = UiKit.AddField(p, "Address", "", 120);
        }

        private void OnSave(object sender, EventArgs e)
        {
            bool sent = false;
            bool ok = UiKit.Guard(this, delegate()
            {
                sent = Session.Bench.AddProperty(customerId, address.Text, city.Text, region.Text, year.Text, (string)construction.SelectedItem, value.Text, flood.Checked);
            });
            if (!ok) { return; }
            UiKit.Info(sent ? "Property saved on the server." : "Property saved on the device and queued for the next sync.");
            DialogResult = DialogResult.OK;
        }
    }

    public sealed class QuoteForm : Form
    {
        private readonly Property property;
        private TextBox sumInsured, deductible, effective;
        private Label estimate;

        public QuoteForm(Property property)
        {
            this.property = property;
            Text = "Quote";
            MinimizeBox = false;
            Panel p = UiKit.NewScroller(this);
            estimate = UiKit.AddLabel(p, "");
            estimate.Height = 54;
            UiKit.AddButton(p, "Submit quote (online only)", new EventHandler(OnSubmit));
            UiKit.AddButton(p, "Estimate premium", new EventHandler(OnEstimate));
            effective = UiKit.AddField(p, "Effective date (yyyy-MM-dd)", Dates.Today(), 10);
            deductible = UiKit.AddField(p, "Deductible", "2500.00", 16);
            sumInsured = UiKit.AddField(p, "Sum insured (max 120% of " + Money.Display(property.ReplacementValue) + ")", "", 16);
            UiKit.AddLabel(p, property.ToString());
        }

        private void OnEstimate(object sender, EventArgs e)
        {
            UiKit.Guard(this, delegate()
            {
                long si = Money.ParsePositive(sumInsured.Text, "Sum insured");
                long ded = Money.Parse(deductible.Text, "Deductible");
                Rating.CheckSumInsured(si, property.ReplacementValue);
                RatingEstimate r = Rating.Estimate(si, ded, property.Construction, property.YearBuilt, DateTime.Now.Year, property.FloodZone, Rating.DefaultReferralThreshold);
                estimate.Text = "Estimate " + Money.Display(r.Premium) + (r.Referral ? " - would be referred: " + r.Reason : "") + " (server premium is authoritative)";
            });
        }

        private void OnSubmit(object sender, EventArgs e)
        {
            long id = 0;
            if (!UiKit.Guard(this, delegate() { id = Session.Bench.Quote(property, sumInsured.Text, deductible.Text, effective.Text); })) { return; }
            UiKit.Info("Quote created on the server (policy id " + id + ").");
            DialogResult = DialogResult.OK;
        }
    }
}
