import fontStacks from "../../fontStacks.css?raw";

// Styles live inside the opaque child frame. Keep specificity low so custom
// documents retain their own layout, palette and control geometry.
export const INTERACTIVE_THEME = `
  ${fontStacks}
  :where(code, pre, kbd, samp) { font-family:var(--font-mono); }
  :root {
    --sa-ink:#21354b; --sa-muted:#54677b; --sa-line:#dce5ee;
    --sa-blue:#345d8a; --sa-green:#17634d;
    color-scheme:light; accent-color:var(--sa-blue);
    font:15px/1.65 var(--font-interface);
    font-variant-numeric:tabular-nums; color:var(--sa-ink); background:white;
  }
  :where(button) {
    padding:6px 13px; border:1px solid var(--sa-line); border-radius:10px;
    background:white; color:var(--sa-ink);
  }
  :where(button:not(:disabled):hover) { background:#eff4fa; }
  :where(button:disabled) { cursor:default; color:#697b8e; background:#f3f6f9; }
  :where(input[type=range]) { cursor:pointer; }
  :where(.sa-primary) { background:var(--sa-green); color:white; border-color:transparent; }
  :where(.sa-primary:not(:disabled):hover) { background:#13533e; }
  :where(.sa-pair) {
    display:grid; grid-template-columns:repeat(auto-fit,minmax(min(100%,245px),1fr)); gap:12px;
  }
  :where(.sa-panel,.sa-pair > pre) {
    padding:clamp(12px,2.5vw,18px); border-radius:14px; border:1px solid var(--sa-line);
    background:#f6f9fc; min-width:0; margin:0;
  }
  :where(.sa-pair > pre) {
    display:grid; align-content:center; overflow:auto; white-space:pre-wrap;
    font:16px/1.6 var(--font-mono); color:#254363;
    border:none; background:#f3f6fa; counter-reset:line;
  }
  :where(.sa-pair > pre > span,.sa-pair > pre > mark) { padding:6px 12px; counter-increment:line; }
  :where(.sa-pair > pre > span,.sa-pair > pre > mark)::before {
    content:counter(line); color:#63768a; font-size:14px; margin-right:clamp(20px,4vw,40px);
  }
  :where(.sa-pair > pre > mark) { background:#dce8fa; color:#163f75; border-radius:6px; box-shadow:inset 3px 0 #4678ba; }
  :where(.sa-panel:has(.sa-trace),.sa-axis) {
    background-color:#f2f8f5;
    background-image:radial-gradient(#cfdfd9 .75px,transparent .85px);
    background-size:14px 14px; background-position:center; border-color:transparent;
  }
  :where(.sa-equation) { display:flex; align-items:baseline; justify-content:space-between; gap:10px; flex-wrap:wrap; }
  :where(.sa-equation > span) { color:#426758; font-size:14px; font-variant-numeric:tabular-nums; }
  :where(.sa-axis) {
    background-image:radial-gradient(#cbded9 .7px,transparent .85px),linear-gradient(0deg,#eff7f3,#f6faf9);
    background-size:14px 14px,100% 100%;
  }
  :where(.sa-trace) {
    display:flex; justify-content:space-evenly; align-items:end;
    height:64px; margin-top:24px; border-bottom:1px solid #bdcfc7;
  }
  :where(.sa-trace > span) {
    display:flex; justify-content:center; align-items:start;
    background:#a9cfc0; color:#235544; font-size:14px;
    width:17%; max-width:52px; border-radius:6px 6px 0 0;
    line-height:20px;
  }
  :where(.sa-trace > span > span) { transform:translateY(-110%); }
  :where(.sa-trace > span[aria-current]) {
    background:linear-gradient(#389f81,#196e56); box-shadow:inset 0 1px #5db79f;
    font-weight:600;
  }
  :where(.sa-axis > div) {
    display:grid; grid-template-columns:1fr 1fr 1fr;
    margin:-8px auto 0; font-size:14px; color:#475e59;
    text-align:center;
  }
  :where(.sa-axis > div span:first-child) { justify-self:start; margin-left:30%; transform:translateX(-50%); }
  :where(.sa-axis > div span:last-child) { justify-self:end; margin-right:30%; transform:translateX(50%); }
  :where(.sa-measure) { display:flex; align-items:center; flex-wrap:wrap; gap:4px 22px; margin-top:12px; }
  :where(.sa-panel small) { display:block; font-size:14px; color:var(--sa-muted); margin-bottom:6px; }
  :where(.sa-panel svg) { display:block; width:100%; height:auto; }
  :where(.sa-panel.sa-axis > svg,.sa-panel.sa-axis > div) {
    width:min(100%,628px); margin-inline:auto;
  }
  :where(.sa-panel output) { font-size:clamp(16px,2.6vw,20px); font-weight:600; color:var(--sa-green); }
  :where(.sa-actions) { display:flex; flex-wrap:wrap; align-items:center; gap:8px; margin-top:14px; }
  :where(.sa-actions > .sa-count) { margin-right:auto; color:var(--sa-muted); font-size:14px; }
  :where(.sa-actions button,.sa-primary) { min-width:42px; min-height:42px; }
  :where(.sa-note) {
    display:block; border-radius:12px; margin:12px 0; padding:10px 14px;
    background:#eef6f2; color:var(--sa-green);
  }
  :where(body:has(.sa-panel,.sa-pair,.sa-note,.sa-actions) label) {
    display:flex; flex-wrap:wrap; align-items:center; gap:4px 14px; margin-top:10px;
  }
  :where(.sa-measure label) { margin:0; flex:1 1 230px; }
  :where(.sa-measure button) { min-width:100px; margin-left:auto; background:#eef6f2; color:#1a684f; border-color:#d5e5dc; }
  @media(max-width:620px) {
    :where(.sa-measure) { gap:6px; }
    :where(.sa-measure label) { flex-basis:100%; }
    :where(.sa-measure button,.sa-measure .sa-note) { font-size:14px; }
  }
  :where(.sa-measure .sa-note) { margin:0; font-weight:600; background:transparent; padding:4px 0; }
  :where(body:has(.sa-panel,.sa-pair,.sa-note,.sa-actions) input[type=range]) {
    min-height:42px; min-width:0; flex:1 1 140px; margin:0;
  }
  @media(max-width:320px) {
    :where(.sa-actions) { gap:6px; }
    :where(.sa-actions button) { padding-inline:8px; font-size:14px; }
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
