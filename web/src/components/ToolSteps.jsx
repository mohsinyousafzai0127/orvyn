// ToolSteps: the live trace. "running" steps spin, finished ones show a tick or a cross.
import { toolCall } from "../format.js";

export default function ToolSteps({ steps, waiting }) {
  let number = 0;
  const running = steps.findLastIndex((step) => step.state === "running");
  return (
    <ol className="steps">
      {steps.map((step, index) => {
        if (step.kind === "approval") {
          const label = step.allowed ? "You approved" : step.timedOut ? "No answer in time: denied" : "You denied";
          return (
            <li key={index} className={`step decision ${step.allowed ? "ok" : "failed"}`}>
              <span className="icon">{step.allowed ? "✓" : "✕"}</span> {label}
            </li>
          );
        }
        number += 1;
        const time = step.elapsed != null ? `${step.elapsed.toFixed(1)}s` : waiting && index === running ? "waiting for you" : "";
        return (
          <li key={index} className={`step ${step.state}`} title={step.result}>
            <div className="step-head">
              <span className="icon">{step.state === "running" ? <span className="spinner" /> : step.state === "ok" ? "✓" : "✕"}</span>
              <span className="step-no">{number}</span>
              <code className="call">{toolCall(step.name, step.args)}</code>
              <span className="elapsed">{time}</span>
            </div>
            {step.state === "failed" && step.result && <div className="step-error">{step.result.replace(/^ERROR:\s*/, "")}</div>}
          </li>
        );
      })}
    </ol>
  );
}
