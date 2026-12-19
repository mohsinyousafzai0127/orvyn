// Small helpers that turn data into text.
export const number = (value) => String(Math.round((value ?? 0) * 100) / 100);
export const position = (obj) => (obj.location ?? [0, 0, 0]).map(number).join(", ");
export const plural = (count, word) => `${count} ${word}${count === 1 ? "" : "s"}`;
export const clock = (seconds) => `${Math.floor(seconds / 60)}:${String(Math.floor(seconds % 60)).padStart(2, "0")}`;

export function toolCall(name, args, limit = 88) {
  const text = Object.entries(args || {})
    // a whole script or level plan is too long for one line
    .map(([key, value]) => `${key}=${["code", "level_json"].includes(key) ? "…" : JSON.stringify(value)}`)
    .join(", ");
  return `${name}(${text.length > limit ? text.slice(0, limit - 1) + "…" : text})`;
}

export function fileSize(bytes) {
  if (bytes < 1024 * 1024) return `${Math.max(1, Math.round(bytes / 1024))} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

// Which objects does an open approval question want to delete? Returns a test function.
export function pendingDelete(approval) {
  const text = approval?.description ?? "";
  if (/DELETE ALL/.test(text)) return () => true;
  const match = text.match(/DELETE the object '([^']+)'/);
  return match ? (obj) => obj.name === match[1] || obj.parent === match[1] : () => false;
}

// The rows of the object list. Parts of a house or car belong to their group; in Unity a whole game
// hangs under one group, so there the pieces are listed instead.
export function listedObjects(scene) {
  const objects = scene?.objects ?? [];
  if (scene?.app === "unity") return objects.filter((obj) => !["group", "empty"].includes(obj.kind));
  return objects
    .filter((obj) => !obj.parent)
    .map((obj) => {
      const parts = objects.filter((other) => other.parent === obj.name);
      const main = parts.find((part) => /_(walls|body)$/.test(part.name)) ?? parts[0];
      return main ? { ...obj, color: main.color } : obj;
    });
}
