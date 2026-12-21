// A read returns the delay before the next check, or nothing once settled.
// Only passive observers sleep. A user-requested stop still needs confirmation.
export function pollStatus(
  signal: AbortSignal,
  read: (isClosed: () => boolean) => Promise<number | undefined>,
  mode: "observe" | "stop" = "observe",
) {
  let timer: number | undefined;
  let reading = false;
  let closed = signal.aborted;
  const hidden = () => mode === "observe" && document.visibilityState === "hidden";
  const close = () => {
    closed = true;
    window.clearTimeout(timer);
    window.removeEventListener("online", wake);
    document.removeEventListener("visibilitychange", wake);
    signal.removeEventListener("abort", close);
  };
  async function check() {
    if (closed || reading) return;
    reading = true;
    const delay = await read(() => closed);
    reading = false;
    if (closed) return;
    if (delay === undefined) close();
    else if (!hidden()) timer = window.setTimeout(wake, delay);
  }
  function wake() {
    window.clearTimeout(timer);
    if (!hidden()) void check();
  }
  if (!closed) {
    signal.addEventListener("abort", close, { once: true });
    window.addEventListener("online", wake);
    if (mode === "stop") timer = window.setTimeout(wake, 500);
    else {
      document.addEventListener("visibilitychange", wake);
      // Preserve the initial snapshot, even for a tab restored in the background.
      void check();
    }
  }
  return close;
}
