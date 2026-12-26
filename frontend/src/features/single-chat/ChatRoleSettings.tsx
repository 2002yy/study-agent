import { useState } from "react";
import { PredictionSetting } from "../settings/PredictionSetting";
import { Check } from "lucide-react";
import { RoleAvatar } from "../../components/RoleAvatar";
import { roleLabel, roleOptions, roleVoices } from "../roles/roleCatalog";

export function ChatRoleSettings({ id, selectedRole, disabled, onSelect, onClose, completion }: {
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
    <section className="chat-role-settings" id={id} aria-label="对话角色设置"
      onKeyDown={event => {
        if (event.key === "Escape") { event.preventDefault(); onClose(); }
      }}>
      <div className="chat-role-settings-heading">
        <span>下一条由谁回复？</span>
        <button type="button" disabled={disabled} aria-pressed={selectedRole === "auto"}
          onClick={() => onSelect("auto")}>{selectedRole === "auto" && <Check size={14} aria-hidden/>}自动</button>
      </div>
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
      <PredictionSetting />
      {completion && <label className="chat-role-hint">
        <input type="checkbox" checked={completion.remote} disabled={disabled}
          onChange={event => completion.toggle(event.target.checked)} /> 本次会话动态补全
        <br/>空输入时用近期对话预测下一句，打字停顿时还会发送未提交的草稿给 DeepSeek Flash。每轮共最多两次，可能产生费用。
        {completion.offline && <strong> 服务或预算不可用，当前仅本地补全。</strong>}
      </label>}
    </section>
  );
}
