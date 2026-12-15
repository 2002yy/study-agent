# Research: sampled visual evidence (P0-A)

The official DeepSeek Flash API now supports native image input. The research
planner uses it directly when the selected model and endpoint match the
verified capability table. Other providers require an explicit opt-in.
The system never automatically changes the selected primary model.

## Enable

Official endpoint `https://api.deepseek.com/v1` (or the root endpoint) with
`deepseek-flash` automatically enables native frame inspection. The retired
aliases `deepseek-v4-flash` and `deepseek-v4-flash-vision-exp` are accepted by
the official API and map to Flash. Pro is not image-capable.

Set `WEB_RESEARCH_VISION_ENABLED=0` to disable native vision. For a different
provider/endpoint with verified image and tool-call support, use
`WEB_RESEARCH_VISION_MODEL=<provider profile>:<exact model ID>`.
A proxy does not inherit the official DeepSeek image-token accounting.

For example, a compatible local vision model named my-vision-model can be
explicitly enabled using `WEB_RESEARCH_VISION_MODEL=local:my-vision-model`.
This is an operator declaration, not a live capability probe.

## Protocol

- `video_frames` requests up to six actual JPEG samples of a public Bilibili
  video, with fractional timestamps in a maximum 60-second span. A new
  batch can be selected after the preceding batch is sent.
- The next model request contains transient image inputs with frame IDs and
  requested source times. The existing call/time/spend guards apply. The
  official DeepSeek Flash endpoint reserves at most 1024 input tokens per
  recognized image occurrence, plus the existing conservative text/schema
  bound. Other providers retain the existing character-based reservation.
  Image refusal or content filtering does not authorize a visual observation.
- `research_visual_note` records the model's visible observations and
  uncertainty, referencing only frames delivered in a successful request.
  The final answer receives that note, labelled as model interpretation of
  sampled images, not a source quote or independently verified finding.
- The durable trace keeps frame metadata, SHA-256 digests, source URL and
  observations. Raw images and temporary media are not retained. A later
  visual reinspection requires extraction again.

## Boundaries

Bilibili public video only; existing subtitle/ASR/OCR behavior is unchanged.
The native Flash adapter follows the official [Vision guide](https://api-docs.deepseek.com/guides/vision/)
and [content-filter behavior](https://api-docs.deepseek.com/guides/safety/), checked 2026-12-16.
The 1024-token image bound is not an estimate of actual usage; the existing
hard CNY caps, model allowlists, and no-retry research policy remain in force.
Sampling does not establish continuous motion, hidden actions, exact inputs,
or exact original video timestamps. The downloader may cut near a keyframe;
reported source positions are approximate. A successful provider response
shows the request was accepted, not that the model understood every pixel.
Provider support and local real-video performance need live validation.
Browser-driven visual interaction is not implemented. A separate local
visual worker is available below for text-only planners.


## Text planner + independent local vision worker (P0-B)

Keep the existing main model configuration unchanged. Set both:

```dotenv
WEB_RESEARCH_LOCAL_VISION_URL=http://127.0.0.1:8091/v1
WEB_RESEARCH_LOCAL_VISION_MODEL=<exact model ID exposed by your local server>
```

The address above is an example; the server must already be running. Only
literal HTTP loopback IPs with an explicit port and /v1 path are accepted.
If required, set WEB_RESEARCH_LOCAL_VISION_API_KEY explicitly; the worker
never inherits a main-provider API key, uses an environment proxy, follows
redirects, or falls back to an external provider. No automatic model start.

With both settings valid, video_inspect_local becomes available to the
autonomous planner. The planner selects 1–6 frame timestamps and a focused
question. The worker sends those real images to the local service, parses a
completed JSON observation, and returns provenance and uncertainty to the
planner. The result is a model interpretation of discrete samples, not a
verbatim source quote or proof of continuous motion. Raw image bytes are not
persisted or passed to the text planner.

Each delegation consumes the same research read/tool allowance and one
additional model-call slot, preserving at least one planner call. The same
send and spend authorization applies (including configured model allowlists
and conservative image-payload accounting). A cap may therefore refuse a
local call; the implementation does not exempt local servers or change hard
limits. There is no retry or paid fallback. Provider failure or malformed
output leaves an explicit gap, and the planner can pursue other sources.

This configuration has deterministic regression tests but needs acceptance
with the actual local model, GPU memory pressure and real Bilibili video.
