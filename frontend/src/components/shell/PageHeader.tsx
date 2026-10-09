// The heading of a page that isn't a brief: its title, a line about it, and its actions.

import type { ReactNode } from "react";

export function PageHeader({
  title,
  subtitle,
  actions,
  eyebrow,
}: {
  title: string;
  subtitle?: ReactNode;
  actions?: ReactNode;
  eyebrow?: string;
}) {
  return (
    <header className="mx-auto flex w-full max-w-[1240px] flex-wrap items-end gap-x-6 gap-y-3 px-4 pb-2 pt-8 sm:px-6">
      <div className="min-w-0 flex-[1_1_420px]">
        {eyebrow && (
          <p className="mb-2 text-[13px] text-text-secondary">{eyebrow}</p>
        )}
        <h1 className="text-[28px] font-semibold leading-tight">{title}</h1>
        {subtitle && (
          <p className="mt-2 text-[15px] leading-relaxed text-text-soft">
            {subtitle}
          </p>
        )}
      </div>
      {actions && (
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          {actions}
        </div>
      )}
    </header>
  );
}
