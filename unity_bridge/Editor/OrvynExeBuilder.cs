// Orvyn Bridge for Unity: build the current game as a Windows .exe that runs without Unity.
//
// A build takes minutes and freezes the Editor's main thread while it runs, so it works in two steps:
//   build_exe    - checks everything, then starts the build a moment later and answers at once
//   build_status - answered by the socket thread itself (not the frozen main thread), so Orvyn can
//                  keep asking "are you done?" while Unity is busy
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using UnityEditor;
using UnityEditor.Build.Reporting;
using UnityEditor.SceneManagement;
using UnityEngine;
using UnityEngine.SceneManagement;

namespace Orvyn
{
    public static class OrvynExeBuilder
    {
        const string BuildScenesFolder = "Assets/Scenes";

        // Read by the socket thread, written by the main thread: plain fields behind a lock.
        static readonly object Gate = new object();
        static string state = "idle";        // idle, building, done, failed
        static string message = "No build has been started.";
        static string exePath = "";
        static DateTime startedUtc;

        public static Dictionary<string, object> Status()
        {
            lock (Gate)
            {
                double seconds = state == "building" ? (DateTime.UtcNow - startedUtc).TotalSeconds : 0;
                return new Dictionary<string, object>
                {
                    { "state", state }, { "message", message }, { "path", exePath }, { "seconds", Math.Round(seconds) },
                };
            }
        }

        static void Set(string newState, string newMessage)
        {
            lock (Gate)
            {
                state = newState;
                message = newMessage;
            }
        }

        public static object StartBuild(string path, string title)
        {
            path = (path ?? "").Trim();
            if (!path.EndsWith(".exe", StringComparison.OrdinalIgnoreCase) || !Path.IsPathRooted(path) || path.Length > 240)
                throw new CommandError("The game must be built as a .exe with a full path.");
            lock (Gate)
            {
                if (state == "building") throw new CommandError("A build is already running. Wait for it to finish.");
            }
            if (!BuildPipeline.IsBuildTargetSupported(BuildTargetGroup.Standalone, BuildTarget.StandaloneWindows64))
                throw new CommandError("Unity cannot build Windows games yet. In Unity Hub: Installs > 6000.0.85f2 > " +
                                       "Add modules > Windows Build Support (Mono), then restart Unity.");
            if (GameObject.Find(OrvynGameBuilder.RootName) == null)
                throw new CommandError("There is no game in the scene. Build one with make_game first.");

            // The build needs the scene saved as a file. A scene of the user's own is saved as a COPY and stays untouched.
            // A new scene, or one Orvyn saved before, is saved itself: otherwise Unity stops to ask about unsaved changes.
            string safeName = new string(Path.GetFileNameWithoutExtension(path).Where(ch => char.IsLetterOrDigit(ch) || ch == '_' || ch == '-').ToArray());
            if (safeName == "") safeName = "OrvynGame";
            Directory.CreateDirectory(BuildScenesFolder);
            string scenePath = $"{BuildScenesFolder}/Build_{safeName}.unity";
            Scene open = SceneManager.GetActiveScene();
            bool usersOwn = open.path != "" && !open.path.StartsWith($"{BuildScenesFolder}/Build_");
            if (!EditorSceneManager.SaveScene(open, scenePath, usersOwn))
                throw new CommandError("Unity could not save the game scene for the build.");
            AssetDatabase.Refresh();

            lock (Gate)
            {
                state = "building";
                message = "Building... (Unity is busy and may not respond until it is done)";
                exePath = path;
                startedUtc = DateTime.UtcNow;
            }
            string productName = string.IsNullOrWhiteSpace(title) ? safeName : title.Trim();
            // Build in the next update, after this reply is sent. (delayCall would wait until the user clicks on Unity.)
            EditorApplication.CallbackFunction next = null;
            next = () =>
            {
                EditorApplication.update -= next;
                RunBuild(scenePath, path, productName);
            };
            EditorApplication.update += next;
            return "Build started. Ask build_status until it says done.";
        }

        static void RunBuild(string scenePath, string path, string productName)
        {
            try
            {
                Directory.CreateDirectory(Path.GetDirectoryName(path));
                PlayerSettings.productName = productName;
                PlayerSettings.fullScreenMode = FullScreenMode.Windowed;   // a normal window, easy to close
                PlayerSettings.defaultScreenWidth = 1280;
                PlayerSettings.defaultScreenHeight = 720;
                PlayerSettings.resizableWindow = true;
                PlayerSettings.runInBackground = true;
                var options = new BuildPlayerOptions
                {
                    scenes = new[] { scenePath },
                    locationPathName = path,
                    target = BuildTarget.StandaloneWindows64,
                    options = BuildOptions.None,
                };
                // Unity's light update can mark the scene as changed again, so save Orvyn's own scene right before building.
                Scene open = SceneManager.GetActiveScene();
                if (open.path == scenePath)
                    EditorSceneManager.SaveScene(open);
                BuildReport report = BuildPipeline.BuildPlayer(options);
                BuildSummary summary = report.summary;
                if (summary.result == BuildResult.Succeeded)
                    Set("done", $"Built {path} ({summary.totalSize / (1024 * 1024)} MB) in {Math.Round(summary.totalTime.TotalSeconds)} s.");
                else
                    Set("failed", $"The build {summary.result.ToString().ToLowerInvariant()} with {summary.totalErrors} errors. See Unity's Console.");
            }
            catch (Exception e)
            {
                Debug.LogException(e);
                Set("failed", $"The build failed ({e.GetType().Name}: {e.Message}).");
            }
        }
    }
}
