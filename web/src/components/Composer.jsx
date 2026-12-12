// Composer: the text box at the bottom. Enter sends, Shift+Enter makes a new line.
// This is a "controlled input": React state (`text`) is the single source of truth.
import { useState } from "react";

const MAX_CHARS = 2000; // same limit as Orvyn (config.MAX_INPUT_CHARS)

export default function Composer({ app, disabled, busy, onSend }) {
  const [text, setText] = useState("");

  function submit(event) {
    event.preventDefault(); // stop the browser from reloading the page
    const clean = text.trim();
    if (!clean || disabled) return;
    onSend(clean);
    setText("");
  }

  function onKeyDown(event) {
    if (event.key === "Enter" && !event.shiftKey) submit(event);
  }

  return (
    <form className="composer" onSubmit={submit}>
      <textarea
        value={text}
        onChange={(event) => setText(event.target.value)}
        onKeyDown={onKeyDown}
        maxLength={MAX_CHARS}
        rows={2}
        placeholder={busy ? "Orvyn is working..." : `Ask Orvyn to build something in ${app === "unity" ? "Unity" : "Blender"}...`}
      />
      <button className="primary send" type="submit" disabled={disabled || !text.trim()}>
        Send
      </button>
    </form>
  );
}
