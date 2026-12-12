// ToolSteps: the live trace. "running" steps spin, finished ones show ok or failed.
function shortArgs(args) {
  const text = Object.entries(args || {})
    .map(([key, value]) => `${key}=${JSON.stringify(value)}`)
    .join(", ");
  return text.length > 90 ? text.slice(0, 87) + "..." : text;
}

export default function ToolSteps({ steps }) {
  let number = 0;
  return (
    <ol className="steps">
      {steps.map((step, index) => {
        if (step.kind === "approval") {
          const label = step.allowed ? "You approved" : step.timedOut ? "No answer in time: denied" : "You denied";
          return (
            <li key={index} className={`step approval ${step.allowed ? "ok" : "failed"}`}>
              <span className="icon">{step.allowed ? "✓" : "✕"}</span> {label}
            </li>
          );
        }
        number += 1;
        return (
          <li key={index} className={`step ${step.state}`}>
            <div className="step-head">
              <span className="icon">{step.state === "running" ? <span className="spinner small" /> : step.state === "ok" ? "✓" : "✕"}</span>
              <span className="step-no">Step {number}</span>
              <code>
                {step.name}({shortArgs(step.args)})
              </code>
              {step.elapsed != null && <span className="elapsed">{step.elapsed.toFixed(1)}s</span>}
            </div>
            {step.result && <div className="step-result">{step.result}</div>}
          </li>
        );
      })}
    </ol>
  );
}
