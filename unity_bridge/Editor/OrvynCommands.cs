// Orvyn Bridge for Unity: the allowlisted commands. They run on Unity's MAIN thread only.
//
// Orvyn speaks in Blender-style directions: x = right, y = away from the viewer, z = up, and an
// object's z is the height of its BOTTOM. Unity uses y as up, so every position is converted:
//     Orvyn (x, y, z)  ->  Unity (x, z, y)
// Replies use Orvyn's directions again, so Orvyn's tools and prompt do not change at all.
// Every change is registered with Unity's Undo, so Ctrl+Z works.
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace Orvyn
{
    /// <summary>A problem the user should hear about in plain words (becomes {"ok": false, "error": ...}).</summary>
    public class CommandError : Exception
    {
        public CommandError(string message) : base(message) { }
    }

    public static class OrvynCommands
    {
        const int MaxNameChars = 60;
        const double MaxCoord = 1000;
        const string ScenesFolder = "Assets/Scenes";
        static readonly HashSet<string> ReadOnly = new HashSet<string> { "ping", "list_objects", "build_status" };
        // Components that mark scene objects Orvyn must never list or clear.
        static readonly HashSet<string> KeepTypes = new HashSet<string> { "Camera", "Light", "Volume", "EventSystem", "Canvas" };

        delegate object Command(Args args);

        static readonly Dictionary<string, (string[] names, Command run)> Commands =
            new Dictionary<string, (string[], Command)>
            {
                { "ping", (new string[0], a => Ping()) },
                { "list_objects", (new string[0], a => ListObjects()) },
                { "add_object", (new[] { "kind", "name", "x", "y", "z", "size" }, AddObject) },
                { "add_box", (new[] { "name", "width", "depth", "height", "x", "y", "z", "parent" }, AddBox) },
                { "set_color", (new[] { "name", "r", "g", "b" }, SetColor) },
                { "move_object", (new[] { "name", "x", "y", "z" }, MoveObject) },
                { "rotate_object", (new[] { "name", "x", "y", "z" }, RotateObject) },
                { "scale_object", (new[] { "name", "factor" }, ScaleObject) },
                { "delete_object", (new[] { "name" }, DeleteObject) },
                { "clear_scene", (new string[0], a => ClearScene()) },
                { "save_scene", (new[] { "name", "overwrite" }, SaveScene) },
                { "build_game", (new[] { "level" }, a => OrvynGameBuilder.Build(a.Dict("level"))) },
                { "place_model", (new[] { "path", "name", "role", "x", "y", "width", "depth", "height", "min_size", "turn", "dangerous", "move", "overwrite" }, PlaceModel) },
                { "build_exe", (new[] { "path", "title" }, a => OrvynExeBuilder.StartBuild(a.Text("path"), a.Text("title"))) },
                { "build_status", (new string[0], a => OrvynExeBuilder.Status()) },
            };

        // ---------- one request -> one reply (never throws) ----------
        public static string Run(string line)
        {
            Dictionary<string, object> request;
            try
            {
                request = OrvynMiniJson.Parse(line) as Dictionary<string, object>;
            }
            catch (Exception)
            {
                return Fail("The request was not valid JSON.");
            }
            if (request == null)
                return Fail("The request must be a JSON object.");
            string command = request.TryGetValue("command", out object c) ? c as string : null;
            if (command == null || !Commands.ContainsKey(command))
                return Fail($"Unknown command '{command}' in Unity. Allowed commands: {string.Join(", ", Commands.Keys.OrderBy(k => k))}.");
            request.TryGetValue("args", out object rawArgs);
            var argDict = rawArgs == null ? new Dictionary<string, object>() : rawArgs as Dictionary<string, object>;
            if (argDict == null)
                return Fail("args must be a JSON object.");
            var (names, run) = Commands[command];
            string unknown = argDict.Keys.FirstOrDefault(k => !names.Contains(k));
            if (unknown != null)
                return Fail($"Wrong arguments for {command}: unknown argument '{unknown}'.");
            if (EditorApplication.isPlayingOrWillChangePlaymode && !ReadOnly.Contains(command))
                return Fail("Unity is in Play mode. Press Play again to stop it, then try again.");
            try
            {
                object result = run(new Args(argDict));
                if (!ReadOnly.Contains(command))
                    EditorSceneManager.MarkSceneDirty(SceneManager.GetActiveScene());
                return OrvynMiniJson.Serialize(new Dictionary<string, object> { { "ok", true }, { "result", result } });
            }
            catch (CommandError e)
            {
                return Fail(e.Message);
            }
            catch (Exception e)
            {
                Debug.LogException(e);
                return Fail($"Unity could not do that ({e.GetType().Name}: {e.Message}).");
            }
        }

        public static string Fail(string message) =>
            OrvynMiniJson.Serialize(new Dictionary<string, object> { { "ok", false }, { "error", message } });

        // ---------- reading arguments ----------
        class Args
        {
            readonly Dictionary<string, object> values;
            public Args(Dictionary<string, object> values) { this.values = values; }

            public bool Has(string key) => values.TryGetValue(key, out object v) && v != null && !(v is string s && s == "");

            public string Name(string key = "name")
            {
                string name = values.TryGetValue(key, out object v) && v != null ? Convert.ToString(v, CultureInfo.InvariantCulture).Trim() : "";
                if (name == "") throw new CommandError("An object name is needed.");
                if (name.Length > MaxNameChars) throw new CommandError($"Object names can be at most {MaxNameChars} characters.");
                return name;
            }

            public float Number(string key, double low, double high, double? fallback = null)
            {
                if (!values.TryGetValue(key, out object v) || v == null)
                {
                    if (fallback.HasValue) return (float)fallback.Value;
                    throw new CommandError($"{key} is needed.");
                }
                double number;
                try { number = Convert.ToDouble(v, CultureInfo.InvariantCulture); }
                catch (Exception) { throw new CommandError($"{key} must be a number."); }
                if (double.IsNaN(number) || number < low || number > high)
                    throw new CommandError($"{key} must be between {Fmt(low)} and {Fmt(high)}.");
                return (float)number;
            }

            public float Coord(string key) => Number(key, -MaxCoord, MaxCoord, 0);

            public string Text(string key) =>
                values.TryGetValue(key, out object v) && v != null ? Convert.ToString(v, CultureInfo.InvariantCulture) : "";

            public Dictionary<string, object> Dict(string key) =>
                values.TryGetValue(key, out object v) ? v as Dictionary<string, object> : null;

            public bool Flag(string key)
            {
                if (!values.TryGetValue(key, out object v) || v == null) return false;
                if (v is bool b) return b;
                string text = Convert.ToString(v, CultureInfo.InvariantCulture).Trim().ToLowerInvariant();
                return text == "true" || text == "1" || text == "yes";
            }
        }

        // ---------- helpers ----------
        static string Fmt(double v) => Math.Round(v, 2).ToString("0.##", CultureInfo.InvariantCulture);

        static Vector3 ToUnity(float x, float y, float z) => new Vector3(x, z, y);

        static bool IsKept(GameObject go) =>
            go.GetComponents<Component>().Any(comp => comp != null && KeepTypes.Contains(comp.GetType().Name));

        /// <summary>Every object in the open scene (including inactive ones), parents before children.</summary>
        static IEnumerable<GameObject> AllObjects()
        {
            foreach (GameObject root in SceneManager.GetActiveScene().GetRootGameObjects())
                foreach (Transform t in root.GetComponentsInChildren<Transform>(true))
                    yield return t.gameObject;
        }

        static GameObject FindOrNull(string name) => AllObjects().FirstOrDefault(go => go.name == name);

        static GameObject Find(string name) =>
            FindOrNull(name) ?? throw new CommandError($"There is no object called '{name}'. Use list_objects to see the names.");

        /// <summary>World bounds of an object and its children, or a point if it has no visible parts.</summary>
        static Bounds WorldBounds(GameObject go)
        {
            Renderer[] renderers = go.GetComponentsInChildren<Renderer>();
            if (renderers.Length == 0) return new Bounds(go.transform.position, Vector3.zero);
            Bounds bounds = renderers[0].bounds;
            foreach (Renderer r in renderers.Skip(1)) bounds.Encapsulate(r.bounds);
            return bounds;
        }

        static string Describe(GameObject go)
        {
            Bounds b = WorldBounds(go);
            return $"size {Fmt(b.size.x)} x {Fmt(b.size.z)} x {Fmt(b.size.y)} m, top at z={Fmt(b.max.y)}";
        }

        static string KindOf(GameObject go)
        {
            var filter = go.GetComponent<MeshFilter>();
            if (filter != null && filter.sharedMesh != null) return filter.sharedMesh.name.ToLowerInvariant();
            return go.transform.childCount > 0 ? "group" : "empty";
        }

        /// <summary>Same name again replaces the old object, so a retried request never makes duplicates.</summary>
        static void RemoveExisting(string name)
        {
            GameObject old = FindOrNull(name);
            if (old != null) Undo.DestroyObjectImmediate(old);
        }

        // ---------- the commands ----------
        static object Ping() => new Dictionary<string, object>
        {
            { "unity", Application.unityVersion },
            { "scene", SceneManager.GetActiveScene().name },
            { "objects", AllObjects().Count(go => !IsKept(go)) },
        };

        static object ListObjects()
        {
            var result = new List<object>();
            foreach (GameObject go in AllObjects())
            {
                if (IsKept(go)) continue;
                Bounds b = WorldBounds(go);
                Vector3 p = go.transform.position;
                result.Add(new Dictionary<string, object>
                {
                    { "name", go.name },
                    { "kind", KindOf(go) },
                    { "location", new List<object> { Math.Round(p.x, 3), Math.Round(p.z, 3), Math.Round(b.min.y, 3) } },
                    { "top", Math.Round(b.max.y, 3) },
                    { "size", new List<object> { Math.Round(b.size.x, 3), Math.Round(b.size.z, 3), Math.Round(b.size.y, 3) } },
                    { "parent", go.transform.parent != null ? go.transform.parent.name : null },
                });
            }
            return result;
        }

        static object AddObject(Args a)
        {
            string kind = a.Has("kind") ? a.Name("kind").ToLowerInvariant() : "";
            string name = a.Name();
            float size = a.Number("size", 0.01, 100, 1);
            Vector3 bottom = ToUnity(a.Coord("x"), a.Coord("y"), a.Coord("z"));
            PrimitiveType type;
            Vector3 scale;
            float height;
            switch (kind)
            {
                case "cube": type = PrimitiveType.Cube; scale = Vector3.one * size; height = size; break;
                case "sphere": type = PrimitiveType.Sphere; scale = Vector3.one * size; height = size; break;
                case "cylinder": type = PrimitiveType.Cylinder; scale = new Vector3(size, size / 2, size); height = size; break;
                case "capsule": type = PrimitiveType.Capsule; scale = new Vector3(size / 2, size / 2, size / 2); height = size; break;
                case "plane": type = PrimitiveType.Plane; scale = new Vector3(size / 10, 1, size / 10); height = 0; break;
                case "cone":
                    throw new CommandError("Unity has no cone shape. Use cylinder, capsule or sphere, or build the cone in Blender.");
                case "table": case "chair": case "lamp": case "goblet":
                    throw new CommandError($"The {kind} preset is only in Blender for now. In Unity, build it from cubes and cylinders (add_box).");
                default:
                    throw new CommandError($"Unknown kind '{kind}'. In Unity use: cube, sphere, cylinder, capsule or plane.");
            }
            RemoveExisting(name);
            GameObject go = GameObject.CreatePrimitive(type);
            go.name = name;
            go.transform.localScale = scale;
            go.transform.position = bottom + new Vector3(0, height / 2, 0);   // stand ON the bottom point
            Undo.RegisterCreatedObjectUndo(go, $"Orvyn add {name}");
            return $"Added {kind} '{name}' standing at ({Fmt(bottom.x)}, {Fmt(bottom.z)}, {Fmt(bottom.y)}), {Describe(go)}.";
        }

        static object AddBox(Args a)
        {
            string name = a.Name();
            float width = a.Number("width", 0.01, 100), depth = a.Number("depth", 0.01, 100), height = a.Number("height", 0.01, 100);
            Vector3 bottom = ToUnity(a.Coord("x"), a.Coord("y"), a.Coord("z"));
            GameObject parent = a.Has("parent") ? Find(a.Name("parent")) : null;
            RemoveExisting(name);
            GameObject go = GameObject.CreatePrimitive(PrimitiveType.Cube);
            go.name = name;
            if (parent != null) go.transform.SetParent(parent.transform, false);   // x, y, z measured from the parent
            go.transform.localScale = new Vector3(width, height, depth);
            go.transform.localPosition = bottom + new Vector3(0, height / 2, 0);
            Undo.RegisterCreatedObjectUndo(go, $"Orvyn add {name}");
            string group = parent != null ? $" as a part of '{parent.name}'" : "";
            return $"Added box '{name}' ({Fmt(width)} x {Fmt(depth)} x {Fmt(height)} m){group}, top at z={Fmt(WorldBounds(go).max.y)}.";
        }

        internal static Material NewMaterial(Color color, string name)
        {
            Shader shader = Shader.Find("Universal Render Pipeline/Lit") ?? Shader.Find("Standard");
            var material = new Material(shader) { name = "Orvyn_" + name };
            if (material.HasProperty("_BaseColor")) material.SetColor("_BaseColor", color);   // URP
            if (material.HasProperty("_Color")) material.SetColor("_Color", color);           // built-in
            return material;
        }

        static object SetColor(Args a)
        {
            GameObject go = Find(a.Name());
            var color = new Color(a.Number("r", 0, 1), a.Number("g", 0, 1), a.Number("b", 0, 1));
            Renderer[] renderers = go.GetComponentsInChildren<Renderer>();
            if (renderers.Length == 0)
                throw new CommandError($"'{go.name}' has nothing visible to colour.");
            foreach (Renderer r in renderers)   // a group colours all of its parts
            {
                Undo.RecordObject(r, $"Orvyn colour {go.name}");
                r.sharedMaterial = NewMaterial(color, r.gameObject.name);
            }
            return $"'{go.name}' is now coloured ({Fmt(color.r)}, {Fmt(color.g)}, {Fmt(color.b)}).";
        }

        static object MoveObject(Args a)
        {
            GameObject go = Find(a.Name());
            Vector3 target = ToUnity(a.Coord("x"), a.Coord("y"), a.Coord("z"));
            Transform t = go.transform;
            float bottomOffset = t.position.y - WorldBounds(go).min.y;   // keep the BOTTOM at the given height
            Undo.RecordObject(t, $"Orvyn move {go.name}");
            t.position = new Vector3(target.x, target.y + bottomOffset, target.z);
            return $"Moved '{go.name}' to ({Fmt(target.x)}, {Fmt(target.z)}, {Fmt(target.y)}).";
        }

        static object RotateObject(Args a)
        {
            GameObject go = Find(a.Name());
            float x = a.Number("x", -360, 360, 0), y = a.Number("y", -360, 360, 0), z = a.Number("z", -360, 360, 0);
            Undo.RecordObject(go.transform, $"Orvyn rotate {go.name}");
            // Blender turns counter-clockwise seen from above; Unity's axes are mirrored, hence the minus signs.
            go.transform.localEulerAngles = new Vector3(-x, -z, -y);
            return $"Rotated '{go.name}' to ({Fmt(x)}, {Fmt(y)}, {Fmt(z)}) degrees.";
        }

        static object ScaleObject(Args a)
        {
            GameObject go = Find(a.Name());
            float factor = a.Number("factor", 0.05, 20);
            Transform t = go.transform;
            Vector3 newScale = t.localScale * factor;
            if (new[] { newScale.x, newScale.y, newScale.z }.Any(v => Mathf.Abs(v) < 0.01f || Mathf.Abs(v) > 100))
                throw new CommandError("That would make the object too small or too big.");
            float oldBottom = WorldBounds(go).min.y;
            Undo.RecordObject(t, $"Orvyn scale {go.name}");
            t.localScale = newScale;
            float shift = oldBottom - WorldBounds(go).min.y;   // keep it standing where it stood
            t.position += new Vector3(0, shift, 0);
            return $"Scaled '{go.name}' by {Fmt(factor)}.";
        }

        static object PlaceModel(Args a) => OrvynModels.Place(new OrvynModels.Options
        {
            Path = a.Text("path"), Name = a.Name(), Role = a.Text("role"),
            X = a.Number("x", -500, 500, 0), Y = a.Number("y", -500, 500, 0),
            Size = new Vector3(a.Number("width", 0.1, 200, 2), a.Number("height", 0.1, 200, 2), a.Number("depth", 0.1, 200, 2)),
            MinSize = a.Number("min_size", 0.1, 100, 1), Turn = a.Number("turn", -360, 360, 0), Move = a.Number("move", 0, 50, 0),
            Dangerous = a.Flag("dangerous"), Overwrite = a.Flag("overwrite"),
        });

        static object DeleteObject(Args a)
        {
            GameObject go = Find(a.Name());
            string name = go.name;
            int parts = go.GetComponentsInChildren<Transform>(true).Length - 1;
            Undo.DestroyObjectImmediate(go);   // a group is deleted together with its parts
            return $"Deleted '{name}'" + (parts > 0 ? $" and its {parts} parts." : ".");
        }

        static object ClearScene()
        {
            var doomed = SceneManager.GetActiveScene().GetRootGameObjects()
                .Where(go => !go.GetComponentsInChildren<Component>(true).Any(comp => comp != null && KeepTypes.Contains(comp.GetType().Name)))
                .ToList();
            foreach (GameObject go in doomed) Undo.DestroyObjectImmediate(go);
            return $"Deleted {doomed.Count} objects. The camera, lights and settings objects were kept.";
        }

        static object SaveScene(Args a)
        {
            string name = a.Name();
            if (name.EndsWith(".unity", StringComparison.OrdinalIgnoreCase)) name = name.Substring(0, name.Length - 6);
            if (name.Length == 0 || name.Any(ch => !(char.IsLetterOrDigit(ch) || ch == ' ' || ch == '_' || ch == '-')))
                throw new CommandError("Use a simple scene name with letters, numbers, spaces, - or _ (no folders).");
            string path = $"{ScenesFolder}/{name}.unity";
            if (File.Exists(path) && !a.Flag("overwrite"))
                throw new CommandError($"EXISTS: {path} already exists.");
            Directory.CreateDirectory(ScenesFolder);
            if (!EditorSceneManager.SaveScene(SceneManager.GetActiveScene(), path, true))
                throw new CommandError($"Unity could not save {path}.");
            AssetDatabase.Refresh();
            return $"Saved a copy of the scene as {path}.";
        }
    }
}
