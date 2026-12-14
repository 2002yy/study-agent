import { useState } from "react";

// Render only a static image, never mount model XML as application DOM.
function staticImage(source: string) {
  if (source.length > 60000 || /<!|<\?|&(?:#|\w+;)|url\s*\(|\\/i.test(source)) return null;
  const xml = new DOMParser().parseFromString(source, "image/svg+xml");
  const root = xml.documentElement;
  if (root.tagName !== "svg" || !root.hasAttribute("viewBox") || xml.querySelector("parsererror")) return null;
  const nodes = xml.querySelectorAll("*");
  if (nodes.length > 600) return null;
  for (const node of nodes) {
    if (!/^(svg|g|title|desc|text|tspan|rect|circle|ellipse|line|polyline|polygon|path)$/.test(node.tagName)) return null;
    for (const attr of node.getAttributeNames()) {
      if (!/^(xmlns|viewBox|width|height|x|y|dx|dy|[xy][12]|c[xy]|r[xy]?|d|points|transform|opacity|fill|stroke|stroke-width|stroke-linecap|stroke-linejoin|stroke-dasharray|font-size|font-weight|font-family|text-anchor|dominant-baseline)$/.test(attr)) return null;
    }
  }
  if (root.hasAttribute("xmlns") && root.namespaceURI !== "http://www.w3.org/2000/svg") return null;
  const markup = root.hasAttribute("xmlns") ? source : source.replace("<svg", '<svg xmlns="http://www.w3.org/2000/svg"');
  return { url: "data:image/svg+xml;charset=utf-8," + encodeURIComponent(markup),
    title: root.querySelector("title")?.textContent || "回答示意图" };
}

export function AnswerIllustration({ source }: { source: string }) {
  const [failed, setFailed] = useState(false);
  const image = staticImage(source);
  const code = <pre><code>{source}</code></pre>;
  if (!image || failed) return code;
  return <figure className="answer-illustration">
    <img src={image.url} alt={image.title} onError={() => setFailed(true)} />
    <details><summary>查看 SVG 源码</summary>{code}</details>
  </figure>;
}
