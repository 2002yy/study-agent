// Read only text shown in our saved-page reader. Never inspect a third-party frame.
export function visiblePassage(body: HTMLElement) {
  const viewport = body.getBoundingClientRect();
  const parts: string[] = [];
  let start = 0;
  let end = 0;
  let remaining = 4000;
  for (const row of body.querySelectorAll<HTMLElement>(".document-text-line[data-line]")) {
    const rect = row.getBoundingClientRect();
    if (rect.bottom <= viewport.top) continue;
    if (rect.top >= viewport.bottom || !remaining) break;
    const span = row.lastElementChild;
    const text = span?.textContent ?? "";
    if (!text.trim() || !span) continue;
    let from = 0;
    let to = text.length;
    if (rect.top < viewport.top || rect.bottom > viewport.bottom) {
      // A single paragraph may span several screens. Locate the visible
      // wrapped rows without sending the rest of that paragraph.
      const node = span.firstChild;
      if (node?.nodeType !== Node.TEXT_NODE) continue;
      const range = document.createRange();
      const offsetAt = (edge: number) => {
        let low = 0, high = text.length;
        while (low < high) {
          const mid = Math.floor((low + high) / 2);
          range.setStart(node, mid);
          range.setEnd(node, mid + 1);
          const box = range.getBoundingClientRect();
          if (box.top + box.height / 2 < edge) low = mid + 1;
          else high = mid;
        }
        return low;
      };
      if (rect.top < viewport.top) from = offsetAt(viewport.top);
      if (rect.bottom > viewport.bottom) to = offsetAt(viewport.bottom);
    }
    const excerpt = text.slice(from, Math.min(to, from + remaining)).trim();
    if (!excerpt) continue;
    end = Number(row.dataset.line);
    if (!start) start = end;
    parts.push(excerpt);
    remaining = Math.max(0, remaining - excerpt.length - 1);
  }
  return { text: parts.join("\n"), start, end };
}
