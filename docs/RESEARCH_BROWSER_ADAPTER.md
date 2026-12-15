# Browser research: reuse OpenCode Browse

## Audit decision

The existing adapter invokes the already installed and paired `browse mcp`
server's execute tool via stdio. Do not add another browser engine or extension.
Upstream: https://github.com/anomalyco/browse (README Tools, How it works, Security).

Upstream's current documented native tools include navigation, tab management,
snapshot/accessibility refs, scrolling, clicking, screenshots and script
execution. The upstream relay has newer tab identifiers; older versions
documented sessions. Study Agent's existing execute adapter closes its
agent-owned page after each invocation. The installed local version and
live native tool schemas have not been inspected in this remote development
session. Do not assume tab/session compatibility.

## Bounded read adapter

`web_read` with `mode:"browse"` can take an optional `browser_view`:

    {"scroll_steps":3,"expand_details":true,"text_offset":0}

- Scroll down at most 12 viewport steps to trigger lazy loading.
- Expand at most 30 native HTML details elements within the content scope.
- Read the rendered body at a text offset (0–200000). Use the returned
  `browser_view.next_text_offset` for a longer document.
- Return actual extracted public links, and the discussion next-page URL
  when requested. Links are navigation candidates, not read evidence.
- Each call reopens the URL and replays the requested view. Text can change
  between calls. It is not a persistent tab or a stable accessibility tree.
- The existing browser slot, timeouts, URL validation, evidence admission,
  read budget and per-view cache identity remain in effect.
- No arbitrary model-generated JavaScript, selector, form submission,
  authentication, account mutation, or challenge bypass is exposed.
  Browser scrolling and native details expansion can trigger site-defined
  behavior; they are not a guarantee of zero network side effects.

Explicit browse requests bypass platform API shortcuts. A blocked page
must not yield a successful body or candidate links.

## Local acceptance and next step

Run `browse --version`, `browse tools`, and `browse status --json` on the
actual deployment. Inspect native tool schemas for the installed version.
Validate a harmless public article and a lazy-loaded thread using the paired
browser. Check page cleanup and challenge handling. The deterministic
fixtures test the adapter contract, not the live extension.

Only after confirming the installed version should a persistent native
tab/snapshot adapter be added. Keep tab ownership scoped to a research run;
prefer DOM/accessibility evidence and use screenshots only when necessary.
Do not blindly expose the plugin's unrestricted action surface or share
logged-in page screenshots with a model by default.
