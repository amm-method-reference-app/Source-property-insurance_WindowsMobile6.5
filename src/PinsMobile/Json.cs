// PINS Mobile (Windows Mobile 6.5 edition) - hand-written JSON reader/writer.
// No JSON library existed in the .NET Compact Framework 2.0/3.5 base class library, so this is written by hand,
// as period applications did. C# 2.0 syntax only.
using System;
using System.Collections;
using System.Globalization;
using System.Text;

namespace Pins.Mobile
{
    public class JsonException : Exception
    {
        public JsonException(string message) : base(message) { }
    }

    /// <summary>Read-only view of one parsed JSON value. Missing keys read as null / 0 / false / empty.</summary>
    public sealed class JsonNode
    {
        private readonly object value;
        private static readonly JsonNode Empty = new JsonNode(null);

        private JsonNode(object v) { value = v; }

        public static JsonNode Parse(string text)
        {
            if (text == null) { throw new JsonException("No JSON text"); }
            Parser p = new Parser(text);
            object v = p.ReadValue();
            p.SkipSpace();
            if (!p.AtEnd) { throw new JsonException("Unexpected text after the JSON value"); }
            return new JsonNode(v);
        }

        public bool IsNull { get { return value == null; } }
        public bool IsArray { get { return value is ArrayList; } }
        public bool IsObject { get { return value is Hashtable; } }

        public int Count
        {
            get
            {
                ArrayList a = value as ArrayList;
                return a == null ? 0 : a.Count;
            }
        }

        public JsonNode At(int index)
        {
            ArrayList a = value as ArrayList;
            if (a == null || index < 0 || index >= a.Count) { return Empty; }
            return new JsonNode(a[index]);
        }

        private object Member(string key)
        {
            Hashtable h = value as Hashtable;
            if (h == null) { return null; }
            return h[key];
        }

        public bool Has(string key)
        {
            Hashtable h = value as Hashtable;
            return h != null && h.ContainsKey(key);
        }

        public string Str(string key) { return Text(Member(key)); }
        public long Long(string key) { return Number(Member(key)); }
        public bool Bool(string key) { object m = Member(key); return m is bool && (bool)m; }

        public JsonNode Arr(string key)
        {
            object m = Member(key);
            return m is ArrayList ? new JsonNode(m) : new JsonNode(new ArrayList());
        }

        public JsonNode Obj(string key)
        {
            object m = Member(key);
            return m is Hashtable ? new JsonNode(m) : Empty;
        }

        /// <summary>Any member as a node of whatever type it is (number, null, array, object). Missing = null node.</summary>
        public JsonNode Child(string key)
        {
            Hashtable h = value as Hashtable;
            if (h == null || !h.ContainsKey(key)) { return Empty; }
            return new JsonNode(h[key]);
        }

        public string AsString() { return Text(value); }
        public long AsLong() { return Number(value); }
        public bool AsBool() { return value is bool && (bool)value; }

        private static string Text(object o)
        {
            if (o == null) { return null; }
            if (o is string) { return (string)o; }
            if (o is bool) { return ((bool)o) ? "true" : "false"; }
            if (o is double) { return ((double)o).ToString(CultureInfo.InvariantCulture); }
            return Convert.ToString(o, CultureInfo.InvariantCulture);
        }

        private static long Number(object o)
        {
            if (o is long) { return (long)o; }
            if (o is double) { return (long)(double)o; }
            return 0;
        }

        private sealed class Parser
        {
            private readonly string s;
            private int pos;

            public Parser(string text) { s = text; pos = 0; }

            public bool AtEnd { get { return pos >= s.Length; } }

            public void SkipSpace()
            {
                while (pos < s.Length && (s[pos] == ' ' || s[pos] == '\t' || s[pos] == '\r' || s[pos] == '\n')) { pos++; }
            }

            public object ReadValue()
            {
                SkipSpace();
                if (pos >= s.Length) { throw new JsonException("Unexpected end of JSON"); }
                char c = s[pos];
                if (c == '{') { return ReadObject(); }
                if (c == '[') { return ReadArray(); }
                if (c == '"') { return ReadString(); }
                if (c == 't') { Expect("true"); return true; }
                if (c == 'f') { Expect("false"); return false; }
                if (c == 'n') { Expect("null"); return null; }
                return ReadNumber();
            }

            private void Expect(string word)
            {
                if (String.CompareOrdinal(s, pos, word, 0, word.Length) != 0) { throw new JsonException("Bad JSON literal at " + pos); }
                pos += word.Length;
            }

            private Hashtable ReadObject()
            {
                Hashtable h = new Hashtable();
                pos++;
                SkipSpace();
                if (pos < s.Length && s[pos] == '}') { pos++; return h; }
                while (true)
                {
                    SkipSpace();
                    if (pos >= s.Length || s[pos] != '"') { throw new JsonException("Object key expected at " + pos); }
                    string key = ReadString();
                    SkipSpace();
                    if (pos >= s.Length || s[pos] != ':') { throw new JsonException("':' expected at " + pos); }
                    pos++;
                    h[key] = ReadValue();
                    SkipSpace();
                    if (pos >= s.Length) { throw new JsonException("Unterminated object"); }
                    if (s[pos] == ',') { pos++; continue; }
                    if (s[pos] == '}') { pos++; return h; }
                    throw new JsonException("',' or '}' expected at " + pos);
                }
            }

            private ArrayList ReadArray()
            {
                ArrayList a = new ArrayList();
                pos++;
                SkipSpace();
                if (pos < s.Length && s[pos] == ']') { pos++; return a; }
                while (true)
                {
                    a.Add(ReadValue());
                    SkipSpace();
                    if (pos >= s.Length) { throw new JsonException("Unterminated array"); }
                    if (s[pos] == ',') { pos++; continue; }
                    if (s[pos] == ']') { pos++; return a; }
                    throw new JsonException("',' or ']' expected at " + pos);
                }
            }

            private string ReadString()
            {
                StringBuilder sb = new StringBuilder();
                pos++;
                while (true)
                {
                    if (pos >= s.Length) { throw new JsonException("Unterminated string"); }
                    char c = s[pos++];
                    if (c == '"') { return sb.ToString(); }
                    if (c != '\\') { sb.Append(c); continue; }
                    if (pos >= s.Length) { throw new JsonException("Bad escape"); }
                    char e = s[pos++];
                    switch (e)
                    {
                        case '"': sb.Append('"'); break;
                        case '\\': sb.Append('\\'); break;
                        case '/': sb.Append('/'); break;
                        case 'b': sb.Append('\b'); break;
                        case 'f': sb.Append('\f'); break;
                        case 'n': sb.Append('\n'); break;
                        case 'r': sb.Append('\r'); break;
                        case 't': sb.Append('\t'); break;
                        case 'u':
                            if (pos + 4 > s.Length) { throw new JsonException("Bad unicode escape"); }
                            sb.Append((char)Int32.Parse(s.Substring(pos, 4), NumberStyles.HexNumber, CultureInfo.InvariantCulture));
                            pos += 4;
                            break;
                        default: throw new JsonException("Bad escape \\" + e);
                    }
                }
            }

            private object ReadNumber()
            {
                int start = pos;
                bool real = false;
                while (pos < s.Length)
                {
                    char c = s[pos];
                    if (c == '.' || c == 'e' || c == 'E') { real = true; pos++; }
                    else if ((c >= '0' && c <= '9') || c == '-' || c == '+') { pos++; }
                    else { break; }
                }
                string t = s.Substring(start, pos - start);
                if (t.Length == 0) { throw new JsonException("Unexpected character at " + start); }
                try
                {
                    if (real) { return Double.Parse(t, CultureInfo.InvariantCulture); }
                    return Int64.Parse(t, CultureInfo.InvariantCulture);
                }
                catch (FormatException) { throw new JsonException("Bad number: " + t); }
            }
        }
    }

    /// <summary>Builds JSON text. Objects keep the order the caller gave.</summary>
    public static class JsonWriter
    {
        public static string Quote(string s)
        {
            if (s == null) { return "null"; }
            StringBuilder sb = new StringBuilder(s.Length + 2);
            sb.Append('"');
            for (int i = 0; i < s.Length; i++)
            {
                char c = s[i];
                switch (c)
                {
                    case '"': sb.Append("\\\""); break;
                    case '\\': sb.Append("\\\\"); break;
                    case '\n': sb.Append("\\n"); break;
                    case '\r': sb.Append("\\r"); break;
                    case '\t': sb.Append("\\t"); break;
                    default:
                        if (c < ' ') { sb.Append("\\u").Append(((int)c).ToString("x4", CultureInfo.InvariantCulture)); }
                        else { sb.Append(c); }
                        break;
                }
            }
            sb.Append('"');
            return sb.ToString();
        }

        public static string Value(object v)
        {
            if (v == null) { return "null"; }
            if (v is string) { return Quote((string)v); }
            if (v is bool) { return ((bool)v) ? "true" : "false"; }
            if (v is int || v is long) { return Convert.ToString(v, CultureInfo.InvariantCulture); }
            throw new JsonException("Unsupported JSON value type " + v.GetType().Name);
        }

        /// <summary>Object("name", value, "name2", value2 ...). An odd argument count is a programming error.</summary>
        public static string Object(params object[] nameValues)
        {
            if (nameValues.Length % 2 != 0) { throw new JsonException("Name/value arguments must come in pairs"); }
            StringBuilder sb = new StringBuilder("{");
            for (int i = 0; i < nameValues.Length; i += 2)
            {
                if (i > 0) { sb.Append(','); }
                sb.Append(Quote((string)nameValues[i])).Append(':').Append(Value(nameValues[i + 1]));
            }
            return sb.Append('}').ToString();
        }
    }
}
