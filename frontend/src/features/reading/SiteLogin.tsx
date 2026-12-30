import { useRef, useState } from "react";
import { LogIn } from "lucide-react";
import { authHeaders } from "../../apiToken";
import { requestUuid } from "../chat/requestUuid";
import "./siteLogin.css";

import { platforms } from "./feedCommand";

const sites = Object.fromEntries(Object.entries(platforms).map(([name,value]) => [value.site,name]));
type Site = typeof platforms[keyof typeof platforms]["site"];

export function SiteLogin({site, disabled}: {site?: Site; disabled?: boolean}) {
  const [busy, setBusy] = useState(false);
  const active = useRef(false);
  const [message, setMessage] = useState("");
  async function open(key: Site) {
    if (active.current || disabled) return;
    active.current = true;
    setBusy(true);
    setMessage("请到配对浏览器的" + sites[key] + "标签页登录，完成后点 Continue。等待最多 5 分钟。");
    try {
      const base = import.meta.env.VITE_API_BASE_URL ?? "";
      const response = await fetch(base + "/runtime/site-logins", {
        method:"POST", headers:{...authHeaders(),"Content-Type":"application/json"},
        body:JSON.stringify({site:key,confirmed:true,request_id:requestUuid()}),
      });
      const data = await response.json().catch(() => null);
      if (!response.ok || !data?.outcome) {
        setMessage(typeof data?.detail === "string" ? data.detail : "未确认登录操作，请检查配对浏览器。");
      } else {
        setMessage(data.outcome === "continued"
          ? "已返回。登录状态由网站管理，请重新尝试刚才的操作。"
          : "登录页已关闭或取消，未验证登录状态。");
      }
    } catch {
      setMessage("连接中断，请先检查配对浏览器中是否已有登录页。");
    } finally {
      active.current = false;
      setBusy(false);
    }
  }
  return <div className="site-login">
    {!site && <small>在已配对的浏览器中登录官网，检索可沿用该登录状态。密码和验证码只在官网输入。</small>}
    <div>{(site ? [site] : Object.keys(sites) as Site[]).map(key =>
      <button key={key} type="button" title="在配对浏览器打开官网，手动登录"
        disabled={busy || disabled} onClick={() => void open(key)}>
        <LogIn size={15} aria-hidden="true"/>登录{sites[key]}
      </button>)}</div>
    {message && <small role="status">{message}</small>}
  </div>;
}
