// PINS Mobile (Windows Mobile 6.5 edition) - process-wide state (the entry point is in Program.cs).
// C# 2.0 syntax only. There is no dependency injection: forms read the static Session, as period applications did.
using System;
using System.IO;
using System.Windows.Forms;

namespace Pins.Mobile
{
    public static class Session
    {
        public static IStore Store;
        public static ApiClient Api;
        public static Workbench Bench;
        public static SyncEngine Sync;
        public static UserInfo User;

        // UNVERIFIED: "ppp_peer" is the host name the Windows Mobile Device Emulator is said to resolve to the PC when cradled through
        // ActiveSync / Windows Mobile Device Center. The PINS server listens on the PC's loopback only, so a real bridge is also needed; see docs/BRING-UP.md.
        public const string DefaultServer = "http://ppp_peer:8085";

        public static void Open(IStore store)
        {
            Store = store;
            int timeout;
            if (!Int32.TryParse(store.GetSetting("timeout_seconds", "30"), out timeout)) { timeout = 30; }
            Api = new ApiClient(store.GetSetting("server_url", DefaultServer), timeout);
            Bench = new Workbench(store, Api);
            Sync = new SyncEngine(store, Api);
        }

        public static bool Can(string permission) { return User != null && User.Can(permission); }

        public static string StatusLine()
        {
            string who = User == null ? "not signed in" : User.UserName + " (" + User.Role + ")";
            return who + "  " + (Bench != null && Bench.Online ? "ONLINE" : "OFFLINE") + "  pending " + (Bench == null ? 0 : Bench.Pending);
        }

        /// <summary>Remembers who signed in so the handheld can start offline later. Convenience gate only: the server re-checks everything.</summary>
        public static void RememberUser(UserInfo u)
        {
            Store.SetSetting("last_user", u.UserName);
            Store.SetSetting("last_role", u.Role);
            Store.SetSetting("last_permissions", String.Join(",", u.Permissions));
        }

        public static UserInfo RememberedUser()
        {
            string name = Store.GetSetting("last_user", null);
            if (name == null) { return null; }
            UserInfo u = new UserInfo();
            u.UserName = name;
            u.Role = Store.GetSetting("last_role", "");
            string perms = Store.GetSetting("last_permissions", "");
            u.Permissions = perms.Length == 0 ? new string[0] : perms.Split(',');
            return u;
        }

        public static void SignOut()
        {
            try { Api.Logout(); } catch (ApiException) { }
            User = null;
            Bench.Online = false;
        }
    }
}
