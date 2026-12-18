// PINS Mobile (Windows Mobile 6.5 edition) - small helpers so each form stays short.
// Layouts are built in code with docking (no designer files). A docked control added LATER sits ABOVE earlier ones, so forms add their\n// controls bottom-to-top and the helpers below never call BringToFront (only Fill-docked lists do, in the forms).
// C# 2.0 syntax only.
using System;
using System.Drawing;
using System.Windows.Forms;

namespace Pins.Mobile
{
    public static class UiKit
    {
        public static Label AddLabel(Control parent, string text)
        {
            Label l = new Label();
            l.Text = text;
            l.Dock = DockStyle.Top;
            l.Height = 18;
            parent.Controls.Add(l);
            return l;
        }

        public static TextBox AddField(Control parent, string label, string value, int maxLength)
        {
            TextBox t = new TextBox();
            t.Text = value == null ? "" : value;
            t.MaxLength = maxLength;
            t.Dock = DockStyle.Top;
            parent.Controls.Add(t);
            AddLabel(parent, label);
            return t;
        }

        public static CheckBox AddCheck(Control parent, string text, bool value)
        {
            CheckBox c = new CheckBox();
            c.Text = text;
            c.Checked = value;
            c.Dock = DockStyle.Top;
            c.Height = 22;
            parent.Controls.Add(c);
            return c;
        }

        public static Button AddButton(Control parent, string text, EventHandler onClick)
        {
            Button b = new Button();
            b.Text = text;
            b.Dock = DockStyle.Top;
            b.Height = 26;
            b.Click += onClick;
            parent.Controls.Add(b);
            return b;
        }

        public static ComboBox AddChoice(Control parent, string label, string[] items, string selected)
        {
            ComboBox c = new ComboBox();
            // The Compact Framework ComboBox has no DropDownStyle: it is always a drop-down list. UNVERIFIED (see UNVERIFIED_APIS.md).
            for (int i = 0; i < items.Length; i++) { c.Items.Add(items[i]); }
            int at = Array.IndexOf(items, selected);
            c.SelectedIndex = at < 0 ? 0 : at;
            c.Dock = DockStyle.Top;
            parent.Controls.Add(c);
            AddLabel(parent, label);
            return c;
        }

        public static Panel NewScroller(Form form)
        {
            Panel p = new Panel();
            p.Dock = DockStyle.Fill;
            p.AutoScroll = true;
            form.Controls.Add(p);
            return p;
        }

        public static void Info(string text) { MessageBox.Show(text, "PINS Mobile", MessageBoxButtons.OK, MessageBoxIcon.Asterisk, MessageBoxDefaultButton.Button1); }

        public static void Problem(string text) { MessageBox.Show(text, "PINS Mobile", MessageBoxButtons.OK, MessageBoxIcon.Exclamation, MessageBoxDefaultButton.Button1); }

        public static bool Confirm(string text)
        {
            return MessageBox.Show(text, "PINS Mobile", MessageBoxButtons.YesNo, MessageBoxIcon.Question, MessageBoxDefaultButton.Button2) == DialogResult.Yes;
        }

        /// <summary>Runs an action with the wait cursor and turns every expected failure into a message. Returns true when it completed.</summary>
        public static bool Guard(Form owner, MethodInvoker action)
        {
            Cursor.Current = Cursors.WaitCursor;
            try
            {
                action();
                return true;
            }
            catch (RuleException ex) { Problem(ex.Message); }
            catch (ApiException ex)
            {
                if (ex.IsAuth)
                {
                    Session.Api.ForgetSession();
                    Session.Bench.Online = false;
                    Problem("Your session ended. Sign in again to go online. Your work is kept on the device.");
                }
                else { Problem(ex.Message); }
            }
            catch (JsonException ex) { Problem("The server reply was not understood: " + ex.Message); }
            finally { Cursor.Current = Cursors.Default; }
            return false;
        }

        public static Form NewForm(string title)
        {
            Form f = new Form();
            f.Text = title;
            f.MinimizeBox = false;
            return f;
        }
    }
}
