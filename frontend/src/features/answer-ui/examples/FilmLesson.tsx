import { useState } from "react";
import { storyboard } from "./storyboard";
import "./film.css";

const endings = [
  ["她把伞留给后来的人", "她把伞挂在长椅靠背上，伞柄朝向入口。这个动作让路过的人更容易拿到它。", "如果镜头拍到她回头寻找伞，这个解释还站得住吗？"],
  ["她还会回来", "开场时，她用伞占住了身边的座位。结尾她的伞仍挂在这张长椅上，像是替她保留了这个位置。", "哪一个镜头能区分她的约定和观众的愿望？"],
];

function pages(ending: number) {
  return [
    ["末班车后", "一把红伞为什么留在站台？", "原创短片分镜。先看画面，再决定你更相信哪一种结局。"],
    ["空座位留给谁？", "开场，林夏坐在站台长椅的一端，把红伞横放在身边。每当有人走近，她都抬头看一眼。", "换成面部特写，观众还能看见那个空位吗？"],
    ["声音先把人带走了", "列车进站，红伞挡在车窗前。脚步声渐远，随后车门合上。观众只听见有人离开。", "我们听到了脚步，画面却没有交代林夏是否上了车。"],
    ["红伞换了位置", "列车驶远，画面回到开场的机位。伞从座位移到靠背，伞柄朝向入口，两个座位都空了。", "比较两次构图。谁移动了伞？哪一种解释还缺少证据？"],
    endings[ending],
  ];
}

export default function FilmLesson({ onDraft }: { onDraft: (text: string) => void }) {
  const [index, setIndex] = useState(0);
  const [ending, setEnding] = useState(0);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(false);
  const deck = pages(ending);
  const [title, body, note] = deck[index];
  async function download() {
    setBusy(true);
    setError(false);
    try {
      const { exportFilm } = await import("./filmExport");
      await exportFilm(deck);
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }
  return <section className="film" aria-label="末班车后分镜解读">
    <div className="film-stage">
      <img src={storyboard(index)} alt={index === 1 ? "林夏坐在长椅上，伞平放在身旁" : index === 2 ? "列车驶过，红伞挂在靠背上" : "列车驶入雨雾，红伞挂在站台空椅上"} />
      <article aria-live="polite">
        <small>原创短片分镜　{index + 1} / {deck.length}</small>
        <h3>{title}</h3>
        <p>{body}</p>
        <p className="film-note">{note}</p>
        {index === 4 && <div>切换结局解读，下载时保留所选版本
          <div className="film-actions">{["留给别人","还会回来"].map((label, i) =>
            <button type="button" key={label} disabled={busy} aria-pressed={ending === i} onClick={() => setEnding(i)}>{label}</button>)}</div>
        </div>}
      </article>
    </div>
    <nav className="film-actions" aria-label="分镜导航">
      <button type="button" disabled={!index} onClick={() => setIndex(index - 1)}>上一页</button>
      {deck.map(([heading], i) => <button key={i} type="button" aria-label={"第"+(i+1)+"页 "+heading}
        aria-current={index === i ? "page" : undefined} onClick={() => setIndex(i)}>{i+1}</button>)}
      <button type="button" disabled={index === deck.length-1} onClick={() => setIndex(index + 1)}>下一页</button>
    </nav>
    <div className="film-actions">
      <button type="button" className="film-save" disabled={busy} onClick={download}>{busy ? "正在生成…" : "下载 PPTX"}</button>
      <button type="button" onClick={() => onDraft("原创分镜《末班车后》第"+(index+1)+"页，"+title+"。"+body+"\n"+note+"请结合分镜分析。")}>追问本页（填入草稿）</button>
    </div>
    {error && <p role="alert">未能生成演示文稿，请重试。当前页和结局已保留。</p>}
  </section>;
}
