// The top bar of the non-chat pages: the sidebar button (when the sidebar is hidden), the page
// title, and the page's actions.

import type { ReactNode } from "react";

import { SidebarToggle } from "./SidebarToggle";

export function PageHeader({
  title,
  subtitle,
  actions,
}: {
  title: string;
  subtitle?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <header className="flex min-h-[58px] flex-wrap items-center gap-x-3 gap-y-2 px-3 py-2.5 sm:px-4">
      <SidebarToggle />
      <div className="min-w-0 flex-1 px-1">
        <h1 className="truncate text-[16px] font-medium">{title}</h1>
        {subtitle && (
          <p className="truncate text-[13px] text-text-secondary">{subtitle}</p>
        )}
      </div>
      {actions && (
        <div className="flex shrink-0 items-center gap-2">{actions}</div>
      )}
    </header>
  );
}
