// ChatMessage: one bubble. Orvyn's bubbles also show the live tool steps.
import ToolSteps from "./ToolSteps.jsx";
import RichText from "./RichText.jsx";

export default function ChatMessage({ message }) {
  if (message.role === "info") {
    return <div className="info">{message.text}</div>;
  }

  if (message.role === "user") {
    return (
      <div className="row right">
        <div className="bubble user">{message.text}</div>
      </div>
    );
  }

  // role === "orvyn"
  const toolCount = message.tools?.length ?? 0;
  return (
    <div className="row left">
      <div className={`bubble orvyn ${message.problem ? "problem" : ""}`}>
        {message.steps.length > 0 && <ToolSteps steps={message.steps} />}
        {message.pending ? (
          <div className="thinking">
            <span className="spinner" /> Orvyn is thinking...
          </div>
        ) : (
          <>
            <RichText text={message.text} />
            <div className="summary">
              {toolCount} tool call{toolCount === 1 ? "" : "s"} · {message.seconds}s
            </div>
          </>
        )}
      </div>
    </div>
  );
}
