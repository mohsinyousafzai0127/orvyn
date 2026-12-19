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
// (ask, answerApproval, runAction, listen, ...) from this hook. That keeps them simple.
import { useEffect, useMemo, useReducer, useRef } from "react";

const initialState = {
  connected: false,
  status: null,     // {app, app_name, model, prompt, tools, busy, error} from the server
  messages: [],     // the chat: {id, role, text, steps, pending, problem, seconds, tools}
  approval: null,   // the open approval question, or null
  scene: null,      // {connected, version, port, objects, game} read from Blender or Unity
  sceneAt: 0,       // when that arrived (for "synced 2s ago")
  voice: { state: "idle", heard: null }, // idle, listening or speaking
  notes: [],        // short notes shown at the top for a few seconds
  seq: 0,           // number of the last chat event we have, so none is shown twice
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

// Remember when an approval runs out, so the countdown is right even after a page refresh.
function withDeadline(question) {
  return question ? { ...question, deadline: Date.now() + (question.timeout ?? 120) * 1000 } : null;
}

function reducer(state, action) {
  if (action.seq && action.type !== "replay") {
    if (action.seq <= state.seq) return state; // already in the replay
    state = { ...state, seq: action.seq };
  }
  switch (action.type) {
    case "replay": {
      // The whole current chat (first load, page refresh, or a recent chat): play it from the start.
      const start = { ...state, messages: [], approval: null, seq: 0 };
      const played = action.events.reduce(reducer, start);
      return { ...played, seq: action.seq, approval: withDeadline(action.approval) };
    }
    case "scene":
      return { ...state, scene: action, sceneAt: Date.now() };
    case "voice":
      return { ...state, voice: { state: action.state, heard: action.heard ?? null } };
    case "note_gone":
      return { ...state, notes: state.notes.filter((note) => note.id !== action.id) };
    case "connected":
      return { ...state, connected: true };
    case "disconnected":
      return { ...state, connected: false, approval: null, scene: null, voice: initialState.voice };
    case "status":
      // after a Blender/Unity switch the old scene is no longer the right one
      return { ...state, status: action, scene: state.scene?.app === action.app ? state.scene : null };
    case "user":
      // Our question, plus an empty Orvyn bubble that fills up with live steps.
      return {
        ...state,
        messages: [
          ...state.messages,
          { id: newId(), role: "user", text: action.text, image: action.image, action: action.action },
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
          // results arrive in the order of the calls: the oldest running step with this name gets it
          for (let i = 0; i < steps.length; i++) {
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
      return { ...state, approval: withDeadline(action) };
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
        messages: updatePending(state.messages, (msg) => ({
          pending: false,
          // a step that was cut off by an error never gets a result
          steps: msg.steps.map((step) => (step.state === "running" ? { ...step, state: "failed" } : step)),
          text: action.text,
          problem: action.problem,
          seconds: action.seconds,
          tools: action.tools,
        })),
      };
    case "info":
      return { ...state, notes: [...state.notes.slice(-2), { id: newId(), text: action.text }] };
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

  // useMemo keeps the same functions between draws, so children don't redraw for nothing.
  const actions = useMemo(() => {
    const send = (message) => {
      const ws = socketRef.current;
      if (ws && ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(message));
    };
    return {
      ask: (text, extra = {}) => send({ type: "ask", text, ...extra }),
      answerApproval: (id, allow) => send({ type: "approval", id, allow }),
      newChat: () => send({ type: "clear" }),
      openChat: (id) => send({ type: "open_chat", id }),
      setApp: (app) => send({ type: "set_app", app }),
      runAction: (name, args = {}) => send({ type: "action", name, args }),
      listen: () => send({ type: "listen" }),
      stopListening: () => send({ type: "stop_listening" }),
      setVoiceReplies: (on) => send({ type: "voice_replies", on }),
      openFolder: (folder) => send({ type: "open_folder", folder }),
      openUnity: () => send({ type: "open_unity" }),
      showNote: (text) => dispatch({ type: "info", text }),
      dismissNote: (id) => dispatch({ type: "note_gone", id }),
    };
  }, []);

  return { state, actions };
}
