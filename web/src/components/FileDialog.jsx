// FileDialog: asks for a file name before exporting a model, saving a scene or building a game.
import { useEffect, useRef, useState } from "react";

const KINDS = {
  export: { title: "Export model", button: "Export", start: "orvyn_model", note: "Saved in Orvyn's exports folder." },
  save: { title: "Save scene", button: "Save", start: "my_scene", note: "Blender scenes go to Orvyn's scenes folder, Unity scenes to Assets/Scenes." },
  build: { title: "Build Windows .exe", button: "Build", start: "my_game", note: "Builds the game that is open in Unity now. It takes 1 to 3 minutes." },
};

const fileName = (text) => text.toLowerCase().replace(/[^a-z0-9]+/g, "_").replace(/^_+|_+$/g, "").slice(0, 50);

export default function FileDialog({ kind, objects, game, onRun, onClose }) {
  const { title, button, start, note } = KINDS[kind];
  const ref = useRef(null);
  const [name, setName] = useState((kind === "build" && fileName(game?.title ?? "")) || start);
  const [target, setTarget] = useState("");
  const [format, setFormat] = useState("fbx");
  useEffect(() => {
    if (!ref.current.open) ref.current.showModal(); // showModal keeps the keyboard inside and closes on Escape
  }, []);

  function submit(event) {
    event.preventDefault();
    if (kind === "export") onRun("export_model", { filename: name, name: target, format });
    else if (kind === "save") onRun("save_scene", { filename: name });
    else onRun("build_game_exe", { name, title: game?.title ?? "" });
    onClose();
  }

  return (
    <dialog ref={ref} className="card dialog" onClose={onClose}>
      <form className="form" onSubmit={submit}>
        <h2>{title}</h2>
        <label>
          File name
          <input autoFocus required maxLength={60} value={name} pattern="[A-Za-z0-9][A-Za-z0-9 _\-]*" title="Letters, numbers, spaces, - and _"
            onChange={(event) => setName(event.target.value)} />
        </label>
        {kind === "export" && (
          <>
            <label>
              What to export
              <select value={target} onChange={(event) => setTarget(event.target.value)}>
                <option value="">The whole scene</option>
                {objects.map((obj) => <option key={obj.name} value={obj.name}>{obj.name}</option>)}
              </select>
            </label>
            <label>
              Format
              <select value={format} onChange={(event) => setFormat(event.target.value)}>
                <option value="fbx">FBX (best for Unity)</option>
                <option value="glb">GLB</option>
                <option value="obj">OBJ</option>
              </select>
            </label>
          </>
        )}
        <p className="muted small">{note} Orvyn asks before replacing a file.</p>
        <div className="buttons end">
          <button type="button" className="btn" onClick={onClose}>Cancel</button>
          <button className="btn primary">{button}</button>
        </div>
      </form>
    </dialog>
  );
}
