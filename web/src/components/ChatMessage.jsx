// ChatMessage: one bubble. Orvyn's cards also show the live tool steps.
import ToolSteps from "./ToolSteps.jsx";
import RichText from "./RichText.jsx";

export default function ChatMessage({ message, waiting }) {
  if (message.role === "user") {
    return (
      <div className={`bubble-user ${message.action ? "from-button" : ""}`}>
        {message.image && <span title="With a reference image">📎 </span>}
        {message.text}
      </div>
    );
  }

  // role === "orvyn"
  const hasSteps = message.steps.length > 0;
  const stepRunning = message.steps.some((step) => step.state === "running");
  return (
    <div className={`card reply ${message.problem ? "problem" : ""}`}>
      {hasSteps && <ToolSteps steps={message.steps} waiting={message.pending && waiting} />}
      {message.pending && !stepRunning && (
        <div className="thinking"><span className="spinner" /> Orvyn is thinking…</div>
      )}
      {!message.pending && (
        <>
          {hasSteps && <div className="divider" />}
          <RichText text={message.text} />
        </>
      )}
    </div>
  );
}
