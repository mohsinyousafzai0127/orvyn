// Header: name, connection light, the Blender / Unity switch and the Clear button.
export default function Header({ status, connected, busy, onSwitch, onClear }) {
  const app = status?.app ?? "blender";

  return (
    <header className="header">
      <div className="brand">
        <img src="/orvyn.svg" alt="" className="logo" />
        <div>
          <h1>Orvyn</h1>
          <p className="subtitle">AI agent for 3D modelling and games</p>
        </div>
      </div>

      <div className="header-right">
        {/* A segmented switch: the active button gets the "active" class */}
        <div className="switch" role="group" aria-label="3D app">
          {["blender", "unity"].map((name) => (
            <button
              key={name}
              className={app === name ? "active" : ""}
              disabled={!connected || busy || app === name}
              onClick={() => onSwitch(name)}
            >
              {name === "blender" ? "Blender" : "Unity"}
            </button>
          ))}
        </div>
        <button className="ghost" onClick={onClear} disabled={!connected || busy} title="Forget the conversation">
          Clear
        </button>
        <span className={`dot ${connected ? "on" : "off"}`} title={connected ? "Connected" : "Not connected"} />
      </div>

      {status && (
        <div className="meta">
          Model {status.model} · Prompt {status.prompt} · {status.tools.length} tools · Target {status.app_name}
        </div>
      )}
    </header>
  );
}
