// App: the whole page. It gets the data from useOrvyn() and hands pieces of it to
// smaller components through "props" (the attributes you see on <Header ... />).
import { useEffect, useRef } from "react";
import useOrvyn from "./useOrvyn.js";
import Header from "./components/Header.jsx";
import ChatMessage from "./components/ChatMessage.jsx";
import ApprovalCard from "./components/ApprovalCard.jsx";
import Composer from "./components/Composer.jsx";
import Welcome from "./components/Welcome.jsx";

export default function App() {
  const { state, ask, answerApproval, clear, setApp } = useOrvyn();
  const { connected, status, messages, approval } = state;
  const busy = Boolean(status?.busy);
  const app = status?.app ?? "blender";
  const chatIsEmpty = messages.every((message) => message.role === "info"); // only notes so far

  // Scroll to the newest message whenever the chat changes.
  const bottomRef = useRef(null);
  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, approval]);

  return (
    <div className="page">
      <Header status={status} connected={connected} busy={busy} onSwitch={setApp} onClear={clear} />

      <main className="chat">
        {status?.error && <div className="banner-error">{status.error}</div>}
        {chatIsEmpty && <Welcome app={app} onPick={ask} disabled={!connected || busy} />}
        {/* .map turns each message object into a component; key helps React track them */}
        {messages.map((message) => (
          <ChatMessage key={message.id} message={message} />
        ))}
        {approval && <ApprovalCard approval={approval} onAnswer={answerApproval} />}
        <div ref={bottomRef} />
      </main>

      <Composer app={app} disabled={!connected || busy} busy={busy} onSend={ask} />
    </div>
  );
}
