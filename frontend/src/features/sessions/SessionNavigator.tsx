import type { ReactNode } from "react";
import { SquarePen } from "lucide-react";
import { ReadingLibraryNavigation } from "../reading/ReadingLibraryNavigation";

import type { SessionRow } from "../../types";
import { SessionNavigatorBody } from "./SessionNavigatorBody";
import {
  useSessionNavigator,
  type SessionNavigatorActions,
} from "./useSessionNavigator";

export type SessionNavigatorProps = SessionNavigatorActions & {
  sessions: SessionRow[];
  activeSessionId?: string;
  isSending?: boolean;
  onNewSession?: () => void;
  variant?: "sidebar" | "panel";
  actions?: ReactNode;
};

export function SessionNavigator({
  sessions,
  activeSessionId,
  isSending = false,
  onRestore,
  onArchive,
  onNewSession,
  onSessionChanged,
  variant = "sidebar",
  actions,
}: SessionNavigatorProps) {
  const navigator = useSessionNavigator(sessions, activeSessionId, {
    onRestore,
    onArchive,
    onSessionChanged,
  });
  const isPanel = variant === "panel";
  const body = (
    <SessionNavigatorBody
      canArchive={Boolean(onArchive)}
      isPanel={isPanel}
      isSending={isSending}
      navigator={navigator}
    />
  );

  if (isPanel) {
    return (
      <section className="panel session-navigator panel-mode" id="sessions">
        <div className="panel-header">
          <div>
            <h2 className="visually-hidden">会话历史</h2>
            <div className="workspace-sidebar-brand"><img alt="" src="/study-agent.svg" width="26" height="26"/><strong>Study Agent</strong></div>
          </div>
          {onNewSession ? (
            <button
              className="ghost-action compact"
              onClick={onNewSession}
              type="button"
            >
              <SquarePen size={14} /> 新会话
            </button>
          ) : null}
        </div>
        <ReadingLibraryNavigation/>
        {body}
        {actions}
      </section>
    );
  }

  return (
    <aside className="session-sidebar session-navigator">
      <header className="session-sidebar-header">
        <div className="workspace-sidebar-brand">
          <img src="/study-agent.svg" alt="" width="30" height="30" />
          <strong>Study Agent</strong>
        </div>
        <button
          className="ghost-action compact"
          aria-label="新会话" title="新对话"
          onClick={onNewSession}
          type="button"
        >
          <SquarePen size={17} /> 新对话
        </button>
      </header>
      <ReadingLibraryNavigation/>
      {body}
      {actions}
    </aside>
  );
}
