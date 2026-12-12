// Orvyn Bridge for Unity: a tiny JSON reader and writer.
// Unity's JsonUtility cannot read free-form objects such as {"command": "...", "args": {...}},
// so this file turns JSON text into Dictionary / List / string / double / bool / null, and back.
using System;
using System.Collections;
using System.Collections.Generic;
using System.Globalization;
using System.Text;

namespace Orvyn
{
    public static class OrvynMiniJson
    {
        // ---------- reading ----------
        public static object Parse(string text)
        {
            var parser = new Parser(text);
            object value = parser.ReadValue();
            parser.SkipSpaces();
            if (!parser.AtEnd)
                throw new FormatException("Extra text after the JSON value.");
            return value;
        }

        class Parser
        {
            readonly string s;
            int i;
            int depth;

            public Parser(string text) { s = text ?? ""; }
            public bool AtEnd => i >= s.Length;

            public void SkipSpaces()
            {
                while (i < s.Length && char.IsWhiteSpace(s[i])) i++;
            }

            public object ReadValue()
            {
                SkipSpaces();
                if (AtEnd) throw new FormatException("The JSON ended too early.");
                char c = s[i];
                if (c == '{') return ReadObject();
                if (c == '[') return ReadArray();
                if (c == '"') return ReadString();
                if (c == 't') { Expect("true"); return true; }
                if (c == 'f') { Expect("false"); return false; }
                if (c == 'n') { Expect("null"); return null; }
                return ReadNumber();
            }

            void Expect(string word)
            {
                if (string.CompareOrdinal(s, i, word, 0, word.Length) != 0)
                    throw new FormatException($"Expected '{word}' at position {i}.");
                i += word.Length;
            }

            Dictionary<string, object> ReadObject()
            {
                if (++depth > 32) throw new FormatException("The JSON is nested too deeply.");
                var result = new Dictionary<string, object>();
                i++; // {
                SkipSpaces();
                if (i < s.Length && s[i] == '}') { i++; depth--; return result; }
                while (true)
                {
                    SkipSpaces();
                    if (AtEnd || s[i] != '"') throw new FormatException("Expected a name in quotes.");
                    string key = ReadString();
                    SkipSpaces();
                    if (AtEnd || s[i] != ':') throw new FormatException("Expected ':' after a name.");
                    i++;
                    result[key] = ReadValue();
                    SkipSpaces();
                    if (AtEnd) throw new FormatException("The JSON ended too early.");
                    if (s[i] == ',') { i++; continue; }
                    if (s[i] == '}') { i++; depth--; return result; }
                    throw new FormatException("Expected ',' or '}'.");
                }
            }

            List<object> ReadArray()
            {
                if (++depth > 32) throw new FormatException("The JSON is nested too deeply.");
                var result = new List<object>();
                i++; // [
                SkipSpaces();
                if (i < s.Length && s[i] == ']') { i++; depth--; return result; }
                while (true)
                {
                    result.Add(ReadValue());
                    SkipSpaces();
                    if (AtEnd) throw new FormatException("The JSON ended too early.");
                    if (s[i] == ',') { i++; continue; }
                    if (s[i] == ']') { i++; depth--; return result; }
                    throw new FormatException("Expected ',' or ']'.");
                }
            }

            string ReadString()
            {
                var sb = new StringBuilder();
                i++; // opening quote
                while (i < s.Length)
                {
                    char c = s[i++];
                    if (c == '"') return sb.ToString();
                    if (c != '\\') { sb.Append(c); continue; }
                    if (i >= s.Length) break;
                    char e = s[i++];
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
                            if (i + 4 > s.Length) throw new FormatException("Bad \\u escape.");
                            sb.Append((char)int.Parse(s.Substring(i, 4), NumberStyles.HexNumber, CultureInfo.InvariantCulture));
                            i += 4;
                            break;
                        default: throw new FormatException($"Bad escape '\\{e}'.");
                    }
                }
                throw new FormatException("A text value has no closing quote.");
            }

            double ReadNumber()
            {
                int start = i;
                while (i < s.Length && "+-0123456789.eE".IndexOf(s[i]) >= 0) i++;
                if (start == i) throw new FormatException($"Unexpected character '{s[start]}' at position {start}.");
                return double.Parse(s.Substring(start, i - start), NumberStyles.Float, CultureInfo.InvariantCulture);
            }
        }

        // ---------- writing ----------
        public static string Serialize(object value)
        {
            var sb = new StringBuilder();
            Write(sb, value);
            return sb.ToString();
        }

        static void Write(StringBuilder sb, object value)
        {
            switch (value)
            {
                case null: sb.Append("null"); break;
                case string text: WriteString(sb, text); break;
                case bool flag: sb.Append(flag ? "true" : "false"); break;
                case float f: sb.Append(Math.Round(f, 4).ToString("R", CultureInfo.InvariantCulture)); break;
                case double d: sb.Append(Math.Round(d, 4).ToString("R", CultureInfo.InvariantCulture)); break;
                case int n: sb.Append(n.ToString(CultureInfo.InvariantCulture)); break;
                case long n: sb.Append(n.ToString(CultureInfo.InvariantCulture)); break;
                case IDictionary dict:
                    sb.Append('{');
                    bool first = true;
                    foreach (DictionaryEntry entry in dict)
                    {
                        if (!first) sb.Append(',');
                        first = false;
                        WriteString(sb, entry.Key.ToString());
                        sb.Append(':');
                        Write(sb, entry.Value);
                    }
                    sb.Append('}');
                    break;
                case IEnumerable list:
                    sb.Append('[');
                    bool firstItem = true;
                    foreach (object item in list)
                    {
                        if (!firstItem) sb.Append(',');
                        firstItem = false;
                        Write(sb, item);
                    }
                    sb.Append(']');
                    break;
                default: WriteString(sb, value.ToString()); break;
            }
        }

        static void WriteString(StringBuilder sb, string text)
        {
            sb.Append('"');
            foreach (char c in text)
            {
                switch (c)
                {
                    case '"': sb.Append("\\\""); break;
                    case '\\': sb.Append("\\\\"); break;
                    case '\n': sb.Append("\\n"); break;
                    case '\r': sb.Append("\\r"); break;
                    case '\t': sb.Append("\\t"); break;
                    default:
                        if (c < ' ') sb.Append("\\u").Append(((int)c).ToString("x4"));
                        else sb.Append(c);
                        break;
                }
            }
            sb.Append('"');
        }
    }
}
