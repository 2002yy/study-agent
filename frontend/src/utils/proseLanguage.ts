// Han alone is ambiguous. Prefer a regional glyph set only when the text
// contains kana or Hangul. Leave direction to the browser's dir="auto".
export function proseLanguage(text: string) {
  const kana = /[\p{Script=Hiragana}\p{Script=Katakana}]/u.test(text);
  const hangul = /\p{Script=Hangul}/u.test(text);
  if (kana === hangul) return undefined;
  return kana ? "ja" : "ko";
}
