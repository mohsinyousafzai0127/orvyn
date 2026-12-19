// UnityDialog: sends one Blender model into the Unity game, as the player or as an obstacle.
import { useEffect, useRef, useState } from "react";

const ROLES = [
  { role: "player", icon: "🎮", name: "Player", text: "You play as this model." },
  { role: "obstacle", icon: "⚠", name: "Obstacle", text: "It stands in the player's way." },
];

export default function UnityDialog({ objects, start, onRun, onClose }) {
  const ref = useRef(null);
  const [name, setName] = useState(start || (objects[0]?.name ?? ""));
  const [dangerous, setDangerous] = useState(true);
  const [moving, setMoving] = useState(false);
  useEffect(() => {
    if (!ref.current.open) ref.current.showModal();
  }, []);

  // One click on a role sends the model.
  function send(role) {
    onRun("send_to_unity", role === "player" ? { name, role } : { name, role, dangerous, move: moving ? 3 : 0 });
    onClose();
  }

  return (
    <dialog ref={ref} className="card dialog" onClose={onClose}>
      <div className="form">
        <h2>Send to Unity</h2>
        {objects.length === 0 ? (
          <p className="empty">The Blender scene is empty. Build something first.</p>
        ) : (
          <>
            <label>
              Model
              <select value={name} onChange={(event) => setName(event.target.value)}>
                {objects.map((obj) => <option key={obj.name} value={obj.name}>{obj.name}</option>)}
              </select>
            </label>
            <div className="modes two">
              {ROLES.map((option) => (
                <button type="button" key={option.role} className="mode" onClick={() => send(option.role)}>
                  <strong>{option.icon} {option.name}</strong>
                  <span>{option.text}</span>
                </button>
              ))}
            </div>
            <label className="check">
              <input type="checkbox" checked={dangerous} onChange={(event) => setDangerous(event.target.checked)} /> Obstacle: touching it costs a life
            </label>
            <label className="check">
              <input type="checkbox" checked={moving} onChange={(event) => setMoving(event.target.checked)} /> Obstacle: slides from side to side
            </label>
          </>
        )}
        <p className="muted small">If Unity is closed, Orvyn makes a project and opens it: you only choose the folder. If there is no game yet, Orvyn builds a small one first.</p>
        <div className="buttons end">
          <button type="button" className="btn" onClick={onClose}>Cancel</button>
        </div>
      </div>
    </dialog>
  );
}
