// Preview: the live scene as an SVG drawing. Positions and sizes come from Blender or Unity every two seconds.
import { useEffect, useMemo, useState } from "react";
import { buildScene, shade, VIEWS } from "../scene3d.js";
import { listedObjects, pendingDelete, plural } from "../format.js";

const WIDTH = 436;
const HEIGHT = 329;
const TABS = [["live", "Live preview"], ["top", "Top"], ["front", "Front"]];

// The little axis cross, with the letters and colours each app uses.
function Axes({ view, app }) {
  const [red, green, blue] = ["#f2777a", "#7ee08a", "#6aa8ff"];
  const axes = app === "unity"
    ? [["X", red, [1, 0, 0]], ["Z", blue, [0, 1, 0]], ["Y", green, [0, 0, 1]]]
    : [["X", red, [1, 0, 0]], ["Y", green, [0, 1, 0]], ["Z", blue, [0, 0, 1]]];
  return (
    <g transform="translate(37 299)" strokeWidth="1.8" strokeLinecap="round">
      {axes.map(([name, color, direction]) => {
        const [x, y] = VIEWS[view].project(direction);
        const length = Math.hypot(x, y);
        if (length < 0.01) return null; // this axis points straight at you
        const [ex, ey] = [(x / length) * 24, (y / length) * 24];
        return (
          <g key={name}>
            <line x2={ex} y2={ey} stroke={color} />
            <text x={ex * 1.35} y={ey * 1.35 + 3} fill={color} fontSize="8" textAnchor="middle">{name}</text>
          </g>
        );
      })}
    </g>
  );
}

function Drawing({ objects, view, isPending }) {
  const { parts, grid, edge, screen } = useMemo(() => buildScene(objects, view), [objects, view]);
  const [[x0, x1], [y0, y1]] = screen;
  const scale = Math.min((WIDTH - 72) / (x1 - x0 || 1), (HEIGHT - 110) / (y1 - y0 || 1), 120);
  const dx = WIDTH / 2 - ((x0 + x1) / 2) * scale;
  const dy = HEIGHT / 2 + 12 - ((y0 + y1) / 2) * scale;
  const at = ([x, y]) => [x * scale + dx, y * scale + dy];
  const points = (list) => list.map((p) => at(p).map((v) => v.toFixed(1)).join(",")).join(" ");

  function drawPart(part, i) {
    const doomed = isPending(part.obj);
    if (part.ball) {
      const [cx, cy] = at(part.ball.at);
      return <ellipse key={i} cx={cx} cy={cy} rx={part.ball.rx * scale} ry={part.ball.ry * scale} fill={shade(part.obj.color, 0.9)}
        stroke={doomed ? "#ff4d7d" : "none"} strokeWidth="1.8" />;
    }
    const [[left, right], [top, bottom]] = part.screen;
    const [gx, gy] = at([(left + right) / 2, (top + bottom) / 2]);
    const isShade = part.obj.shape === "lamp" && part.space[2][1] >= part.obj.top - 0.001; // the part that gives light
    return (
      <g key={i} opacity={/_walls$/.test(part.obj.name) ? 0.8 : 1}>
        {isShade && <ellipse className="glow" cx={gx} cy={gy} rx={Math.max(26, (right - left) * scale * 2)} ry={Math.max(17, (right - left) * scale * 1.3)} />}
        {part.faces.map((face, j) => {
          const fill = shade(part.obj.color, face.light);
          return <polygon key={j} points={points(face.points)} fill={fill} stroke={doomed ? "#ff4d7d" : fill} strokeWidth={doomed ? 1.8 : 0.4} strokeLinejoin="round" />;
        })}
      </g>
    );
  }

  const pending = parts.filter((part) => isPending(part.obj));
  const pendingNames = [...new Set(pending.map((part) => part.obj.parent || part.obj.name))];
  function drawLabel(name) {
    const own = pending.filter((part) => (part.obj.parent || part.obj.name) === name);
    const [x] = at([(Math.min(...own.map((p) => p.screen[0][0])) + Math.max(...own.map((p) => p.screen[0][1]))) / 2, 0]);
    const [, y] = at([0, Math.min(...own.map((p) => p.screen[1][0]))]);
    return <text key={name} className="pending-label" x={Math.min(WIDTH - 80, Math.max(80, x))} y={y - 11}>{name} · pending delete</text>;
  }

  return (
    <>
      <g className="grid">
        {view !== "front" && grid.map(([a, b], i) => {
          const [[ax, ay], [bx, by]] = [at(a), at(b)];
          return <line key={i} x1={ax} y1={ay} x2={bx} y2={by} />;
        })}
        <polygon className="grid-edge" points={points(edge)} />
      </g>
      {parts.map(drawPart)}
      {pendingNames.length > 3
        ? <text className="pending-label" x={WIDTH / 2} y="62">{plural(pendingNames.length, "object")} · pending delete</text>
        : pendingNames.map(drawLabel)}
    </>
  );
}

function Synced({ at, live }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, []);
  if (!live) return <span className="synced off"><span className="dot off" /> not connected</span>;
  return <span className="synced"><span className="dot on" /> synced {Math.max(0, Math.round((now - at) / 1000))}s ago</span>;
}

export default function Preview({ scene, sceneAt, app, approval }) {
  const [view, setView] = useState("live");
  const live = Boolean(scene?.connected);
  const objects = scene?.objects ?? [];
  const count = plural(listedObjects(scene).length, "object");
  return (
    <section className="viewport" aria-label="Live preview">
      <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role="img" aria-label={`The scene with ${count}`}>
        <Drawing objects={objects} view={view} isPending={pendingDelete(approval)} />
        <Axes view={view} app={app} />
      </svg>
      <div className="tabs">
        {TABS.map(([id, name]) => (
          <button key={id} className={view === id ? "active" : ""} aria-pressed={view === id} onClick={() => setView(id)}>{name}</button>
        ))}
      </div>
      <Synced at={sceneAt} live={live} />
      {scene && !live && (
        <p className="viewport-note">
          {app === "unity" ? "Open your Unity project with the Orvyn Bridge to see the scene." : "Open Blender and turn on the Orvyn Bridge to see the scene."}
        </p>
      )}
      <span className="viewport-info">{count} · {app === "unity" ? "Y-up" : "Z-up"} · metres</span>
    </section>
  );
}
