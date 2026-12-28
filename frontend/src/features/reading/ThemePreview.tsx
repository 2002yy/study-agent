import { createContext, useContext, useId, useState } from "react";
import "./themePreview.css";

const choices = [
  ["sky", "蓝白"],
  ["jade", "翡翠"],
  ["night", "深色"],
] as const;
export type WorkspaceTheme = typeof choices[number][0];
const key = "study-agent:workspace-preview:v1";

function initialTheme(): WorkspaceTheme {
  try {
    const saved = sessionStorage.getItem(key);
    return choices.find(([value]) => value === saved)?.[0] ?? "jade";
  } catch { return "jade"; }
}

export function useThemePreview() {
  const [theme, setTheme] = useState(initialTheme);
  function choose(value: WorkspaceTheme) {
    setTheme(value);
    try { sessionStorage.setItem(key, value); } catch { /* In-memory preview still works. */ }
  }
  return { theme, choose };
}

export const ThemePreviewContext = createContext<ReturnType<typeof useThemePreview> | null>(null);

export function ThemePreview() {
  const preview = useContext(ThemePreviewContext);
  const group = useId();
  if (!preview) return null;
  return <fieldset className="theme-preview">
    <legend>主题预览 <small>当前标签页</small></legend>
    <div>
      {choices.map(([value, name]) => <label key={value}>
        <input type="radio" name={group} value={value} checked={preview.theme === value}
          onChange={() => preview.choose(value)} />
        {name}
      </label>)}
    </div>
  </fieldset>;
}
