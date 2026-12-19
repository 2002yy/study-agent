// Styles live inside the opaque child frame. Keep specificity low so custom
// documents retain their own layout, palette and control geometry.
export const INTERACTIVE_THEME = `
  :root {
    --sa-ink:#21354b; --sa-muted:#54677b; --sa-line:#dce5ee;
    --sa-blue:#2c5993; --sa-green:#206650;
    color-scheme:light; accent-color:var(--sa-blue);
    font:15px/1.65 "Segoe UI","PingFang SC","Microsoft YaHei",system-ui,sans-serif;
    font-variant-numeric:tabular-nums; color:var(--sa-ink); background:white;
  }
  :where(button) {
    padding:6px 13px; border:1px solid var(--sa-line); border-radius:10px;
    background:white; color:var(--sa-ink);
  }
  :where(button:not(:disabled):hover) { background:#eff4fa; }
  :where(button:disabled) { cursor:default; color:#697b8e; background:#f3f6f9; }
  :where(input[type=range]) { cursor:pointer; }
  :where(.sa-primary) { background:var(--sa-blue); color:white; border-color:transparent; }
  :where(.sa-primary:not(:disabled):hover) { background:#214571; }
  :where(.sa-pair) {
    display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,245px),1fr)); gap:12px;
  }
  :where(.sa-panel,.sa-pair > pre) {
    padding:clamp(12px,2.5vw,18px); border-radius:14px; border:1px solid var(--sa-line);
    background:#f6f9fc; min-width:0; margin:0;
  }
  :where(.sa-pair > pre) {
    display:grid; align-content:center; overflow:auto; white-space:pre-wrap;
    font:15px/1.6 "Cascadia Mono",Consolas,monospace; color:#214571;
  }
  :where(.sa-pair > pre > span,.sa-pair > pre > mark) { padding:3px 10px; }
  :where(.sa-pair > pre > mark) { background:#dbeafc; color:#194e87; border-radius:6px; }
  :where(.sa-panel small) { display:block; font-size:14px; color:var(--sa-muted); margin-bottom:6px; }
  :where(.sa-panel svg) { display:block; width:100%; height:auto; }
  :where(.sa-panel output) { font-size:clamp(16px,2.6vw,20px); font-weight:600; color:var(--sa-green); }
  :where(.sa-actions) { display:flex; flex-wrap:wrap; align-items:center; gap:8px; margin-top:14px; }
  :where(.sa-actions button,.sa-primary) { min-width:42px; min-height:42px; }
  :where(.sa-note) {
    display:block; border-radius:12px; margin:12px 0; padding:10px 14px;
    background:#eef6f2; color:var(--sa-green);
  }
  :where(body:has(.sa-panel,.sa-pair,.sa-note,.sa-actions) label) {
    display:flex; flex-wrap:wrap; align-items:center; gap:4px 14px; margin-top:10px;
  }
  :where(body:has(.sa-panel,.sa-pair,.sa-note,.sa-actions) input[type=range]) {
    min-height:42px; min-width:0; flex:1 1 140px; margin:0;
  }
  @media (forced-colors:none) {
    :where(body:has(.sa-panel,.sa-pair,.sa-note,.sa-actions) input[type=range]) {
      appearance:none; background:transparent;
    }
    :where(body:has(.sa-panel,.sa-pair,.sa-note,.sa-actions) input[type=range])::-webkit-slider-runnable-track {
      background:#d7e4f1; height:6px; border-radius:6px;
    }
    :where(body:has(.sa-panel,.sa-pair,.sa-note,.sa-actions) input[type=range])::-webkit-slider-thumb {
      appearance:none; width:18px; height:18px; margin-top:-6px; border-radius:50%;
      border:2px solid var(--sa-blue); background:white; box-shadow:0 1px 4px #234a7033;
    }
    :where(body:has(.sa-panel,.sa-pair,.sa-note,.sa-actions) input[type=range])::-moz-range-track { height:6px; background:#d7e4f1; border-radius:6px; }
    :where(body:has(.sa-panel,.sa-pair,.sa-note,.sa-actions) input[type=range])::-moz-range-thumb {
      border:2px solid var(--sa-blue); border-radius:50%; width:15px; height:15px; background:white;
    }
  }
  @media(prefers-reduced-motion:no-preference) {
    :where(.sa-actions button,.sa-primary) { transition:background .14s; }
  }
`;
