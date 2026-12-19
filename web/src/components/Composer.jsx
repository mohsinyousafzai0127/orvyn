// Composer: the box at the bottom. Type and press Enter, or press Space (while the box is empty) to talk.
import { useCallback, useEffect, useRef, useState } from "react";

const MAX_CHARS = 2000; // same limit as Orvyn (config.MAX_INPUT_CHARS)
const MAX_SIDE = 1024; // reference pictures are shrunk to this many pixels before sending
const BARS = [9, 17, 25, 14, 22, 11, 17]; // heights of the voice waveform

async function shrink(file) {
  const picture = await createImageBitmap(file);
  const scale = Math.min(1, MAX_SIDE / Math.max(picture.width, picture.height));
  const canvas = document.createElement("canvas");
  canvas.width = Math.max(1, Math.round(picture.width * scale));
  canvas.height = Math.max(1, Math.round(picture.height * scale));
  canvas.getContext("2d").drawImage(picture, 0, 0, canvas.width, canvas.height);
  return canvas.toDataURL("image/jpeg", 0.85);
}

export default function Composer({ status, voice, connected, busy, approval, actions, onSend }) {
  const [text, setText] = useState("");
  const [image, setImage] = useState(null); // {name, url} of the attached picture
  const [problem, setProblem] = useState("");
  const [toolsOpen, setToolsOpen] = useState(false);
  const boxRef = useRef(null);
  const fileRef = useRef(null);
  const listening = voice.state === "listening";
  const canSend = connected && !busy && (text.trim() || image); // a picture alone means "rebuild this"
  const canTalk = connected && voice.state !== "speaking" && (!busy || approval);

  const talk = useCallback(() => {
    if (listening) actions.stopListening();
    else if (canTalk) actions.listen();
  }, [listening, canTalk, actions]);

  // Space talks from anywhere on the page, unless you are typing or a button has the focus.
  useEffect(() => {
    function onKey(event) {
      if (event.code !== "Space" || event.repeat || event.ctrlKey || event.altKey || event.metaKey) return;
      const emptyBox = event.target === boxRef.current && !event.target.value;
      if (!emptyBox && event.target !== document.body) return;
      event.preventDefault();
      talk();
    }
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [talk]);

  // The box grows with the text, up to six lines.
  useEffect(() => {
    const box = boxRef.current;
    box.style.height = "auto";
    box.style.height = `${Math.min(box.scrollHeight, 140)}px`;
  }, [text]);

  function submit(event) {
    event.preventDefault(); // stop the browser from reloading the page
    if (!canSend) return;
    actions.ask(text.trim(), image ? { image: image.url } : {});
    setText("");
    setImage(null);
    onSend();
  }

  async function pickImage(event) {
    const file = event.target.files[0];
    event.target.value = ""; // so the same file can be chosen again
    if (!file) return;
    try {
      setImage({ name: file.name, url: await shrink(file) });
      setProblem("");
    } catch {
      setProblem("That file is not a picture Orvyn can read.");
    }
  }

  let placeholder = `Ask Orvyn to build something in ${status?.app_name ?? "Blender"}…`;
  if (image) placeholder = "Press Send to rebuild the picture in 3D, or say what you want from it…";
  if (listening) placeholder = "Listening…";
  else if (voice.state === "speaking") placeholder = "Orvyn is speaking…";
  else if (voice.heard) placeholder = `Heard: “${voice.heard}”`;
  else if (approval) placeholder = "Waiting for your yes or no…";
  else if (busy) placeholder = "Orvyn is working…";

  return (
    <form className="composer" onSubmit={submit}>
      {toolsOpen && (
        <div className="popover">
          <div className="label">What Orvyn can do</div>
          <ul>
            {(status?.tools ?? []).map((tool) => <li key={tool.name}><code>{tool.name}</code> {tool.description}</li>)}
          </ul>
        </div>
      )}
      <textarea ref={boxRef} value={text} rows={1} maxLength={MAX_CHARS} placeholder={placeholder} aria-label="Your request"
        onChange={(event) => setText(event.target.value)}
        onKeyDown={(event) => { if (event.key === "Enter" && !event.shiftKey) submit(event); }} />
      <div className="composer-row">
        <button type="button" className={`mic ${listening ? "live" : ""}`} disabled={!listening && !canTalk} onClick={talk}
          aria-label={listening ? "Stop listening" : "Talk to Orvyn"} title={listening ? "Stop listening" : "Talk (Space)"}>
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path fill="currentColor" d="M12 14.5a3.2 3.2 0 0 0 3.2-3.2V6.2a3.2 3.2 0 0 0-6.4 0v5.1a3.2 3.2 0 0 0 3.2 3.2zm5.6-3.2a5.6 5.6 0 0 1-11.2 0H4.7a7.3 7.3 0 0 0 6.4 7.2V21h1.8v-2.5a7.3 7.3 0 0 0 6.4-7.2z" />
          </svg>
        </button>
        <span className={`wave ${voice.state}`} aria-hidden="true">
          {BARS.map((height, i) => <i key={i} style={{ height, animationDelay: `${i * -0.13}s` }} />)}
        </span>
        <input ref={fileRef} type="file" accept="image/*" hidden onChange={pickImage} />
        {image ? (
          <button type="button" className="chip attached" onClick={() => setImage(null)} title="Remove the picture">
            <img src={image.url} alt="" /> <span>{image.name}</span> ✕
          </button>
        ) : (
          <button type="button" className="chip" onClick={() => fileRef.current.click()} title="Attach a photo or sketch and Orvyn rebuilds it in 3D">
            📎 Reference image
          </button>
        )}
        <button type="button" className="chip" aria-expanded={toolsOpen} onClick={() => setToolsOpen(!toolsOpen)}>⚙ Tools</button>
        <span className="hint push">{problem || "Enter to send · Space to talk"}</span>
        <button className="btn primary" type="submit" disabled={!canSend}>Send</button>
      </div>
    </form>
  );
}
