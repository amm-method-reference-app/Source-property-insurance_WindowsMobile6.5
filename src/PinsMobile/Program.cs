// PINS Mobile (Windows Mobile 6.5 edition) - application entry point. Kept apart from Session.cs so the portable code compiles without SQL CE.
// C# 2.0 syntax only.
using System;
using System.IO;
using System.Windows.Forms;

namespace Pins.Mobile
{
    public static class Program
    {
        [MTAThread]
        public static void Main()
        {
            string dbPath = Path.Combine(Path.GetDirectoryName(System.Reflection.Assembly.GetExecutingAssembly().GetName().CodeBase.Replace("file:///", "")), "pinsmobile.sdf");
            IStore store;
            try { store = new SqlCeStore(dbPath); }
            catch (Exception ex)
            {
                MessageBox.Show("The local database could not be opened:\r\n" + ex.Message, "PINS Mobile", MessageBoxButtons.OK, MessageBoxIcon.Hand, MessageBoxDefaultButton.Button1);
                return;
            }
            Session.Open(store);
            while (true)
            {
                LoginForm login = new LoginForm();
                DialogResult r = login.ShowDialog();
                login.Dispose();
                if (r != DialogResult.OK) { break; }
                MainForm main = new MainForm();
                Application.Run(main);
                bool again = main.SignedOut;
                main.Dispose();
                if (!again) { break; }
            }
            ((SqlCeStore)store).Dispose();
        }
    }
}
