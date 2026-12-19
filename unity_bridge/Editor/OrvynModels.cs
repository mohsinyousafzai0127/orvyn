// Orvyn Bridge for Unity: place_model puts a model from Blender into the game as the player or an obstacle.
//
// Blender has already written the .fbx file. Here it is copied into Assets/Orvyn/Models, imported, scaled to fit
// and connected to the Game Kit, so the game works exactly as before, only with the user's own model.
//
// Directions: an .fbx from Blender arrives in Unity turned around (Blender x, y -> Unity -x, -z).
// An obstacle is turned back by 180 degrees. A player must look along +z, the way it walks.
using System;
using System.IO;
using System.Linq;
using Orvyn.GameKit;
using UnityEditor;
using UnityEngine;

namespace Orvyn
{
    public static class OrvynModels
    {
        const string Folder = "Assets/Orvyn/Models";
        const long MaxBytes = 300L * 1024 * 1024;
        const string PlayerModel = "PlayerModel", PlayerRing = "PlayerColour";

        /// <summary>Where and how to place the model. Size is the space it must fit in: width, height, depth.</summary>
        public class Options
        {
            public string Path, Name, Role;
            public float X, Y, Turn, Move, MinSize;
            public Vector3 Size;
            public bool Dangerous, Overwrite;
        }

        public static object Place(Options o)
        {
            if (o.Role != "player" && o.Role != "obstacle") throw new CommandError("role must be player or obstacle.");
            if (o.Name.Any(ch => !(char.IsLetterOrDigit(ch) || ch == '_' || ch == '-')))
                throw new CommandError("Use a simple model name with letters, numbers, - or _.");
            if (!o.Path.EndsWith(".fbx", StringComparison.OrdinalIgnoreCase) || !Path.IsPathRooted(o.Path) || !File.Exists(o.Path))
                throw new CommandError("The model file was not found. It must be an .fbx file.");
            if (new FileInfo(o.Path).Length > MaxBytes) throw new CommandError("The model file is too big (over 300 MB).");
            GameObject game = GameObject.Find(OrvynGameBuilder.RootName);
            if (game == null) throw new CommandError("NOGAME: There is no Orvyn game in the open scene. Build one with make_game first.");
            OrvynPlayer player = game.GetComponentInChildren<OrvynPlayer>(true);
            if (o.Role == "player" && player == null) throw new CommandError("The game in this scene has no player. Build the game again.");
            string asset = $"{Folder}/{o.Name}.fbx";
            if (File.Exists(asset) && !o.Overwrite) throw new CommandError($"EXISTS: {asset} already exists.");

            GameObject prefab = Import(o.Path, asset, o.Name);
            return o.Role == "player" ? PlacePlayer(o, prefab, player) : PlaceObstacle(o, prefab, game);
        }

        static GameObject Import(string source, string asset, string name)
        {
            Directory.CreateDirectory(Folder);
            File.Copy(source, asset, true);
            AssetDatabase.ImportAsset(asset, ImportAssetOptions.ForceSynchronousImport | ImportAssetOptions.ForceUpdate);
            if (AssetImporter.GetAtPath(asset) is ModelImporter importer)
            {
                importer.importCameras = false;
                importer.importLights = false;
                importer.importAnimation = false;
                try
                {
                    importer.ExtractTextures($"{Folder}/{name}_textures");   // pictures packed inside the .fbx
                    AssetDatabase.Refresh(ImportAssetOptions.ForceSynchronousImport);
                }
                catch (Exception e)
                {
                    Debug.LogWarning($"Orvyn: the textures of {name} could not be unpacked ({e.Message}).");
                }
                importer.SaveAndReimport();
            }
            GameObject prefab = AssetDatabase.LoadAssetAtPath<GameObject>(asset);
            if (prefab == null) throw new CommandError("Unity could not import the model. See Unity's Console.");
            return prefab;
        }

        static object PlacePlayer(Options o, GameObject prefab, OrvynPlayer player)
        {
            // people look at the viewer in Blender, which is already +z here; cars and animals are long and point to x
            GameObject holder = Holder(PlayerModel, prefab, o, size => size.x > size.z * 1.3f && size.x > size.y ? 90f : 0f);
            foreach (string old in new[] { PlayerModel, PlayerRing })
            {
                Transform before = player.transform.Find(old);
                if (before != null) Undo.DestroyObjectImmediate(before.gameObject);
            }
            var controller = player.GetComponent<CharacterController>();
            float feet = controller.center.y - controller.height / 2;
            Attach(holder, player.transform, new Vector3(0, feet, 0));
            Undo.RegisterCreatedObjectUndo(holder, "Orvyn player model");

            // the player's game colour (for colour gates) moves from the capsule to a disc under the model
            GameObject ring = GameObject.CreatePrimitive(PrimitiveType.Cylinder);
            ring.name = PlayerRing;
            UnityEngine.Object.DestroyImmediate(ring.GetComponent<Collider>());
            ring.transform.localScale = new Vector3(1.5f, 0.02f, 1.5f);
            Attach(ring, player.transform, new Vector3(0, feet, 0));
            OrvynGameManager game = player.GetComponentInParent<OrvynGameManager>();
            Color colour = game != null && player.colourIndex < game.palette.Length ? game.palette[player.colourIndex] : Color.white;
            ring.GetComponent<Renderer>().sharedMaterial = OrvynCommands.NewMaterial(colour, PlayerRing);
            Undo.RegisterCreatedObjectUndo(ring, "Orvyn player colour");

            Renderer capsule = player.GetComponent<Renderer>();
            if (capsule != null)
            {
                Undo.RecordObject(capsule, "Orvyn player model");
                capsule.enabled = false;
            }
            Undo.RecordObject(player, "Orvyn player model");
            player.colourTarget = ring.GetComponent<Renderer>();
            EditorUtility.SetDirty(player);
            Selection.activeGameObject = player.gameObject;
            return $"'{o.Name}' is now the player of the Unity game.";
        }

        static object PlaceObstacle(Options o, GameObject prefab, GameObject game)
        {
            string name = "obstacle_" + o.Name;
            for (int n = 2; game.transform.Find(name) != null; n++) name = $"obstacle_{o.Name}_{n}";
            GameObject holder = Holder(name, prefab, o, size => 180f);
            Bounds bounds = BoundsOf(holder);          // the holder still stands at the origin here
            var box = holder.AddComponent<BoxCollider>();
            box.center = bounds.center;
            box.size = o.Dangerous ? bounds.size * 0.92f : bounds.size;   // a little forgiving when it costs a life
            box.isTrigger = o.Dangerous;
            if (o.Dangerous || o.Move > 0) holder.AddComponent<OrvynHazard>().moveDistance = o.Move;
            Attach(holder, game.transform, new Vector3(o.X, 0, o.Y));
            Undo.RegisterCreatedObjectUndo(holder, "Orvyn obstacle");
            Selection.activeGameObject = holder;
            string place = FormattableString.Invariant($"{name} at x={o.X:0.#}, y={o.Y:0.#}");
            return $"'{o.Name}' is now an obstacle in the Unity game ({place}). " +
                   (o.Dangerous ? "Touching it costs a life." : "It is solid and blocks the way.");
        }

        /// <summary>An empty object at the origin with the model inside: scaled to fit, standing on y = 0, centred.</summary>
        static GameObject Holder(string name, GameObject prefab, Options o, Func<Vector3, float> yaw)
        {
            var holder = new GameObject(name);
            var model = (GameObject)PrefabUtility.InstantiatePrefab(prefab);
            model.transform.SetParent(holder.transform, false);
            Vector3 size = BoundsOf(holder).size;
            float biggest = Mathf.Max(size.x, size.y, size.z);
            if (biggest < 0.0001f)
            {
                UnityEngine.Object.DestroyImmediate(holder);
                throw new CommandError("The model has nothing visible in it.");
            }
            // Orvyn turns counter-clockwise seen from above, Unity clockwise: hence the minus
            model.transform.rotation = Quaternion.Euler(0, yaw(size) - o.Turn, 0) * model.transform.rotation;
            size = BoundsOf(holder).size;
            float fit = Mathf.Min(o.Size.x / Mathf.Max(size.x, 0.0001f), o.Size.y / Mathf.Max(size.y, 0.0001f), o.Size.z / Mathf.Max(size.z, 0.0001f));
            if (fit > 1) fit = Mathf.Clamp(o.MinSize / biggest, 1, fit);   // small models grow, but only up to MinSize
            model.transform.localScale *= fit;
            Bounds bounds = BoundsOf(holder);
            model.transform.position -= new Vector3(bounds.center.x, bounds.min.y, bounds.center.z);
            return holder;
        }

        static void Attach(GameObject child, Transform parent, Vector3 localPosition)
        {
            child.transform.SetParent(parent, false);
            child.transform.localPosition = localPosition;
        }

        static Bounds BoundsOf(GameObject go)
        {
            Renderer[] renderers = go.GetComponentsInChildren<Renderer>();
            if (renderers.Length == 0) return new Bounds(go.transform.position, Vector3.zero);
            Bounds bounds = renderers[0].bounds;
            foreach (Renderer r in renderers.Skip(1)) bounds.Encapsulate(r.bounds);
            return bounds;
        }
    }
}
