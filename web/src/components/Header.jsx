// Header: logo, the Blender / Unity switch, the connection and model pills, and the main buttons.
import { plural } from "../format.js";

function connectionText(status, connected, scene) {
  if (!connected) return ["off", "Orvyn server offline"];
  if (!status || !scene) return ["wait", "Checking the connection…"];
  const version = status.app === "blender" ? scene.version.split(".").slice(0, 2).join(".") : scene.version;
  if (!scene.connected) return ["off", `${status.app_name} offline · port ${scene.port}`];
  return ["on", `${status.app_name}${version ? ` ${version}` : ""} connected · port ${scene.port}`];
}

export default function Header({ status, connected, scene, busy, actions, onExport, onSendToUnity }) {
  const app = status?.app ?? "blender";
  const [light, text] = connectionText(status, connected, scene);
  const blocked = !connected || busy;
  const help = app === "unity" ? "Open Unity with the project that has the Orvyn Bridge" : "Open Blender and enable the Orvyn Bridge add-on";

  return (
    <header className="topbar">
      <div className="brand">
        <img src="./orvyn.svg" alt="" className="logo" />
        <div>
          <h1>Orvyn Studio</h1>
          <p>Talk to build 3D scenes and games</p>
        </div>
      </div>

      <div className="switch" role="group" aria-label="3D app">
        {[["blender", "◆ Blender"], ["unity", "▲ Unity"]].map(([name, label]) => (
          <button key={name} className={app === name ? "active" : ""} aria-pressed={app === name} disabled={blocked}
            onClick={() => app !== name && actions.setApp(name)}>
            {label}
          </button>
        ))}
      </div>

      <span className="pill" title={light === "off" ? help : undefined}>
        <span className={`dot ${light}`} /> {text}
      </span>
      {status && (
        <span className="pill model">
          {status.model} · Prompt {status.prompt} · {plural(status.tools.length, "tool")}
        </span>
      )}

      <div className="topbar-right">
        <button className="pill toggle" aria-pressed={Boolean(status?.voice_replies)} disabled={!connected}
          onClick={() => actions.setVoiceReplies(!status?.voice_replies)}>
          {status?.voice_replies ? "🔊 Voice replies on" : "🔇 Voice replies off"}
        </button>
        <button className="btn" disabled={blocked} onClick={() => actions.runAction("clear_scene")}>Clear scene</button>
        {app === "blender" && <button className="btn" disabled={blocked || !scene?.connected} onClick={onSendToUnity}>Send to Unity</button>}
        <button className="btn primary" disabled={blocked} onClick={onExport}>{app === "unity" ? "Build .exe" : "Export model"}</button>
      </div>
    </header>
  );
}
