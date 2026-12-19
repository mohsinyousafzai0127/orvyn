// RichText: shows Orvyn's answer with **bold**, `code` and bullet lines, without using raw HTML
// (so text from the AI can never inject anything into the page).
function inline(line, keyBase) {
  // split keeps the matches, e.g. "a **b** c" -> ["a ", "**b**", " c"]
  return line.split(/(\*\*[^*]+\*\*|`[^`]+`)/g).map((part, i) => {
    const key = `${keyBase}-${i}`;
    if (part.startsWith("**") && part.endsWith("**") && part.length > 4) return <strong key={key}>{part.slice(2, -2)}</strong>;
    if (part.startsWith("`") && part.endsWith("`") && part.length > 2) return <code key={key}>{part.slice(1, -1)}</code>;
    return part;
  });
}

export default function RichText({ text }) {
  const lines = (text || "").split("\n");
  return (
    <div className="rich">
      {lines.map((line, i) => {
        const bullet = line.match(/^\s*[-*]\s+(.*)/);
        if (bullet) return <div key={i} className="bullet">• {inline(bullet[1], i)}</div>;
        if (!line.trim()) return <div key={i} className="gap" />;
        return <div key={i}>{inline(line.replace(/^#+\s*/, ""), i)}</div>;
      })}
    </div>
  );
}
