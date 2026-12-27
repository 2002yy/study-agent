import { useEffect, useRef, useState } from "react";
import { completeDraft } from "../../api";
import { usePredictionEnabled } from "../settings/PredictionSetting";
import type { ChatMessage } from "../../types";

const privateText = /密码|验证码|密钥|口令|token|password|secret|api.?key|bearer|https?:\/\/|@|[\d -]{6,}|[a-z0-9_-]{24,}|[\x00-\x1f]|授权|同意|确认|付款|支付|转账|删除|批准|购买|发布|发送给|执行命令|[<>{}\[\]]/i;

export function localSuffix(input: string, messages: ChatMessage[]) {
  const recent = messages.slice(-12);
  const answer = recent[recent.length - 1]?.content ?? "";
  if (!input && /^(不客气|不用谢|再见|好的|晚安|很高兴能帮到你)[！。!\s]*$/.test(answer.trim())) return "";
  // Learn phrasing, never replay arbitrary messages or quoted material in the editor.
  const starts = recent.reverse().flatMap(m => {
    if (m.role !== "user" || m.transient || (m.turnStatus && m.turnStatus !== "completed")) return [];
    return m.content.match(/^(?:麻烦你|请你|能否|可以帮我|能不能|请帮我|帮我|请)/)?.[0] ?? [];
  });
  // Only select fixed prompts. Never interpolate names, excerpts or draft text.
  const question = recent.find(m => m.role === "user" && !m.transient &&
    (!m.turnStatus || m.turnStatus === "completed"))?.content ?? "";
  const topic = question + "\n" + answer;
  const contextual = [
    ...(/边界|区间|范围/.test(topic) && /缩小|收缩|折半|左右端点/.test(answer)
      ? ["能用一组数字演示每一步的区间变化吗？", "左右边界分别在什么时候更新？"] : []),
    ...(/报错|异常|bug/i.test(question) && /修复|修改|代码|错误/.test(answer)
      ? ["怎么验证这个修改确实修好了问题？"] : []),
    ...(/比较|对比|怎么选/.test(question) && /方案|优点|缺点|成本/.test(answer)
      ? ["哪种方案更适合我的需求，为什么？"] : []),
    ...(/来源|研究|依据/.test(question) && /证据|来源|数据/.test(answer)
      ? ["哪些结论有原始数据支持？"] : []),
  ];
  const actions = [
    ...(/代码|函数|编程|算法|查找|```/.test(answer) ? ["写一个运行示例", "分析一下时间复杂度"] : []),
    ...(/方案|设计|实现/.test(answer) ? ["继续设计", "比较一下这几个方案"] : []),
    ...(/来源|资料|研究/.test(answer) ? ["核对一下原文"] : []),
    "举个例子", "画图解释一下", "总结一下重点", "换个角度解释一下",
  ];
  const options = [
    ...contextual,
    ...Array.from(new Set(starts)).flatMap(start => actions.map(action =>
      start + action + (/^(能|可以)/.test(start) ? "？" : ""))),
    ...(/代码|函数|编程|算法|查找|```/.test(answer) ? ["用 Python 实现一下", "这段代码怎么运行？", "时间复杂度是多少？"] : []),
    ...(/方案|设计|实现/.test(answer) ? ["继续设计", "怎么实现？", "比较一下这几个方案"] : []),
    ...(/来源|资料|研究/.test(answer) ? ["这些来源可靠吗？", "帮我核对一下原文"] : []),
    "能不能举个例子？", "能不能画图解释一下？", "再举一个例子", "换个角度解释一下",
    "给我一道类似的练习题", "用更简单的话解释一下", "继续讲下去", "帮我总结一下重点",
  ];
  return options.find(s => s.startsWith(input) && s.length > input.length &&
    (input || !recent.some(m => m.role === "user" && m.content.trim() === s)) &&
    s.length <= input.length + 30)?.slice(input.length) ?? "";
}

export function useDraftCompletion(input: string, messages: ChatMessage[], session: string | undefined, enabled: boolean) {
  const last = messages[messages.length - 1];
  const turn = last?.turnId;
  const [remoteSession, setRemote] = useState<string>();
  const [offline, setOffline] = useState(false);
  const [edited, setEdited] = useState("");
  const [composing, setComposing] = useState(false);
  const [dismissed, setDismissed] = useState("");
  const [predictions, setPredictions] = useState<{key:string; items:string[]}>({key:"", items:[]});
  const [cached, setCached] = useState({key: "", prefix: "", text: ""});
  const slots = useRef({key: "", count: 0});
  const key = JSON.stringify([session, turn]);
  const predictionsEnabled = usePredictionEnabled();
  const remote = predictionsEnabled && !!session && session === remoteSession;
  const empty = input === "";
  const active = predictionsEnabled && enabled && !composing && edited === input && input.length <= 160 &&
    (empty ? !!session && !!turn && last?.turnStatus === "completed" && !!last.content.trim() &&
      dismissed !== key : !!input.trim()) &&
    !privateText.test(input) && last?.role === "assistant" && !last.transient &&
    (!last.turnStatus || last.turnStatus === "completed");
  const candidates = remote && predictions.key === key ? predictions.items : [];
  const match = candidates.find(s => s.startsWith(input));
  const suffix = !active ? "" : match ? match.slice(input.length) :
    remote && cached.key === key && input.startsWith(cached.prefix) && cached.text.startsWith(input)
      ? cached.text.slice(input.length) : localSuffix(input, messages);

  useEffect(() => { setRemote(undefined); setOffline(false); setComposing(false); }, [session]);
  useEffect(() => {
    if (!predictionsEnabled) { setRemote(undefined); setOffline(false); }
  }, [predictionsEnabled]);
  useEffect(() => { setPredictions({key:"", items:[]}); setDismissed(""); }, [key, remote]);
  useEffect(() => { setEdited(""); setCached({key: "", prefix: "", text: ""}); }, [key, enabled, remote]);
  useEffect(() => {
    if (!remote || !active || !session || !turn || offline) return;
    if (!empty && (suffix || match || input.trim().length < 4 ||
        (cached.key === key && cached.text === input))) return;
    if (slots.current.key !== key) slots.current = {key, count: 0};
    if (slots.current.count >= (empty ? 1 : 2)) return;
    const controller = new AbortController();
    let deadline: number;
    const timer = window.setTimeout(async () => {
      deadline = window.setTimeout(() => controller.abort(), empty ? 4200 : 1500);
      try {
        const result = await completeDraft(session, turn, input, ++slots.current.count, controller.signal);
        if (controller.signal.aborted) return;
        if (!result.available) setOffline(true);
        else if (empty) {
          const items = (result.candidates ?? []).filter(s =>
            typeof s === "string" && s.trim() && s.length <= 30 && !privateText.test(s));
          setPredictions({key, items:items.slice(0, 5)});
        } else if (result.suffix && result.suffix.length <= 30 && !privateText.test(input + result.suffix)) {
          setCached({key, prefix: input, text: input + result.suffix});
        }
      } catch {
        // A stale or failed prediction must never affect sending.
      } finally { window.clearTimeout(deadline); }
    }, empty ? 150 : 600);
    return () => { window.clearTimeout(timer); window.clearTimeout(deadline); controller.abort(); };
  }, [key, remote, active, suffix, session, turn, input, offline, cached, empty, match]);

  return {suffix, predictionsEnabled, remote, offline, toggle: (on: boolean) => {
    setOffline(false);
    setRemote(on ? session : undefined);
  }, escape: () => {
    setDismissed(key);
    setEdited("");
  }, setComposing, dismiss: () => setEdited(""), edit: (el: HTMLTextAreaElement) => {
    setEdited(el.selectionStart === el.value.length ? el.value : "");
  }};
}
