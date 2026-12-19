// Sidebar: the pages, the quick-start chips, recent chats and the safety note.
const PAGES = [
  ["chat", "💬", "Chat"],
  ["objects", "🧱", "Scene objects"],
  ["game", "🎮", "Game builder"],
  ["files", "📦", "Exports & builds"],
  ["log", "📜", "Activity log"],
];

// A chip with `app` switches to that 3D app first.
const GATES = { label: "🎮 Colour gate game", app: "unity", text: "Make a Chameleon Gate game with red, green and blue gates" };
const MATCH = { label: "🧩 Match the colour", app: "unity", text: "Make a Match the Colour game" };
const CHIPS = {
  blender: [
    { label: "🪑 Table + chair", text: "Add a red table and a chair next to it" },
    { label: "🏠 Small house", text: "Build a small house with a blue roof" },
    { label: "🍷 Goblet", text: "Make a golden goblet" },
    { label: "💡 Lamp", text: "Add a lamp" },
    { label: "🚗 Car (script)", text: "Make a low-poly red car with a script" },
    GATES,
    MATCH,
  ],
  unity: [
    GATES,
    MATCH,
    { label: "🪙 Coin hunt", text: "Make a treasure hunt game where I collect 10 coins and avoid sliding hazards" },
    { label: "🟨 Cube + floor", text: "Add a yellow cube on a grey floor" },
    { label: "🪜 Stairs", text: "Build five grey steps that go up like stairs" },
  ],
};

export default function Sidebar({ page, onPage, status, blocked, actions }) {
  const app = status?.app ?? "blender";
  const recent = status?.recent ?? [];

  function quickStart(chip) {
    onPage("chat");
    actions.ask(chip.text, chip.app ? { app: chip.app } : {});
  }

  function newChat() {
    actions.newChat();
    onPage("chat");
  }

  function openChat(chat) {
    if (chat.id !== status.chat_id) actions.openChat(chat.id);
    onPage("chat");
  }

  return (
    <aside className="sidebar">
      <div className="label">Workspace</div>
      <nav>
        {PAGES.map(([id, icon, name]) => (
          <button key={id} className={`nav ${page === id ? "active" : ""}`} aria-current={page === id ? "page" : undefined} onClick={() => onPage(id)}>
            {icon} {name}
          </button>
        ))}
      </nav>

      <div className="label">Quick start</div>
      <div className="chips">
        {CHIPS[app].map((chip) => (
          <button key={chip.label} className="chip" disabled={blocked} title={chip.text} onClick={() => quickStart(chip)}>{chip.label}</button>
        ))}
      </div>

      <div className="label">
        Recent
        <button className="new-chat" disabled={blocked} title="Start a new chat" aria-label="New chat" onClick={newChat}>+</button>
      </div>
      <div className="recent">
        {recent.map((chat) => (
          <button key={chat.id} className={chat.id === status.chat_id ? "active" : ""} disabled={blocked} title={chat.title} onClick={() => openChat(chat)}>
            {chat.title}
          </button>
        ))}
        {recent.length === 0 && <p>Your chats appear here.</p>}
      </div>

      <div className="safety">
        <strong>Safety:</strong> delete, clear, overwrite and scripts always ask you first. Unanswered requests are denied after 120 s.
      </div>
    </aside>
  );
}
