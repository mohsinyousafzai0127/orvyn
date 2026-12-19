// ApprovalCard: Orvyn is waiting for you before it deletes, clears, overwrites or runs something.
// The Python side is paused until one of these buttons sends {type: "approval", ...}.
import { useEffect, useState } from "react";
import { clock } from "../format.js";

const VERBS = { DELETE: "delete it", OVERWRITE: "overwrite it", REPLACE: "replace it", RUN: "run it", LOAD: "load them", CHANGE: "change it", BUILD: "build it", CREATE: "create it", OPEN: "open it" };

// "Orvyn wants to DELETE the object 'chair'" -> normal case, with the name in bold
function Description({ text }) {
  const calm = text.replace(/\b(DELETE ALL|DELETE|OVERWRITE|REPLACE|RUN|LOAD|CHANGE ALL|CHANGE|BUILD|CREATE|OPEN)\b/g, (word) => word.toLowerCase());
  return calm.split(/('[^'\n]+')/g).map((part, i) => (/^'.+'$/.test(part) ? <strong key={i}>{part.slice(1, -1)}</strong> : part));
}

export default function ApprovalCard({ approval, onAnswer }) {
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 500);
    return () => clearInterval(timer); // stop the timer when the card disappears
  }, []);

  const left = Math.max(0, Math.ceil((approval.deadline - now) / 1000));
  const [sentence, script] = approval.description.split(/\n?```(?:python)?\n?/);
  const verb = Object.keys(VERBS).find((word) => sentence.includes(word));

  return (
    <div className="approval" role="alertdialog" aria-label="Approval needed">
      <div className="approval-head">
        <span className="approval-title">Approval needed</span>
        <span className="badge">{script ? "Runs a script" : verb === "LOAD" ? "Reads your files" : verb === "BUILD" ? "Builds in your scene" : verb === "CREATE" || verb === "OPEN" ? "Sets up Unity" : verb === "CHANGE" ? "Changes the scene" : "Destructive"}</span>
      </div>
      <p className="approval-text"><Description text={sentence} /></p>
      {script && <pre className="script">{script}</pre>}
      <div className="approval-actions">
        <button className="btn primary" onClick={() => onAnswer(approval.id, true)}>Approve</button>
        <button className="btn" onClick={() => onAnswer(approval.id, false)}>Deny</button>
        <span className="hint">or say “yes{verb ? `, ${VERBS[verb]}` : ""}”</span>
        <span className="hint push">auto-deny in {clock(left)}</span>
      </div>
    </div>
  );
}
