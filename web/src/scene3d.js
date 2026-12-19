// scene3d: turns the object list from Blender/Unity into flat shapes for the SVG preview.
//
// Every object becomes one or more "parts" (boxes, cylinders, roofs). Each part is a list of faces;
// a face is a list of 3D corners. project() flattens a corner onto the screen for the chosen view.
// Directions are Orvyn's: x = right, y = back, z = up, in metres.

// The presets, copied from blender_addon/orvyn_bridge.py (size 1, in metres).
//   ["box", width, depth, height, x, y, bottom]   ["cyl", radius bottom, radius top, height, x, y, bottom]
const PRESETS = {
  table: [["box", 1.4, 0.8, 0.05, 0, 0, 0.7], ["box", 0.06, 0.06, 0.7, 0.62, 0.32, 0], ["box", 0.06, 0.06, 0.7, -0.62, 0.32, 0],
    ["box", 0.06, 0.06, 0.7, 0.62, -0.32, 0], ["box", 0.06, 0.06, 0.7, -0.62, -0.32, 0]],
  chair: [["box", 0.45, 0.45, 0.05, 0, 0, 0.4], ["box", 0.04, 0.04, 0.4, 0.19, 0.19, 0], ["box", 0.04, 0.04, 0.4, -0.19, 0.19, 0],
    ["box", 0.04, 0.04, 0.4, 0.19, -0.19, 0], ["box", 0.04, 0.04, 0.4, -0.19, -0.19, 0], ["box", 0.45, 0.04, 0.45, 0, 0.205, 0.45]],
  lamp: [["cyl", 0.12, 0.12, 0.03, 0, 0, 0], ["cyl", 0.015, 0.015, 0.35, 0, 0, 0.03], ["cyl", 0.18, 0.09, 0.2, 0, 0, 0.35]],
  goblet: [["cyl", 0.07, 0.07, 0.015, 0, 0, 0], ["cyl", 0.012, 0.012, 0.12, 0, 0, 0.015], ["cyl", 0.025, 0.08, 0.06, 0, 0, 0.135],
    ["cyl", 0.08, 0.085, 0.1, 0, 0, 0.195]],
};
const PRESET_HEIGHT = { table: 0.75, chair: 0.9, lamp: 0.55, goblet: 0.295 };
const SIDES = 14; // corners of a "round" shape

// Where the viewer is (for sorting) and how a point lands on the screen.
export const VIEWS = {
  live: { eye: [1, -1, 1], project: ([x, y, z]) => [(x + y) * 0.7071, (x - y) * 0.3536 - z * 0.866] },
  top: { eye: [0, 0, 1], project: ([x, y]) => [x, -y] },
  front: { eye: [0, -1, 0], project: ([x, , z]) => [x, -z] },
};

const box = (x0, y0, z0, x1, y1, z1) => {
  const p = (x, y, z) => [x ? x1 : x0, y ? y1 : y0, z ? z1 : z0];
  return [
    { light: 1, corners: [p(0, 0, 1), p(1, 0, 1), p(1, 1, 1), p(0, 1, 1)] }, // top
    { light: 0.5, corners: [p(0, 1, 0), p(1, 1, 0), p(1, 0, 0), p(0, 0, 0)] }, // bottom
    { light: 0.66, corners: [p(0, 0, 0), p(1, 0, 0), p(1, 0, 1), p(0, 0, 1)] }, // front
    { light: 0.7, corners: [p(1, 1, 0), p(0, 1, 0), p(0, 1, 1), p(1, 1, 1)] }, // back
    { light: 0.82, corners: [p(1, 0, 0), p(1, 1, 0), p(1, 1, 1), p(1, 0, 1)] }, // right
    { light: 0.8, corners: [p(0, 1, 0), p(0, 0, 0), p(0, 0, 1), p(0, 1, 1)] }, // left
  ];
};

// A cylinder or cone along x, y or z (wheels lie down). r0 and r1 scale its two ends.
function round(center, half, axis, r0 = 1, r1 = 1) {
  const [u, v] = [[1, 2], [2, 0], [0, 1]][axis];
  const ring = (end, r) =>
    Array.from({ length: SIDES }, (_, i) => {
      const angle = (i / SIDES) * 2 * Math.PI;
      const point = [0, 0, 0];
      point[axis] = center[axis] + end * half[axis];
      point[u] = center[u] + Math.cos(angle) * half[u] * r;
      point[v] = center[v] + Math.sin(angle) * half[v] * r;
      return point;
    });
  const low = ring(-1, r0);
  const high = ring(1, r1);
  const faces = low.map((corner, i) => {
    const j = (i + 1) % SIDES;
    return { light: 0.7 + 0.2 * Math.cos((i / SIDES) * 2 * Math.PI), corners: [corner, low[j], high[j], high[i]] };
  });
  faces.push({ light: 1, corners: high }, { light: 0.55, corners: [...low].reverse() });
  return faces;
}

function roof(x0, y0, z0, x1, y1, z1) {
  const mid = (y0 + y1) / 2;
  return [
    { light: 0.95, corners: [[x0, y0, z0], [x1, y0, z0], [x1, mid, z1], [x0, mid, z1]] },
    { light: 0.75, corners: [[x1, y1, z0], [x0, y1, z0], [x0, mid, z1], [x1, mid, z1]] },
    { light: 0.82, corners: [[x1, y0, z0], [x1, y1, z0], [x1, mid, z1]] },
    { light: 0.8, corners: [[x0, y1, z0], [x0, y0, z0], [x0, mid, z1]] },
  ];
}

function turned(faces, degrees, [cx, cy]) {
  if (!degrees) return faces;
  const a = (degrees * Math.PI) / 180;
  const [cos, sin] = [Math.cos(a), Math.sin(a)];
  const turn = ([x, y, z]) => [cx + (x - cx) * cos - (y - cy) * sin, cy + (x - cx) * sin + (y - cy) * cos, z];
  return faces.map((face) => ({ ...face, corners: face.corners.map(turn) }));
}

// The faces of one object, as a list of separate solid parts.
function solids(obj) {
  const [x, y] = obj.location;
  const [w, d, h] = obj.size;
  const bottom = obj.top - h;
  const shape = obj.shape;
  if (PRESETS[shape]) {
    const k = h / PRESET_HEIGHT[shape];
    return PRESETS[shape].map(([type, a, b, c, px, py, pz]) => {
      const [cx, cy, z] = [x + px * k, y + py * k, bottom + pz * k];
      const faces =
        type === "box"
          ? box(cx - (a * k) / 2, cy - (b * k) / 2, z, cx + (a * k) / 2, cy + (b * k) / 2, z + c * k)
          : round([cx, cy, z + (c * k) / 2], [k, k, (c * k) / 2], 2, a, b);
      return turned(faces, obj.turn, [x, y]);
    });
  }
  const [x0, x1, y0, y1] = [x - w / 2, x + w / 2, y - d / 2, y + d / 2];
  if (/_roof$/.test(obj.name)) return [roof(x0, y0, bottom, x1, y1, obj.top)];
  if (/_walls$/.test(obj.name)) {
    const t = 0.2; // four outer walls, so the house is not a solid block
    return [[x0, y0, x1, y0 + t], [x0, y1 - t, x1, y1], [x0, y0 + t, x0 + t, y1 - t], [x1 - t, y0 + t, x1, y1 - t]].map(
      ([a, b, c, e]) => box(a, b, bottom, c, e, obj.top)
    );
  }
  const center = [x, y, bottom + h / 2];
  const half = [w / 2, d / 2, h / 2];
  if (shape === "roof" || shape === "roof_y") {
    // roof() draws the ridge along x; for a ridge along y, x and y are swapped
    if (shape === "roof") return [roof(x - w / 2, y - d / 2, bottom, x + w / 2, y + d / 2, obj.top)];
    return [roof(y - d / 2, x - w / 2, bottom, y + d / 2, x + w / 2, obj.top)
      .map((face) => ({ ...face, corners: face.corners.map(([a, b, c]) => [b, a, c]).reverse() }))];
  }
  if (shape === "cone") return [round(center, half, 2, 1, 0.02)];
  if (shape === "cylinder") {
    // the odd one out of the three sizes is the cylinder's axis (a wheel is thin along y)
    const odd = [Math.abs(d - h), Math.abs(w - h), Math.abs(w - d)];
    const axis = odd[2] <= Math.min(odd[0], odd[1]) + 0.001 ? 2 : odd[0] < odd[1] ? 0 : 1;
    return [round(center, half, axis)];
  }
  // The size is measured along the world axes, so a turned box is drawn as the box around it.
  const faces = box(x0, y0, bottom, x1, y1, obj.top);
  if (shape === "sphere" || shape === "capsule") faces.ball = { center, half };
  return [faces];
}

export function shade(color, light) {
  // A small lift keeps dark colours visible on the dark floor.
  const channel = (c) => Math.round(255 * Math.min(1, (0.1 + 0.9 * Math.pow(Math.max(0, c), 0.65)) * light));
  return `rgb(${color.map(channel).join(",")})`;
}

const bounds = (points) =>
  points[0].map((_, i) => [Math.min(...points.map((p) => p[i])), Math.max(...points.map((p) => p[i]))]);

const apart = (a, b) => a.some(([low, high], i) => high <= b[i][0] + 1e-6 || low >= b[i][1] - 1e-6);

// Is part a in front of part b? True, false, or null when neither can hide the other.
function inFront(a, b, eye) {
  let front = false;
  let behind = false;
  eye.forEach((side, i) => {
    if (!side) return;
    const [aLow, aHigh] = a.space[i];
    const [bLow, bHigh] = b.space[i];
    if (side > 0 ? aLow >= bHigh - 1e-4 : aHigh <= bLow + 1e-4) front = true;
    if (side > 0 ? bLow >= aHigh - 1e-4 : bHigh <= aLow + 1e-4) behind = true;
  });
  if (front && behind) return null;
  return front || behind ? front : a.depth > b.depth;
}

// Draw order: whatever is behind comes first (the "painter's algorithm").
function sortParts(parts, eye) {
  parts.sort((a, b) => a.depth - b.depth);
  if (parts.length > 500) return parts; // very large scenes: the simple order is good enough
  const done = new Set();
  const order = [];
  const visit = (part) => {
    if (done.has(part)) return;
    done.add(part);
    for (const other of parts) {
      if (!done.has(other) && !apart(part.screen, other.screen) && inFront(part, other, eye)) visit(other);
    }
    order.push(part);
  };
  parts.forEach(visit);
  return order;
}

// Keep only faces turned towards the viewer (their corners run anticlockwise on screen).
function visible({ points }) {
  let area = 0;
  points.forEach(([x, y], i) => {
    const [nx, ny] = points[(i + 1) % points.length];
    area += x * ny - nx * y;
  });
  return area < -1e-9;
}

export function buildScene(objects, viewName) {
  const { eye, project } = VIEWS[viewName];
  const parts = [];
  for (const obj of objects) {
    // groups have no shape of their own, only their parts do
    if (!obj.size || Math.max(...obj.size) < 0.001 || obj.shape === "group") continue;
    for (const faces of solids(obj)) {
      const corners = faces.flatMap((face) => face.corners);
      const space = bounds(corners);
      const { ball } = faces;
      parts.push({
        obj,
        space,
        ball: ball && {
          at: project(ball.center),
          rx: Math.max(ball.half[0], ball.half[1]),
          ry: viewName === "top" ? ball.half[1] : ball.half[2],
        },
        screen: bounds(corners.map(project)),
        depth: eye.reduce((sum, side, i) => sum + side * ((space[i][0] + space[i][1]) / 2), 0),
        faces: faces.map((face) => ({ points: face.corners.map(project), light: face.light })).filter(visible),
      });
    }
  }
  // The floor covers at least 3.4 x 3.4 m and grows with the scene, so the objects stay as large as possible.
  const reach = (axis, side) => parts.map((part) => part.space[axis][side]);
  const [[fx0, fx1], [fy0, fy1]] = [0, 1].map((axis) => [
    Math.min(-1.7, ...reach(axis, 0).map((v) => v - 0.25)),
    Math.max(1.7, ...reach(axis, 1).map((v) => v + 0.25)),
  ]);
  const step = Math.max(0.5, Math.ceil(Math.max(fx1 - fx0, fy1 - fy0) / 12)); // metres between two lines
  const first = (low) => Math.ceil(low / step) * step;
  const line = (a, b) => [project(a), project(b)];
  const grid = [];
  for (let x = first(fx0); x <= fx1; x += step) grid.push(line([x, fy0, 0], [x, fy1, 0]));
  for (let y = first(fy0); y <= fy1; y += step) grid.push(line([fx0, y, 0], [fx1, y, 0]));
  const edge = [[fx0, fy0, 0], [fx1, fy0, 0], [fx1, fy1, 0], [fx0, fy1, 0]].map(project);
  const screen = bounds([...edge, ...parts.flatMap((part) => part.screen[0].map((x, i) => [x, part.screen[1][i]]))]);
  return { parts: sortParts(parts, eye), grid, edge, screen };
}
