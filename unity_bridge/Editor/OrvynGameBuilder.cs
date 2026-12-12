// Orvyn Bridge for Unity: build_game turns a level plan (designed by Orvyn's AI, checked by Orvyn)
// into a playable scene made of Game Kit pieces. Press Play to play it.
//
// The plan uses Orvyn's directions: x = right, y = forward (away from the camera), heights in metres.
// Unity's up is y, so a point (x, y) on the floor becomes Unity (x, height, y).
using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using Orvyn.GameKit;
using UnityEditor;
using UnityEngine;

namespace Orvyn
{
    public static class OrvynGameBuilder
    {
        public const string RootName = "OrvynGame";
        static readonly string[] Modes = { "gates", "match", "collect" };

        public static object Build(Dictionary<string, object> level)
        {
            if (level == null) throw new CommandError("build_game needs a level plan.");
            string mode = Text(level, "mode", "gates");
            if (!Modes.Contains(mode)) throw new CommandError($"Unknown game mode '{mode}'. Use gates, match or collect.");
            List<object> paletteData = List(level, "palette");
            if (paletteData.Count < 1 || paletteData.Count > 9) throw new CommandError("The palette needs 1 to 9 colours.");
            var paletteNames = new List<string>();
            var palette = new List<Color>();
            foreach (object entry in paletteData)
            {
                var colour = entry as Dictionary<string, object> ?? throw new CommandError("Each palette colour needs a name and rgb.");
                paletteNames.Add(Text(colour, "name", "colour"));
                palette.Add(Rgb(colour, "rgb"));
            }

            GameObject old = GameObject.Find(RootName);
            if (old != null) Undo.DestroyObjectImmediate(old);   // a new game replaces the old one

            var root = new GameObject(RootName);
            OrvynGameManager game = root.AddComponent<OrvynGameManager>();
            game.title = Text(level, "title", "Orvyn Game");
            game.goal = Text(level, "goal", "");
            game.mode = mode;
            game.palette = palette.ToArray();
            game.paletteNames = paletteNames.ToArray();
            game.numberKeysChangeColour = Flag(level, "number_keys", true);
            game.lives = (int)Num(level, "lives", 3, 1, 9);
            game.timeLimit = Num(level, "time_limit", 0, 0, 600);
            game.coinsToWin = (int)Num(level, "coins_to_win", 0, 0, 500);
            game.roundTime = Num(level, "round_time", 5, 2, 30);
            game.roundsToWin = (int)Num(level, "rounds_to_win", 5, 1, 50);

            var counts = new Dictionary<string, int>();
            if (level.TryGetValue("floor", out object floorData) && floorData is Dictionary<string, object> floor)
            {
                float width = Num(floor, "width", 12, 2, 200), length = Num(floor, "length", 30, 2, 400);
                Box(root, "Floor", new Vector3(width, 0.2f, length), new Vector3(0, -0.1f, 0), Rgb(floor, "rgb"), solid: true);
            }

            foreach (object item in List(level, "objects"))
            {
                var o = item as Dictionary<string, object> ?? throw new CommandError("Each object must be a JSON object.");
                string type = Text(o, "type", "");
                float x = Num(o, "x", 0, -500, 500), y = Num(o, "y", 0, -500, 500);
                int colour = (int)Num(o, "colour", 0, 0, palette.Count - 1);
                string name = $"{type}_{(counts.TryGetValue(type, out int n) ? n : 0) + 1}";
                switch (type)
                {
                    case "gate":
                    {
                        float width = Num(o, "width", 4, 0.5f, 100), height = Num(o, "height", 3, 0.5f, 20);
                        GameObject gate = Box(root, name, new Vector3(width, height, 0.3f), new Vector3(x, height / 2, y), palette[colour], solid: true);
                        gate.AddComponent<OrvynColorGate>().colourIndex = colour;
                        break;
                    }
                    case "pad":
                    {
                        float size = Num(o, "size", 1.5f, 0.5f, 10);
                        GameObject pad = Shape(root, name, PrimitiveType.Cylinder, new Vector3(size, 0.05f, size), new Vector3(x, 0.05f, y), palette[colour]);
                        TriggerBox(pad, 2f);
                        pad.AddComponent<OrvynColorPad>().colourIndex = colour;
                        break;
                    }
                    case "tile":
                    {
                        float size = Num(o, "size", 2, 0.5f, 20);
                        GameObject tile = Box(root, name, new Vector3(size * 0.95f, 0.2f, size * 0.95f), new Vector3(x, -0.1f, y), palette[colour], solid: true);
                        tile.AddComponent<OrvynColorTile>().colourIndex = colour;
                        break;
                    }
                    case "coin":
                    {
                        float z = Num(o, "z", 1, 0.3f, 20);
                        GameObject coin = Shape(root, name, PrimitiveType.Cylinder, new Vector3(0.6f, 0.04f, 0.6f), new Vector3(x, z, y), new Color(1f, 0.8f, 0.1f));
                        coin.transform.rotation = Quaternion.Euler(90, 0, 0);
                        coin.GetComponent<Collider>().isTrigger = true;
                        coin.AddComponent<OrvynCoin>();
                        break;
                    }
                    case "hazard":
                    {
                        float width = Num(o, "width", 1, 0.2f, 50), depth = Num(o, "depth", 1, 0.2f, 50), height = Num(o, "height", 1, 0.2f, 10);
                        GameObject hazard = Box(root, name, new Vector3(width, height, depth), new Vector3(x, height / 2, y), new Color(0.9f, 0.1f, 0.05f), solid: false);
                        OrvynHazard danger = hazard.AddComponent<OrvynHazard>();
                        danger.moveDistance = Num(o, "move", 0, 0, 50);
                        break;
                    }
                    case "wall":
                    {
                        float width = Num(o, "width", 1, 0.1f, 200), depth = Num(o, "depth", 1, 0.1f, 400), height = Num(o, "height", 2, 0.1f, 20);
                        Box(root, name, new Vector3(width, height, depth), new Vector3(x, height / 2, y), Rgb(o, "rgb", new Color(0.5f, 0.5f, 0.5f)), solid: true);
                        break;
                    }
                    case "goal":
                    {
                        GameObject goal = Shape(root, name, PrimitiveType.Cylinder, new Vector3(2.5f, 0.05f, 2.5f), new Vector3(x, 0.05f, y), new Color(0.1f, 0.8f, 0.2f));
                        TriggerBox(goal, 2f);
                        goal.AddComponent<OrvynGoal>();
                        Shape(root, name + "_pole", PrimitiveType.Cylinder, new Vector3(0.1f, 1.5f, 0.1f), new Vector3(x, 1.5f, y), Color.white, keepCollider: false, worldSpace: true);
                        Shape(root, name + "_flag", PrimitiveType.Cube, new Vector3(0.8f, 0.5f, 0.05f), new Vector3(x + 0.45f, 2.7f, y), new Color(0.1f, 0.8f, 0.2f), keepCollider: false, worldSpace: true);
                        break;
                    }
                    default:
                        throw new CommandError($"Unknown object type '{type}'. Use gate, pad, tile, coin, hazard, wall or goal.");
                }
                counts[type] = (counts.TryGetValue(type, out int c) ? c : 0) + 1;
            }

            var playerData = level.TryGetValue("player", out object p) ? p as Dictionary<string, object> : null;
            GameObject player = MakePlayer(root, playerData, palette.Count);
            AttachCamera(player);

            Undo.RegisterCreatedObjectUndo(root, "Orvyn build game");
            Selection.activeGameObject = player;
            string pieces = string.Join(", ", counts.Select(kv => $"{kv.Value} {kv.Key}{(kv.Value == 1 ? "" : "s")}"));
            return $"Built the game '{game.title}' ({mode} mode) with 1 player{(pieces == "" ? "" : ", " + pieces)}. " +
                   "Press Play in Unity (Ctrl+P) to play: WASD or arrows move, Space jumps" +
                   (game.numberKeysChangeColour ? $", number keys 1-{palette.Count} change colour" : "") + ", R restarts.";
        }

        // ---------- pieces ----------
        static GameObject MakePlayer(GameObject root, Dictionary<string, object> data, int paletteSize)
        {
            data = data ?? new Dictionary<string, object>();
            float x = Num(data, "x", 0, -500, 500), y = Num(data, "y", 0, -500, 500);
            GameObject player = GameObject.CreatePrimitive(PrimitiveType.Capsule);
            player.name = "Player";
            player.transform.SetParent(root.transform, false);
            player.transform.position = new Vector3(x, 1.1f, y);
            UnityEngine.Object.DestroyImmediate(player.GetComponent<Collider>());   // the CharacterController is its collider
            var controller = player.AddComponent<CharacterController>();
            controller.height = 2f;
            controller.radius = 0.45f;
            var body = player.AddComponent<Rigidbody>();   // kinematic: makes trigger messages reliable
            body.isKinematic = true;
            OrvynPlayer script = player.AddComponent<OrvynPlayer>();
            script.colourIndex = (int)Num(data, "colour", 0, 0, Math.Max(0, paletteSize - 1));
            return player;
        }

        static void AttachCamera(GameObject player)
        {
            Camera camera = Camera.main;
            if (camera == null)
            {
#if UNITY_2022_2_OR_NEWER
                camera = UnityEngine.Object.FindFirstObjectByType<Camera>();
#else
                camera = UnityEngine.Object.FindObjectOfType<Camera>();
#endif
            }
            if (camera == null)
            {
                var cameraObject = new GameObject("Main Camera") { tag = "MainCamera" };
                camera = cameraObject.AddComponent<Camera>();
                Undo.RegisterCreatedObjectUndo(cameraObject, "Orvyn camera");
            }
            // Unity objects must be compared with == null (the ?? operator does not see Unity's "destroyed" objects)
            OrvynCameraFollow follow = camera.GetComponent<OrvynCameraFollow>();
            if (follow == null) follow = Undo.AddComponent<OrvynCameraFollow>(camera.gameObject);
            Undo.RecordObject(follow, "Orvyn camera");
            Undo.RecordObject(camera.transform, "Orvyn camera");
            follow.target = player.transform;
            camera.transform.position = player.transform.position + follow.offset;
            camera.transform.LookAt(player.transform.position + Vector3.up);
        }

        static GameObject Box(GameObject root, string name, Vector3 size, Vector3 position, Color colour, bool solid)
        {
            GameObject box = Shape(root, name, PrimitiveType.Cube, size, position, colour);
            box.GetComponent<Collider>().isTrigger = !solid;
            return box;
        }

        static GameObject Shape(GameObject parent, string name, PrimitiveType type, Vector3 size, Vector3 position, Color colour,
                                bool keepCollider = true, bool worldSpace = true)
        {
            GameObject go = GameObject.CreatePrimitive(type);
            go.name = name;
            go.transform.SetParent(parent.transform, true);
            go.transform.localScale = type == PrimitiveType.Cylinder || type == PrimitiveType.Capsule
                ? new Vector3(size.x, size.y / 2, size.z)   // Unity's cylinder is 2 m tall at scale 1
                : size;
            if (worldSpace) go.transform.position = position; else go.transform.localPosition = position;
            if (!keepCollider) UnityEngine.Object.DestroyImmediate(go.GetComponent<Collider>());
            go.GetComponent<Renderer>().sharedMaterial = OrvynCommands.NewMaterial(colour, name);
            return go;
        }

        /// <summary>Swap a flat shape's collider for a tall invisible trigger box, so walking onto it is noticed.</summary>
        static void TriggerBox(GameObject go, float heightMetres)
        {
            UnityEngine.Object.DestroyImmediate(go.GetComponent<Collider>());
            var trigger = go.AddComponent<BoxCollider>();
            trigger.isTrigger = true;
            float scaleY = Mathf.Max(go.transform.lossyScale.y, 0.0001f);
            trigger.size = new Vector3(1, heightMetres / scaleY, 1);
            trigger.center = new Vector3(0, heightMetres / scaleY / 2, 0);
        }

        // ---------- reading the plan ----------
        static string Text(Dictionary<string, object> d, string key, string fallback) =>
            d.TryGetValue(key, out object v) && v != null ? Convert.ToString(v, CultureInfo.InvariantCulture) : fallback;

        static bool Flag(Dictionary<string, object> d, string key, bool fallback) =>
            d.TryGetValue(key, out object v) && v is bool b ? b : fallback;

        static float Num(Dictionary<string, object> d, string key, float fallback, float low, float high)
        {
            if (!d.TryGetValue(key, out object v) || v == null) return fallback;
            double number;
            try { number = Convert.ToDouble(v, CultureInfo.InvariantCulture); }
            catch (Exception) { throw new CommandError($"{key} must be a number."); }
            if (double.IsNaN(number) || number < low || number > high)
                throw new CommandError($"{key} must be between {low} and {high}.");
            return (float)number;
        }

        static List<object> List(Dictionary<string, object> d, string key) =>
            d.TryGetValue(key, out object v) && v is List<object> list ? list : new List<object>();

        static Color Rgb(Dictionary<string, object> d, string key, Color? fallback = null)
        {
            if (!d.TryGetValue(key, out object v) || !(v is List<object> rgb) || rgb.Count < 3)
                return fallback ?? new Color(0.5f, 0.5f, 0.5f);
            float Channel(object c) => Mathf.Clamp01((float)Convert.ToDouble(c, CultureInfo.InvariantCulture));
            return new Color(Channel(rgb[0]), Channel(rgb[1]), Channel(rgb[2]));
        }
    }
}
