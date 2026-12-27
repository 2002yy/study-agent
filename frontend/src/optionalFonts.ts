// Each import produces a separate local stylesheet. Within a script, the
// browser still chooses the WOFF2 subsets by unicode-range.
const scripts = [
  { match: /[\p{Script=Hiragana}\p{Script=Katakana}]/u, load: () => import("@fontsource-variable/noto-sans-jp/index.css") },
  { match: /\p{Script=Hangul}/u, load: () => import("@fontsource-variable/noto-sans-kr/index.css") },
  { match: /\p{Script=Arabic}/u, load: () => import("@fontsource-variable/noto-sans-arabic/index.css") },
  { match: /\p{Script=Hebrew}/u, load: () => import("@fontsource-variable/noto-sans-hebrew/index.css") },
  { match: /\p{Script=Devanagari}/u, load: () => import("@fontsource-variable/noto-sans-devanagari/index.css") },
  { match: /\p{Script=Thai}/u, load: () => import("@fontsource-variable/noto-sans-thai/index.css") },
];

export function watchOptionalFonts(root: HTMLElement) {
  const remaining = new Set(scripts);
  function inspect(text: string | null) {
    if (!text) return;
    for (const script of remaining) {
      if (!script.match.test(text)) continue;
      remaining.delete(script);
      // Keep platform fallbacks on a failed load. Do not retry on each
      // streamed token or contact an external font service.
      void script.load().catch(() => {});
    }
    if (!remaining.size) disconnect();
  }

  function onInput({ target }: Event) {
    if (target instanceof HTMLTextAreaElement ||
        (target instanceof HTMLInputElement && target.type !== "password")) {
      inspect(target.value);
    }
  }

  // Only examine inserted or replaced text, never rescan chat history on a
  // streaming update. Observing the body also covers dialogs in React portals.
  const observer = new MutationObserver(changes => {
    for (const change of changes) {
      if (change.type === "characterData") inspect(change.target.nodeValue);
      for (const node of change.addedNodes) inspect(node.textContent);
    }
  });
  function disconnect() {
    observer.disconnect();
    root.removeEventListener("input", onInput);
  }
  observer.observe(root, { childList: true, characterData: true, subtree: true });
  root.addEventListener("input", onInput);
  return disconnect;
}
