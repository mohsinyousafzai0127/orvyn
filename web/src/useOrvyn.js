// useOrvyn: a "custom hook" that holds everything the page knows about Orvyn.
//
// Two React ideas meet here:
//   1. useReducer: all changes to the state go through ONE function, `reducer(state, action)`.
//      Every message the server sends is an action, e.g. {type: "tool_call", name: "add_object"}.
//      The reducer returns a NEW state object; React then redraws whatever changed.
//   2. useEffect: code that talks to the outside world (here: opening the WebSocket).
//      It runs after the first draw, and its "cleanup" function closes the socket again.
//
// Components never touch the WebSocket themselves. They get `state` and a few functions
// (ask, answerApproval, clear, setApp) from this hook. That keeps them simple.
import { useEffect, useReducer, useRef, useCallback } from "react";

const initialState = {
  connected: false,
  status: null,     // {app, app_name, model, prompt, tools, busy, error} from the server
  messages: [],     // the chat: {id, role, text, steps, pending, problem, seconds, tools}
  approval: null,   // the open approval question, or null
};

let nextId = 1;
const newId = () => nextId++;

// Find the Orvyn message that is still being worked on (create one if the page joined late).
function withPending(messages) {
  const last = messages[messages.length - 1];
  if (last && last.role === "orvyn" && last.pending) return messages;
  return [...messages, { id: newId(), role: "orvyn", pending: true, steps: [] }];
}

// Change only the pending message, keeping the rest of the array the same.
function updatePending(messages, change) {
  const list = withPending(messages);
  const last = list[list.length - 1];
  return [...list.slice(0, -1), { ...last, ...change(last) }];
}

function reducer(state, action) {
  switch (action.type) {
    case "connected":
      return { ...state, connected: true };
    case "disconnected":
      return { ...state, connected: false, approval: null };
    case "status":
      return { ...state, status: action };
    case "user":
      // Our question, plus an empty Orvyn bubble that fills up with live steps.
      return {
        ...state,
        messages: [
          ...state.messages,
          { id: newId(), role: "user", text: action.text },
          { id: newId(), role: "orvyn", pending: true, steps: [] },
        ],
      };
    case "tool_call":
      return {
        ...state,
        messages: updatePending(state.messages, (msg) => ({
          steps: [...msg.steps, { kind: "tool", name: action.name, args: action.args, state: "running" }],
        })),
      };
    case "tool_result":
      return {
        ...state,
        messages: updatePending(state.messages, (msg) => {
          const steps = [...msg.steps];
          // the newest running step with this tool name gets the result
          for (let i = steps.length - 1; i >= 0; i--) {
            if (steps[i].kind === "tool" && steps[i].name === action.name && steps[i].state === "running") {
              const failed = (action.content || "").startsWith("ERROR:");
              steps[i] = { ...steps[i], state: failed ? "failed" : "ok", result: action.content, elapsed: action.elapsed };
              break;
            }
          }
          return { steps };
        }),
      };
    case "approval_request":
      return { ...state, approval: action };
    case "approval_closed":
      return {
        ...state,
        approval: state.approval && state.approval.id === action.id ? null : state.approval,
        messages: updatePending(state.messages, (msg) => ({
          steps: [...msg.steps, { kind: "approval", allowed: action.allowed, timedOut: action.timed_out }],
        })),
      };
    case "answer":
      return {
        ...state,
        approval: null,
        messages: updatePending(state.messages, () => ({
          pending: false,
          text: action.text,
          problem: action.problem,
          seconds: action.seconds,
          tools: action.tools,
        })),
      };
    case "info":
      return { ...state, messages: [...state.messages, { id: newId(), role: "info", text: action.text }] };
    case "cleared":
      return { ...state, messages: [], approval: null };
    default:
      return state; // unknown event: ignore it
  }
}

export default function useOrvyn() {
  const [state, dispatch] = useReducer(reducer, initialState);
  const socketRef = useRef(null); // useRef keeps a value between draws without causing a redraw

  useEffect(() => {
    let stopped = false;
    let retryTimer = null;

    function connect() {
      // Same host as the page, so it works both from the Python server and from `npm run dev`.
      const protocol = window.location.protocol === "https:" ? "wss" : "ws";
      const ws = new WebSocket(`${protocol}://${window.location.host}/ws`);
      socketRef.current = ws;
      ws.onopen = () => dispatch({ type: "connected" });
      ws.onmessage = (event) => dispatch(JSON.parse(event.data)); // every server event is an action
      ws.onclose = () => {
        dispatch({ type: "disconnected" });
        if (!stopped) retryTimer = setTimeout(connect, 1500); // server restarting? try again
      };
    }

    connect();
    return () => {
      // cleanup: runs when the page closes (and once extra in development, which is fine)
      stopped = true;
      clearTimeout(retryTimer);
      socketRef.current?.close();
    };
  }, []); // [] = run once, not after every draw

  // useCallback keeps the same function between draws, so children don't redraw for nothing.
  const send = useCallback((message) => {
    const ws = socketRef.current;
    if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(message));
  }, []);

  return {
    state,
    ask: useCallback((text) => send({ type: "ask", text }), [send]),
    answerApproval: useCallback((id, allow) => send({ type: "approval", id, allow }), [send]),
    clear: useCallback(() => send({ type: "clear" }), [send]),
    setApp: useCallback((app) => send({ type: "set_app", app }), [send]),
  };
}
