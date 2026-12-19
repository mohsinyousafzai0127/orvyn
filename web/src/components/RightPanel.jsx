// RightPanel: live preview, the object list and the Unity game card.
import Preview from "./Preview.jsx";
import { shade } from "../scene3d.js";
import { listedObjects, pendingDelete, plural, position } from "../format.js";

export function Swatch({ color }) {
  return <span className="swatch" style={{ background: shade(color, 1), color: shade(color, 1) }} />;
}

function ObjectList({ scene, approval }) {
  const objects = listedObjects(scene);
  const isPending = pendingDelete(approval);
  return (
    <section className="card">
      <div className="label">Scene objects ({objects.length})</div>
      <ul className="object-list">
        {objects.map((obj) => (
          <li key={obj.name} className={isPending(obj) ? "pending" : ""}>
            <Swatch color={obj.color} />
            <span className="object-name">{obj.name}</span>
            {isPending(obj) && <span className="badge small">delete?</span>}
            <code>{position(obj)}</code>
          </li>
        ))}
      </ul>
      {objects.length === 0 && <p className="empty">{scene?.connected ? "The scene is empty." : "Nothing to show yet."}</p>}
    </section>
  );
}

// Unity does not report a percentage, so the .exe stage is estimated from the usual 1 to 3 minutes.
function progress(game) {
  if (game.exe === "done") return 100;
  if (game.exe === "building") return Math.round(45 + 50 * (1 - Math.exp(-(game.seconds ?? 0) / 70)));
  return game.scene ? 45 : game.spec ? 20 : 0;
}

export function GameCard({ game, blocked, actions, title = "Next: Unity game build" }) {
  const made = Boolean(game?.title);
  const counts = Object.entries(game?.counts ?? {}).map(([kind, count]) => plural(count, kind)).join(", ");
  const percent = made ? progress(game) : 0;
  const exe = { done: " ✓", building: "…", failed: " ✕" }[game?.exe] ?? "";
  return (
    <section className="card game">
      <div className="label">{title}</div>
      {made ? (
        <>
          <p className="game-title">
            <strong>{game.title}</strong>
            {game.mode && <> · mode <code className="call">{game.mode}</code></>}
            {counts && <> · {counts}</>}
          </p>
          <div className="bar" role="progressbar" aria-label="Game build" aria-valuenow={percent} aria-valuemin="0" aria-valuemax="100">
            <i style={{ width: `${percent}%` }} />
          </div>
          <div className="stages">
            <span>Level spec{game.spec ? " ✓" : "…"} · Scene build{game.scene ? " ✓" : "…"} · Windows .exe{exe}</span>
            <span title={game.exe === "building" ? "Estimated from the build time so far" : undefined}>{percent}%</span>
          </div>
          {game.error && <p className="step-error">{game.error}</p>}
        </>
      ) : (
        <p className="empty">{game?.play ? <>Last built game: <strong>{game.play}</strong></> : "No game yet. Try a game chip on the left or the Game builder."}</p>
      )}
      <div className="buttons">
        <button className="btn" disabled={blocked} onClick={actions.openUnity}>Open in Unity</button>
        <button className="btn primary" disabled={blocked || !game?.play} title={game?.play ? `Play ${game.play}` : "Build a game first"}
          onClick={() => actions.runAction("play_game", { name: game.play })}>{"▶\uFE0E Play game"}</button>
      </div>
    </section>
  );
}

export default function RightPanel({ scene, sceneAt, app, approval, blocked, actions }) {
  return (
    <aside className="right">
      <Preview scene={scene} sceneAt={sceneAt} app={app} approval={approval} />
      <ObjectList scene={scene} approval={approval} />
      <GameCard game={scene?.game} blocked={blocked} actions={actions} />
    </aside>
  );
}
