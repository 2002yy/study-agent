export type Platform = "B 站" | "知乎";
export type Feed = { platform: Platform; topic: string; id: string };

// Only an explicit, single-purpose composer instruction can open a feed.
// Never derive a search from assistant text, a quote, an attachment or a URL.
export function feedCommand(input: string): {platform: Platform; topic: string} | null {
  const text = input.trim();
  if (/[\r\n?？;；]|:\/\//.test(text) || text.length > 150) return null;
  if (!/^(?:@?大肥鱼|请|你|给我|帮我|打开|进入|在|去|到|上)/u.test(text)) return null;
  const match = /^(?:@?大肥鱼[，,：:、\s]*)?(?:你|请你?|帮我|给我|去|在|到|先|\s){0,8}(?:打开|进入|上)?\s*(b\s*站|哔哩哔哩|bilibili|知乎)[，,\s]*(?:帮我|给我|开始)?(刷一刷|刷一下|刷点|刷些|刷个|刷|看看|看点|看一下|播放|搜一下|搜索|搜|看)\s*(.*)$/iu.exec(text);
  if (!match || (match[1] === "知乎" && match[2] === "播放")) return null;
  const topic = match[3].replace(/[。！!]+$/u, "").trim();
  if (!topic || topic.length > 100 || /[，,。！]|(?:吗|呢|么)$|然后|顺便|并且|帮我总结|给我总结/u.test(topic)) return null;
  if (/^(?:什么|怎么|为啥|为什么)|好不好|有什么|会不会|能不能|可不可以/u.test(topic)) return null;
  return {platform:match[1] === "知乎" ? "知乎" : "B 站", topic};
}

export function feedStep(input: string, platform: Platform): 1 | -1 | null {
  if (platform === "知乎") {
    const step = /^(?:@?大肥鱼[，,：:\s]*)?换?(上|下)一(?:条|个|篇)(?:回答)?[。！!]?$/u.exec(input.trim());
    return step ? (step[1] === "下" ? 1 : -1) : null;
  }
  const match = /^(?:@?大肥鱼[，,：:\s]*)?(?:换|播放)?(上|下)一(?:条|个)(?:视频)?[。！!]?$/u.exec(input.trim());
  return match ? (match[1] === "下" ? 1 : -1) : null;
}
