// Welcome: shown while the chat is empty, with example requests you can click.
const EXAMPLES = {
  blender: [
    "Add a red table and two chairs around it",
    "Build a small house with a blue roof",
    "Make a goblet and a lamp next to it",
  ],
  unity: [
    "Make a Chameleon Gate game with red, green and blue gates",
    "Make a Match the Colour game",
    "Add a yellow cube on a grey floor",
  ],
};

export default function Welcome({ app, onPick, disabled }) {
  return (
    <div className="welcome">
      <h2>What should we build?</h2>
      <p>
        Orvyn is connected to <strong>{app === "unity" ? "Unity" : "Blender"}</strong>. Type a request below
        or try one of these:
      </p>
      <div className="chips">
        {EXAMPLES[app].map((text) => (
          <button key={text} className="chip" disabled={disabled} onClick={() => onPick(text)}>
            {text}
          </button>
        ))}
      </div>
    </div>
  );
}
