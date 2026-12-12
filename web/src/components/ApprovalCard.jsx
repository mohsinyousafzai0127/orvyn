// ApprovalCard: Orvyn is waiting for you before it deletes, clears or overwrites something.
// The Python side is paused until one of these buttons sends {type: "approval", ...}.
import { useEffect, useState } from "react";

export default function ApprovalCard({ approval, onAnswer }) {
  // useState: a small value this component remembers (seconds left on the timer).
  const [left, setLeft] = useState(Math.round(approval.timeout ?? 120));

  useEffect(() => {
    const timer = setInterval(() => setLeft((s) => Math.max(0, s - 1)), 1000);
    return () => clearInterval(timer); // stop the timer when the card disappears
  }, [approval.id]);

  return (
    <div className="approval-card" role="alertdialog" aria-label="Approval needed">
      <div className="approval-title">Approval needed</div>
      <p className="approval-text">{approval.description}</p>
      <div className="approval-actions">
        <button className="primary" onClick={() => onAnswer(approval.id, true)}>
          Approve
        </button>
        <button className="ghost" onClick={() => onAnswer(approval.id, false)}>
          Deny
        </button>
        <span className="countdown">Denied automatically in {left}s</span>
      </div>
    </div>
  );
}
