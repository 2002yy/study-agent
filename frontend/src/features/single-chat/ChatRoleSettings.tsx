import { useState } from "react";
import { PredictionSetting } from "../settings/PredictionSetting";
import { Check } from "lucide-react";
import { RoleAvatar } from "../../components/RoleAvatar";
import { roleLabel, roleOptions, roleVoices } from "../roles/roleCatalog";

export function ChatRoleSettings({ id, selectedRole, disabled, onSelect, onClose, completion, predictionOpen, onSwitch }: {
  predictionOpen: boolean;
  onSwitch: (view: "roles" | "prediction") => void;
  completion?: {remote: boolean; offline: boolean; toggle: (on: boolean) => void};
  id: string;
  selectedRole: string;
  disabled: boolean;
  onSelect: (role: string) => void;
  onClose: () => void;
}) {
  const [preview, setPreview] = useState("");
  const voice = preview || selectedRole;
  return (
    <section className="chat-role-settings" id={id} aria-label={predictionOpen ? "预测设置" : "对话角色设置"}
      onKeyDown={event => {
        if (event.key === "Escape") { event.preventDefault(); onClose(); }
      }}>
      <div className="chat-role-settings-heading">
        <span>{predictionOpen ? "预测设置" : "下一条由谁回复？"}</span>
        {!predictionOpen && <button type="button" disabled={disabled} aria-pressed={selectedRole === "auto"}
          onClick={() => onSelect("auto")}>{selectedRole === "auto" && <Check size={14} aria-hidden/>}自动</button>}
        <button type="button" onClick={() => onSwitch(predictionOpen ? "roles" : "prediction")}>
          {predictionOpen ? "返回角色选择" : "预测设置"}
        </button>
      </div>
      {!predictionOpen ? <>
      <div className="chat-role-options" role="group" aria-label="选择对话角色">
        {roleOptions.filter(([role]) => role !== "auto").map(([role, label]) => (
          <button key={role} data-role={role} type="button" disabled={disabled} aria-pressed={selectedRole === role}
            aria-label={label} aria-description={roleVoices[role]}
            onPointerEnter={event => { if (event.pointerType !== "touch") setPreview(role); }}
            onPointerLeave={() => setPreview("")} onFocus={() => setPreview(role)} onBlur={() => setPreview("")}
            onClick={() => onSelect(role)}>
            <RoleAvatar roleId={role} fallback="assistant"/>
            <span>{label}</span>
          </button>
        ))}
      </div>
      <p className="chat-role-hint">{voice !== "auto" && <strong>{roleLabel(voice)} · </strong>}{roleVoices[voice]}</p>
      </> : <div className="prediction-controls">
        <PredictionSetting />
        <small>总开关，刷新后保留。关闭后，此浏览器的所有对话停止预测。</small>
        {completion && <>
          <label>
            <input type="checkbox" checked={completion.remote} disabled={disabled}
              onChange={event => completion.toggle(event.target.checked)} /> 本次会话动态补全
          </label>
          <small>不勾选时仅在本地预测，草稿不会外发。勾选后会将近期对话和停顿时的未发送草稿发给 DeepSeek Flash，每轮最多两次，可能收费。刷新或切换对话后自动关闭。</small>
          {completion.offline && <strong>服务或预算不可用，当前仅本地补全。</strong>}
        </>}
      </div>}
    </section>
  );
}
