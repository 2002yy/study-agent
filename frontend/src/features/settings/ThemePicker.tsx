import { createContext, useContext, useEffect, useId, useState } from "react";
import "../reading/workspaceTheme.css";

const choices = [
  ["sky", "蓝白"],
  ["night", "深色"],
  ["jade", "翡翠"],
  ["system", "跟随系统"],
] as const;
type Preference = typeof choices[number][0];
export type WorkspaceTheme = Exclude<Preference, "system">;
const key = "study-agent:theme:v1";
const darkQuery = "(prefers-color-scheme: dark)";

function readPreference(): Preference {
  try {
    const saved = localStorage.getItem(key);
    return choices.find(([value]) => value === saved)?.[0] ?? "sky";
  } catch { return "sky"; }
}

export function useWorkspaceTheme() {
  const [preference, setPreference] = useState(readPreference);
  const [temporary, setTemporary] = useState(false);
  const [dark, setDark] = useState(() => window.matchMedia?.(darkQuery).matches ?? false);

  useEffect(() => {
    function sync(event: StorageEvent) {
      if (event.key !== key && event.key !== null) return;
      try {
        if (event.storageArea !== window.localStorage) return;
      } catch { return; }
      setPreference(readPreference());
      setTemporary(false);
    }
    window.addEventListener("storage", sync);
    return () => window.removeEventListener("storage", sync);
  }, []);

  useEffect(() => {
    if (!window.matchMedia) return;
    const media = window.matchMedia(darkQuery);
    const update = () => setDark(media.matches);
    update();
    media.addEventListener("change", update);
    return () => media.removeEventListener("change", update);
  }, []);

  function choose(value: Preference) {
    setPreference(value);
    try {
      localStorage.setItem(key, value);
      setTemporary(false);
    } catch { setTemporary(true); }
  }
  const theme: WorkspaceTheme = preference === "system" ? (dark ? "night" : "sky") : preference;
  return { theme, preference, choose, temporary };
}

export const ThemeContext = createContext<ReturnType<typeof useWorkspaceTheme> | null>(null);

export function ThemePicker() {
  const settings = useContext(ThemeContext);
  const group = useId();
  if (!settings) return null;
  return <fieldset className="theme-picker">
    <legend>界面主题</legend>
    <div>
      {choices.map(([value, name]) => <label key={value}>
        <input type="radio" name={group} value={value} checked={settings.preference === value}
          onChange={() => settings.choose(value)} />
        {name}
      </label>)}
    </div>
    {settings.temporary && <small role="status">无法保存，仅本页生效</small>}
  </fieldset>;
}
