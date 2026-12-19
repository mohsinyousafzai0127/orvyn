// App: the whole page. It gets the data from useOrvyn() and hands pieces of it to
// smaller components through "props" (the attributes you see on <Header ... />).
import { useEffect, useRef, useState } from "react";
import useOrvyn from "./useOrvyn.js";
import Header from "./components/Header.jsx";
import Sidebar from "./components/Sidebar.jsx";
import ChatMessage from "./components/ChatMessage.jsx";
import ApprovalCard from "./components/ApprovalCard.jsx";
import Composer from "./components/Composer.jsx";
import RightPanel from "./components/RightPanel.jsx";
import FileDialog from "./components/FileDialog.jsx";
import UnityDialog from "./components/UnityDialog.jsx";
import { ActivityPage, FilesPage, GamePage, ObjectsPage } from "./components/Pages.jsx";
import { listedObjects } from "./format.js";

// A short message at the top that goes away by itself.
function Note({ note, onGone }) {
  useEffect(() => {
    const timer = setTimeout(() => onGone(note.id), 7000);
    return () => clearTimeout(timer);
  }, [note.id, onGone]);
  return <button className="note" onClick={() => onGone(note.id)} title="Dismiss">{note.text}</button>;
}

export default function App() {
  const { state, actions } = useOrvyn();
  const { connected, status, messages, approval, scene, sceneAt, voice, notes } = state;
  const [page, setPage] = useState("chat");
  const [dialog, setDialog] = useState(null); // "export", "save", "build" or null
  const [sending, setSending] = useState(null); // name of the model in the "Send to Unity" dialog, or null
  const busy = Boolean(status?.busy);
  const blocked = !connected || busy;
  const app = status?.app ?? "blender";

  // Scroll to the newest message whenever the chat changes, and to a new approval question on any page.
  const bottomRef = useRef(null);
  useEffect(() => {
    if (page === "chat" || approval) bottomRef.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [messages, approval, page]);

  // On the other pages a finished request is shown as a short note, because the chat is hidden there.
  const last = messages[messages.length - 1];
  const wasPending = useRef(false);
  useEffect(() => {
    if (wasPending.current && last && !last.pending && page !== "chat") actions.showNote(last.text);
    wasPending.current = Boolean(last?.pending);
  }, [last, page, actions]);

  return (
    <div className="studio">
      <Header status={status} connected={connected} scene={scene} busy={busy} actions={actions}
        onExport={() => setDialog(app === "unity" ? "build" : "export")} onSendToUnity={() => setSending("")} />
      <Sidebar page={page} onPage={setPage} status={status} blocked={blocked} actions={actions} />

      <main className="center">
        <div className="notes" role="status">
          {notes.map((note) => <Note key={note.id} note={note} onGone={actions.dismissNote} />)}
        </div>
        {status?.error && <div className="banner-error">{status.error}</div>}
        <div className="scroll">
          {page === "chat" && (
            <div className="chat">
              {messages.length === 0 && (
                <div className="welcome">
                  <h2>What should we build?</h2>
                  <p>Type or say what you want in {status?.app_name ?? "Blender"}, or press a quick-start chip.</p>
                </div>
              )}
              {/* .map turns each message object into a component; key helps React track them */}
              {messages.map((message) => <ChatMessage key={message.id} message={message} waiting={Boolean(approval)} />)}
            </div>
          )}
          {page === "objects" && <ObjectsPage scene={scene} app={app} approval={approval} blocked={blocked} actions={actions} onSave={() => setDialog("save")} onSendToUnity={setSending} />}
          {page === "game" && (
            <GamePage scene={scene} app={app} blocked={blocked} actions={actions} onBuild={() => setDialog("build")} onChat={() => setPage("chat")} />
          )}
          {/* these two lists load again whenever the chat changes */}
          {page === "files" && <FilesPage changed={messages} blocked={blocked} actions={actions} />}
          {page === "log" && <ActivityPage changed={messages} />}
          {/* an approval question shows on every page, so it is never missed */}
          {approval && <ApprovalCard key={approval.id} approval={approval} onAnswer={actions.answerApproval} />}
          <div ref={bottomRef} className="bottom" />
        </div>
        <Composer status={status} voice={voice} connected={connected} busy={busy} approval={approval} actions={actions} onSend={() => setPage("chat")} />
      </main>

      <RightPanel scene={scene} sceneAt={sceneAt} app={app} approval={approval} blocked={blocked} actions={actions} />
      {sending !== null && (
        <UnityDialog objects={listedObjects(scene)} start={sending} onRun={actions.runAction} onClose={() => setSending(null)} />
      )}
      {dialog && (
        <FileDialog kind={dialog} objects={listedObjects(scene)} game={scene?.game} onRun={actions.runAction} onClose={() => setDialog(null)} />
      )}
    </div>
  );
}
