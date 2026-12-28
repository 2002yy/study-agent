import type { ReactNode } from "react";
import type { TypographyPreset } from "./features/settings/typographyPreference";
import type { WorkspaceTheme } from "./features/reading/ThemePreview";

export type AppShellProps = { children: ReactNode; typography?: TypographyPreset; theme?: WorkspaceTheme };

/** Pure application layout. Runtime state and feature orchestration live elsewhere. */
export default function AppShell({ children, typography = "balanced", theme = "jade" }: AppShellProps) {
  return <div className="app-shell" data-typography={typography} data-theme={theme}>{children}</div>;
}
