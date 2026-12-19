// Pages: what the other sidebar entries show in the middle of the screen.
import { useEffect, useState } from "react";
import { shade } from "../scene3d.js";
import { GameCard, Swatch } from "./RightPanel.jsx";
import { fileSize, listedObjects, number, pendingDelete, plural, position, toolCall } from "../format.js";

// Load a list from the Python server, again whenever `changed` changes.
function useList(address, changed, empty) {
  const [data, setData] = useState(empty);
  useEffect(() => {
    let current = true;
    fetch(address)
      .then((reply) => reply.json())
      .then((value) => current && setData(value))
      .catch(() => {}); // server restarting: keep showing what we have
    return () => { current = false; };
  }, [address, changed]);
  return data;
}

// Colour names that set_color knows (src/scene_tools.py), with their red, green and blue from 0 to 1.
const PAINT = {
  red: [0.8, 0.05, 0.05], orange: [1, 0.4, 0], gold: [1, 0.7, 0.1], green: [0.1, 0.6, 0.1], "light blue": [0.4, 0.7, 1],
  purple: [0.45, 0.1, 0.7], wood: [0.55, 0.35, 0.17], white: [1, 1, 1], black: [0.02, 0.02, 0.02],
};

export function ObjectsPage({ scene, app, approval, blocked, actions, onSave, onSendToUnity }) {
  const objects = listedObjects(scene);
  const isPending = pendingDelete(approval);
  const [painting, setPainting] = useState(null); // name of the object whose colours are shown

  function paint(name, color) {
    actions.runAction("set_color", { name, color });
    setPainting(null);
  }

  return (
    <div className="page">
      <div className="page-head">
        <h2>Scene objects</h2>
        <button className="btn" disabled={blocked || !scene?.connected} onClick={onSave}>Save scene</button>
      </div>
      {objects.length === 0 && (
        <p className="empty">{scene?.connected ? "The scene is empty. Ask Orvyn to build something." : "Blender or Unity is not connected."}</p>
      )}
      {objects.map((obj) => (
        <div key={obj.name} className={`card row ${isPending(obj) ? "pending" : ""}`}>
          <Swatch color={obj.color} />
          <div className="grow">
            <strong>{obj.name}</strong> <span className="muted">{obj.kind}</span>
            <div className="muted small">
              at <code>{position(obj)}</code>
              {Math.max(...obj.size) > 0 && <> · size <code>{obj.size.map(number).join(" × ")}</code> m</>}
            </div>
            {painting === obj.name && (
              <div className="paint">
                {Object.entries(PAINT).map(([color, rgb]) => (
                  <button key={color} title={color} aria-label={color} disabled={blocked} style={{ background: shade(rgb, 1) }} onClick={() => paint(obj.name, color)} />
                ))}
              </div>
            )}
          </div>
          <button className="btn small" disabled={blocked} onClick={() => setPainting(painting === obj.name ? null : obj.name)}>Colour</button>
          {app === "blender" && <button className="btn small" disabled={blocked} onClick={() => onSendToUnity(obj.name)}>To Unity</button>}
          <button className="btn small danger" disabled={blocked} onClick={() => actions.runAction("delete_object", { name: obj.name })}>Delete</button>
        </div>
      ))}
    </div>
  );
}

const MODES = [
  { id: "gates", icon: "🎮", name: "Colour gates", text: "Change colour to pass each gate and reach the goal." },
  { id: "match", icon: "🧩", name: "Match the colour", text: "Stand on the shown colour before time runs out." },
  { id: "collect", icon: "🪙", name: "Collect", text: "Collect the coins and avoid the hazards." },
];

export function GamePage({ scene, app, blocked, actions, onBuild, onChat }) {
  const [mode, setMode] = useState(MODES[0]);
  const [idea, setIdea] = useState("");

  function make(event) {
    event.preventDefault();
    actions.ask(`Make a "${mode.name}" game in ${mode.id} mode.${idea.trim() ? ` Idea: ${idea.trim()}` : ""}`, { app: "unity" });
    onChat();
  }

  return (
    <div className="page">
      <div className="page-head"><h2>Game builder</h2></div>
      <form className="card form" onSubmit={make}>
        <div className="modes">
          {MODES.map((option) => (
            <button type="button" key={option.id} className={`mode ${mode === option ? "active" : ""}`} aria-pressed={mode === option} onClick={() => setMode(option)}>
              <strong>{option.icon} {option.name}</strong>
              <span>{option.text}</span>
            </button>
          ))}
        </div>
        <label>
          Your idea (optional)
          <textarea rows={3} maxLength={1500} value={idea} onChange={(event) => setIdea(event.target.value)}
            placeholder="For example: a snowy bridge with five gates and two sliding ice blocks" />
        </label>
        <div className="buttons">
          <button className="btn primary" disabled={blocked}>Make the game</button>
          <button type="button" className="btn" disabled={blocked || app !== "unity" || !scene?.connected} onClick={onBuild}>Build .exe</button>
          {app !== "unity" && <span className="hint">This switches Orvyn to Unity and starts a new chat.</span>}
        </div>
      </form>
      <GameCard game={scene?.game} blocked={blocked} actions={actions} title="Current game" />
    </div>
  );
}

const FOLDERS = [
  ["exports", "Exported models", "Use “Export model” to save a model for Unity or other 3D programs."],
  ["games", "Built games", "Build a game as a Windows .exe and it appears here."],
  ["scenes", "Saved scenes", "Use “Save scene” on the Scene objects page."],
];

export function FilesPage({ changed, blocked, actions }) {
  const files = useList("./api/files", changed, {});
  return (
    <div className="page">
      <div className="page-head"><h2>Exports &amp; builds</h2></div>
      {FOLDERS.map(([kind, name, help]) => (
        <section key={kind} className="card">
          <div className="section-head">
            <div className="label">{name}</div>
            <button className="btn small" onClick={() => actions.openFolder(kind)}>Open folder</button>
          </div>
          {(files[kind] ?? []).map((file) => (
            <div key={file.name} className="file">
              <span className="grow">{file.name}</span>
              <span className="muted small">
                {fileSize(file.size)} · {new Date(file.modified * 1000).toLocaleString([], { dateStyle: "medium", timeStyle: "short" })}
              </span>
              {kind === "games" && (
                <button className="btn small primary" disabled={blocked} onClick={() => actions.runAction("play_game", { name: file.name })}>{"▶\uFE0E Play"}</button>
              )}
            </div>
          ))}
          {!files[kind]?.length && <p className="empty">{help}</p>}
        </section>
      ))}
    </div>
  );
}

export function ActivityPage({ changed }) {
  const rows = useList("./api/activity", changed, []);
  return (
    <div className="page">
      <div className="page-head"><h2>Activity log</h2><span className="muted">{plural(rows.length, "tool call")}</span></div>
      {rows.length === 0 && <p className="empty">Every tool Orvyn uses is listed here.</p>}
      {rows.map((row) => (
        <details key={`${row.ts}-${row.name}`} className={`card log ${row.state}`}>
          <summary>
            <span className="icon">{row.state === "ok" ? "✓" : "✕"}</span>
            <code className="call">{toolCall(row.name, row.args, 60)}</code>
            <span className="muted small push">
              {row.app === "unity" ? "Unity" : "Blender"} · {new Date(row.ts * 1000).toLocaleString([], { dateStyle: "short", timeStyle: "medium" })}
              {row.elapsed != null && ` · ${row.elapsed.toFixed(1)}s`}
            </span>
          </summary>
          <pre>{row.result || "No result was received."}</pre>
        </details>
      ))}
    </div>
  );
}
