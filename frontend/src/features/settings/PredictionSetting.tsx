import { useSyncExternalStore } from "react";

const key = "study-agent:composer-prediction:v1";
let fallback: boolean | undefined;

function read() {
  if (fallback !== undefined) return fallback;
  try { return localStorage.getItem(key) !== "off"; }
  catch { return true; }
}

function subscribe(notify: () => void) {
  const sync = (event: StorageEvent) => {
    if (event.key !== null && event.key !== key) return;
    fallback = undefined;
    notify();
  };
  window.addEventListener(key, notify);
  window.addEventListener("storage", sync);
  return () => {
    window.removeEventListener(key, notify);
    window.removeEventListener("storage", sync);
  };
}

function update(on: boolean) {
  try {
    localStorage.setItem(key, on ? "on" : "off");
    fallback = undefined;
  } catch { fallback = on; }
  window.dispatchEvent(new Event(key));
}

export function usePredictionEnabled() {
  return useSyncExternalStore(subscribe, read, () => true);
}

export function PredictionSetting() {
  const enabled = usePredictionEnabled();
  return <label className="toggle-row">
    <input type="checkbox" checked={enabled} onChange={event => update(event.target.checked)} />
    <span>预测下一句与输入补全</span>
  </label>;
}
