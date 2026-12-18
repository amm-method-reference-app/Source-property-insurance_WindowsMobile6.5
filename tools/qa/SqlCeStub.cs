// SYNTAX-ONLY STAND-IN for System.Data.SqlServerCe, written from memory of the SQL Server Compact 3.5 API.
// Purpose: let scripts/compile-check.ps1 type-check SqlCeStore.cs and Program.cs when the real assembly is not installed.
// It proves only that those files are internally consistent with THIS stub. It does NOT prove they match the real SQL CE assembly:
// every member below is UNVERIFIED against Microsoft's documentation. Never ship this file in the device build.
using System;
using System.Data;

namespace System.Data.SqlServerCe
{
    public class SqlCeConnection : IDisposable
    {
        public SqlCeConnection(string connectionString) { }
        public void Open() { }
        public void Close() { }
        public void Dispose() { }
        public SqlCeCommand CreateCommand() { return null; }
        public SqlCeTransaction BeginTransaction() { return null; }
    }

    public class SqlCeEngine : IDisposable
    {
        public SqlCeEngine(string connectionString) { }
        public void CreateDatabase() { }
        public void Dispose() { }
    }

    public class SqlCeTransaction : IDisposable
    {
        public void Commit() { }
        public void Rollback() { }
        public void Dispose() { }
    }

    public class SqlCeParameter
    {
    }

    public class SqlCeParameterCollection
    {
        public SqlCeParameter AddWithValue(string name, object value) { return null; }
    }

    public class SqlCeCommand : IDisposable
    {
        public string CommandText;
        public SqlCeTransaction Transaction;
        public SqlCeParameterCollection Parameters { get { return null; } }
        public int ExecuteNonQuery() { return 0; }
        public object ExecuteScalar() { return null; }
        public SqlCeDataReader ExecuteReader() { return null; }
        public void Dispose() { }
    }

    public class SqlCeDataReader : IDisposable
    {
        public int FieldCount { get { return 0; } }
        public bool Read() { return false; }
        public int GetValues(object[] values) { return 0; }
        public void Close() { }
        public void Dispose() { }
    }
}
