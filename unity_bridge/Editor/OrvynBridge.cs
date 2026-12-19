// Orvyn Bridge for Unity: lets Orvyn build scenes in the Unity Editor, like the Blender add-on.
//
// How it works, in three parts (the same design as blender_addon/orvyn_bridge.py):
//   1. A background thread listens on 127.0.0.1:9877 (this computer only). Each connection
//      sends ONE line of JSON, for example {"command": "add_object", "args": {"kind": "cube", "name": "box"}}
//   2. That thread never touches Unity objects. It puts the request in a queue and waits.
//   3. EditorApplication.update runs on Unity's MAIN thread. It takes requests from the queue,
//      runs them (OrvynCommands.Run) and hands the answer back. Unity's API only works on the
//      main thread, which is why the queue exists.
// The bridge starts by itself when Unity loads this script. Use the Orvyn menu to stop or start it.
using System;
using System.Collections.Concurrent;
using System.Collections.Generic;
using System.Net;
using System.Net.Sockets;
using System.Text;
using System.Threading;
using UnityEditor;
using UnityEngine;

namespace Orvyn
{
    [InitializeOnLoad]
    public static class OrvynBridge
    {
        public const int Port = 9877;
        const int ReplyTimeoutMs = 15000;       // Orvyn itself waits 20 s
        const int ModelTimeoutMs = 120000;      // importing a big model takes longer
        const int MaxRequestBytes = 1000000;
        const string AutoStartKey = "OrvynBridge.AutoStart";

        class Job
        {
            public string Line;
            public string Reply;
            public readonly ManualResetEventSlim Done = new ManualResetEventSlim(false);
        }

        static readonly ConcurrentQueue<Job> Jobs = new ConcurrentQueue<Job>();
        static TcpListener listener;
        static Thread serverThread;
        static volatile bool running;

        public static bool IsRunning => running;

        static OrvynBridge()
        {
            EditorApplication.update += ProcessJobs;
            AssemblyReloadEvents.beforeAssemblyReload += Stop;   // scripts recompiled: free the port
            EditorApplication.quitting += Stop;
            if (EditorPrefs.GetBool(AutoStartKey, true))
                Start();
        }

        [MenuItem("Orvyn/Start Bridge")]
        static void StartFromMenu()
        {
            EditorPrefs.SetBool(AutoStartKey, true);
            Start();
        }

        [MenuItem("Orvyn/Start Bridge", true)]
        static bool CanStart() => !running;

        [MenuItem("Orvyn/Stop Bridge")]
        static void StopFromMenu()
        {
            EditorPrefs.SetBool(AutoStartKey, false);
            Stop();
        }

        [MenuItem("Orvyn/Stop Bridge", true)]
        static bool CanStop() => running;

        public static void Start()
        {
            if (running) return;
            try
            {
                listener = new TcpListener(IPAddress.Loopback, Port);   // 127.0.0.1 only
                listener.Start();
            }
            catch (SocketException e)
            {
                listener = null;
                Debug.LogError($"Orvyn Bridge could not listen on port {Port}: {e.Message}");
                return;
            }
            running = true;
            serverThread = new Thread(Serve) { IsBackground = true, Name = "Orvyn Bridge" };
            serverThread.Start();
            Debug.Log($"Orvyn Bridge listening on 127.0.0.1:{Port}");
        }

        public static void Stop()
        {
            if (!running) return;
            running = false;
            try { listener?.Stop(); } catch (SocketException) { }
            listener = null;
            Debug.Log("Orvyn Bridge stopped.");
        }

        // ---------- the socket thread (no Unity objects here) ----------
        static void Serve()
        {
            while (running)
            {
                TcpClient client;
                try
                {
                    client = listener.AcceptTcpClient();
                }
                catch (Exception)
                {
                    break;   // Stop() closed the listener
                }
                try
                {
                    Handle(client);
                }
                catch (Exception e)
                {
                    Debug.LogWarning($"Orvyn Bridge: a connection failed ({e.GetType().Name}).");
                }
                finally
                {
                    client.Close();
                }
            }
        }

        static void Handle(TcpClient client)
        {
            client.ReceiveTimeout = 5000;
            client.SendTimeout = 5000;
            NetworkStream stream = client.GetStream();
            string line = ReadLine(stream);
            string reply;
            if (string.IsNullOrWhiteSpace(line))
            {
                reply = OrvynCommands.Fail("The request was empty.");
            }
            else if (CommandOf(line) == "build_status")
            {
                // answered right here: during a build Unity's main thread is frozen
                reply = OrvynMiniJson.Serialize(new Dictionary<string, object> { { "ok", true }, { "result", OrvynExeBuilder.Status() } });
            }
            else
            {
                var job = new Job { Line = line };
                Jobs.Enqueue(job);
                reply = job.Done.Wait(CommandOf(line) == "place_model" ? ModelTimeoutMs : ReplyTimeoutMs)
                    ? job.Reply
                    : OrvynCommands.Fail("Unity did not answer in time. Is a dialog open, or is Unity busy compiling?");
            }
            byte[] bytes = Encoding.UTF8.GetBytes(reply + "\n");
            stream.Write(bytes, 0, bytes.Length);
        }

        static string CommandOf(string line)
        {
            try
            {
                return OrvynMiniJson.Parse(line) is Dictionary<string, object> request
                       && request.TryGetValue("command", out object command) ? command as string : null;
            }
            catch (Exception)
            {
                return null;
            }
        }

        static string ReadLine(NetworkStream stream)
        {
            var data = new List<byte>();
            var buffer = new byte[4096];
            while (data.Count < MaxRequestBytes)
            {
                int read = stream.Read(buffer, 0, buffer.Length);
                if (read <= 0) break;
                for (int k = 0; k < read; k++)
                {
                    if (buffer[k] == (byte)'\n')
                        return Encoding.UTF8.GetString(data.ToArray());
                    data.Add(buffer[k]);
                }
            }
            return Encoding.UTF8.GetString(data.ToArray());
        }

        // ---------- the main thread ----------
        static void ProcessJobs()
        {
            while (Jobs.TryDequeue(out Job job))
            {
                job.Reply = OrvynCommands.Run(job.Line);
                job.Done.Set();
            }
        }
    }
}
