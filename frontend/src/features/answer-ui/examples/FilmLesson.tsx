import { useState } from "react";
import { storyboard } from "./storyboard";
import "./film.css";

const endings = [
  ["回声来自自己的船", "镜头回到一艘船。相同的三次脉冲再次出现，像是信号绕过行星后折返。", "如果只是延迟回声，上一镜里的第二艘船该怎么解释？"],
  ["另一艘船在应答", "两艘飞船同时入画。远处那艘也有蓝色舷窗，三次脉冲听起来像一次有意的模仿。", "两艘船外形相同，能证明它们来自同一时代吗？"],
];

function pages(ending: number) {
  return [
    ["星环回声", "失联七年的飞船，为什么还在回答？", "一段原创科幻分镜。留意环带、舷窗和三次脉冲。"],
    ["远景藏起了比例尺", "搜救船贴着星环飞行。巨大的环带斜穿画面，右下角的小船几乎淹没在暗部里。", "如果镜头跟着飞船靠近，孤独感会怎样变化？"],
    ["三次脉冲打破寂静", "画面突然切到蓝色舷窗。接收器记录到三次等间隔脉冲，背景里看不到信号源。", "先给声音再给画面，观众会在画外寻找什么？"],
    ["第二艘船进入画面", "两扇蓝色舷窗落在画面两端。相似的轮廓让人联想到失联的姊妹船，编号却始终看不清。", "相同的外形是线索，船的身份仍是推测。"],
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
      await exportFilm(deck, ending);
    } catch {
      setError(true);
    } finally {
      setBusy(false);
    }
  }
  return <section className="film" aria-label="星环回声分镜解读">
    <div className="film-stage">
      <img src={storyboard(index, ending)} alt={"星环回声分镜，"+title} />
      <article aria-live="polite">
        <small>原创短片分镜　{index + 1} / {deck.length}</small>
        <h3>{title}</h3>
        <p>{body}</p>
        <p className="film-note">{note}</p>
        {index === 4 && <div>切换结局解读，下载时保留所选版本
          <div className="film-actions">{["延迟回声","他船应答"].map((label, i) =>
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
      <button type="button" onClick={() => onDraft("原创分镜《星环回声》第"+(index+1)+"页，"+title+"。"+body+"\n"+note+"请结合分镜分析。")}>追问本页（填入草稿）</button>
    </div>
    {error && <p role="alert">未能生成演示文稿，请重试。当前页和结局已保留。</p>}
  </section>;
}
