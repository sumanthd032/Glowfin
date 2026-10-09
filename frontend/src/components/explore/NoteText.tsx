// A tour note: `code` in the code font, and its [path:a-b] citations as small line-range buttons
// that open those lines.

const PART_RE = /(\[[^[\]\s:]+:\d+(?:-\d+)?\]|`[^`\n]+`)/;
const CITE_RE = /^\[([^[\]\s:]+):(\d+)(?:-(\d+))?\]$/;

/** A note: `code` in the code font, citations as small line-range buttons (with `onCite`). */
export function NoteText({
  text,
  onCite,
}: {
  text: string;
  onCite?: (file: string, start: number, end: number) => void;
}) {
  return (
    <>
      {text.split(PART_RE).map((part, i) => {
        const cite = CITE_RE.exec(part);
        if (cite && onCite) {
          const start = Number(cite[2]);
          const end = Number(cite[3] ?? cite[2]);
          return (
            <button
              key={i}
              type="button"
              onClick={() => onCite(cite[1], start, end)}
              title={`${cite[1]}:${start}${end !== start ? `-${end}` : ""}`}
              className="mx-0.5 inline-flex rounded-md bg-pill px-1.5 align-[1px] font-mono text-[11px] leading-[18px] text-pill-ink hover:bg-[#3a2d6b]"
            >
              {end !== start ? `L${start}-${end}` : `L${start}`}
            </button>
          );
        }
        if (part.length > 2 && part.startsWith("`") && part.endsWith("`")) {
          return (
            <code key={i} className="font-mono text-[0.92em] text-text-primary">
              {part.slice(1, -1)}
            </code>
          );
        }
        return part;
      })}
    </>
  );
}
