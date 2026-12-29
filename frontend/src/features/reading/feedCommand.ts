export const platforms = {
  "B 站": {site:"bilibili", noun:"视频"}, "知乎": {site:"zhihu", noun:"回答"},
  "掘金": {site:"juejin", noun:"文章"}, GitHub: {site:"github", noun:"项目"},
  "小红书": {site:"xiaohongshu", noun:"笔记"}, YouTube: {site:"youtube", noun:"视频"},
} as const;
export type Platform = keyof typeof platforms;
export type Feed = { platform: Platform; topic: string; id: string };

// Only an explicit, single-purpose composer instruction can open a feed.
// Never derive a search from assistant text, a quote, an attachment or a URL.
export function feedCommand(input: string, active?: Feed): {platform: Platform; topic: string} | null {
  const text = input.trim();
  if (/[\r\n?？;；]|:\/\//.test(text) || text.length > 150) return null;
  if (!/^(?:@?大肥鱼|请|你|给我|帮我|打开|进入|换成|切到|在|去|到|上)/u.test(text)) return null;
  const match = /^(?:@?大肥鱼[，,：:、\s]*)?(?:你|请你?|帮我|给我|去|在|到|先|\s){0,8}(打开|进入|换成|切到|上)?\s*(b\s*站|哔哩哔哩|bilibili|知乎|掘金|稀土掘金|github|小红书|youtube|油管)(?:[，,\s]*(?:帮我|给我|开始)?(刷一刷|刷一下|刷点|刷些|刷个|刷|看看|看点|看一下|播放|搜一下|搜索|搜|看)\s*(.*)|[。！!]?)$/iu.exec(text);
  if (!match) return null;
  const [,action,site,verb,keyword] = match;
  const name = site.toLowerCase();
  const platform: Platform = name === "知乎" || name === "小红书" ? name :
    name.endsWith("掘金") ? "掘金" : name === "github" ? "GitHub" :
    name === "youtube" || name === "油管" ? "YouTube" : "B 站";
  if (!verb) return active && (action === "换成" || action === "切到") ? {platform,topic:active.topic} : null;
  if (verb === "播放" && platforms[platform].noun !== "视频") return null;
  const topic = keyword.replace(/[。！!]+$/u, "").trim();
  if (!topic || topic.length > 100 || /[，,。！]|(?:吗|呢|么)$|然后|顺便|并且|帮我总结|给我总结/u.test(topic)) return null;
  if (/^(?:什么|怎么|为啥|为什么)|好不好|有什么|会不会|能不能|可不可以/u.test(topic)) return null;
  return {platform,topic};
}

export function feedStep(input: string, platform: Platform): 1 | -1 | null {
  if (platforms[platform].noun !== "视频") {
    const step = /^(?:@?大肥鱼[，,：:\s]*)?换?(上|下)一(?:条|个|篇)(回答|文章|项目|笔记)?[。！!]?$/u.exec(input.trim());
    if (step?.[2] && step[2] !== platforms[platform].noun) return null;
    return step ? (step[1] === "下" ? 1 : -1) : null;
  }
  const match = /^(?:@?大肥鱼[，,：:\s]*)?(?:换|播放)?(上|下)一(?:条|个)(?:视频)?[。！!]?$/u.exec(input.trim());
  return match ? (match[1] === "下" ? 1 : -1) : null;
}
