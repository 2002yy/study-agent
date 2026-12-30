/** Only official player origins may run scripts. Discard unrelated query data. */
export function videoEmbed(site: URL, playback?: { muted: boolean }) {
  if (site.protocol !== "https:" || site.port || site.username || site.password) return null;
  const { hostname, pathname, searchParams } = site;
  const seconds = /^(\d{1,7})s?$/.exec(searchParams.get("t") || searchParams.get("start") || "")?.[1];
  if (["bilibili.com", "www.bilibili.com", "m.bilibili.com"].includes(hostname)) {
    const id = /^\/video\/(BV[a-zA-Z0-9]{10})\/?$/.exec(pathname)?.[1];
    if (!id) return null;
    const query = new URLSearchParams({bvid:id, autoplay:"0", danmaku:"0"});
    if (playback) {
      query.set("autoplay", "1");
      // Keep the official player's volume preference unless quiet start was requested.
      query.set("muted", playback.muted ? "1" : "0");
    }
    const page = searchParams.get("p");
    if (page && /^[1-9]\d{0,6}$/.test(page)) query.set("p", page);
    if (seconds) query.set("t", seconds);
    return "https://player.bilibili.com/player.html?" + query;
  }
  let id;
  if (hostname === "youtu.be") id = pathname.slice(1);
  if (["www.youtube.com", "youtube.com", "m.youtube.com"].includes(hostname)) {
    id = pathname === "/watch" ? searchParams.get("v") : /^\/(?:shorts|embed)\/([^/]+)/.exec(pathname)?.[1];
  }
  if (!id || !/^[\w-]{11}$/.test(id)) return null;
  const params = new URLSearchParams();
  if (seconds) params.set("start", seconds);
  if (playback) {
    params.set("autoplay","1");
    if (playback.muted) params.set("mute","1");
  }
  return "https://www.youtube-nocookie.com/embed/" + id + (params.size ? "?" + params : "");
}

export function isDirectVideo(site: URL) {
  return site.protocol === "https:" && /\.(mp4|webm|ogv)$/i.test(site.pathname);
}
