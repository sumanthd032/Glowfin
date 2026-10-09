// A small menu of actions: opens under (or above) its trigger, moves with the arrow keys, and
// closes on Esc, on a click outside, on scroll, or after an action. Focus returns to the
// trigger. It is positioned against the window, so a scrolling list or a dialog never clips
// it, and it flips above the trigger when there is no room below.

import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import type { CSSProperties, ReactNode } from "react";

import { cn } from "../../lib/utils";

export interface MenuItem {
  label: string;
  icon?: ReactNode;
  onSelect: () => void;
  danger?: boolean;
  disabled?: boolean;
}

interface MenuProps {
  /** Renders the trigger button; spread `props` onto it. */
  trigger: (props: {
    ref: React.Ref<HTMLButtonElement>;
    onClick: () => void;
    "aria-haspopup": "menu";
    "aria-expanded": boolean;
    "aria-controls": string;
  }) => ReactNode;
  items: MenuItem[];
  align?: "left" | "right";
  placement?: "below" | "above";
  className?: string;
}

export function Menu({
  trigger,
  items,
  align = "right",
  placement = "below",
  className,
}: MenuProps) {
  const [open, setOpen] = useState(false);
  const [style, setStyle] = useState<CSSProperties>({ visibility: "hidden" });
  const id = useId();
  const triggerRef = useRef<HTMLButtonElement>(null);
  const listRef = useRef<HTMLDivElement>(null);

  // Place the open menu beside its trigger, inside the window.
  useLayoutEffect(() => {
    if (!open) {
      setStyle({ visibility: "hidden" });
      return;
    }
    const trigger = triggerRef.current?.getBoundingClientRect();
    const menu = listRef.current;
    if (!trigger || !menu) return;
    const { width, height } = menu.getBoundingClientRect();
    const gap = 4;
    const edge = 8;
    const roomBelow = window.innerHeight - trigger.bottom - gap - edge;
    const roomAbove = trigger.top - gap - edge;
    const above =
      placement === "above"
        ? roomAbove >= height || roomAbove > roomBelow
        : roomBelow < height && roomAbove > roomBelow;
    const top = above ? trigger.top - gap - height : trigger.bottom + gap;
    const left = align === "right" ? trigger.right - width : trigger.left;
    const clampedLeft = Math.min(
      Math.max(edge, left),
      window.innerWidth - width - edge,
    );
    const clampedTop = Math.min(
      Math.max(edge, top),
      window.innerHeight - height - edge,
    );
    setStyle({ top: clampedTop, left: clampedLeft });
  }, [open, align, placement]);

  useEffect(() => {
    if (!open) return;
    listRef.current
      ?.querySelector<HTMLButtonElement>("button:not(:disabled)")
      ?.focus();
    function onPointer(event: PointerEvent) {
      const target = event.target as Node;
      if (
        !listRef.current?.contains(target) &&
        !triggerRef.current?.contains(target)
      ) {
        setOpen(false);
      }
    }
    function onScroll(event: Event) {
      if (!listRef.current?.contains(event.target as Node)) setOpen(false);
    }
    const onResize = () => setOpen(false);
    document.addEventListener("pointerdown", onPointer);
    window.addEventListener("scroll", onScroll, true);
    window.addEventListener("resize", onResize);
    return () => {
      document.removeEventListener("pointerdown", onPointer);
      window.removeEventListener("scroll", onScroll, true);
      window.removeEventListener("resize", onResize);
    };
  }, [open]);

  function close() {
    setOpen(false);
    triggerRef.current?.focus();
  }

  function onKeyDown(event: React.KeyboardEvent) {
    const buttons = [
      ...(listRef.current?.querySelectorAll<HTMLButtonElement>(
        "button:not(:disabled)",
      ) ?? []),
    ];
    const index = buttons.indexOf(document.activeElement as HTMLButtonElement);
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      close();
    } else if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const step = event.key === "ArrowDown" ? 1 : -1;
      buttons[(index + step + buttons.length) % buttons.length]?.focus();
    } else if (event.key === "Home" || event.key === "End") {
      event.preventDefault();
      (event.key === "Home"
        ? buttons[0]
        : buttons[buttons.length - 1]
      )?.focus();
    } else if (event.key === "Tab") {
      setOpen(false);
    }
  }

  return (
    <div className={cn("relative", className)}>
      {trigger({
        ref: triggerRef,
        onClick: () => setOpen((o) => !o),
        "aria-haspopup": "menu",
        "aria-expanded": open,
        "aria-controls": id,
      })}
      {open && (
        <div
          ref={listRef}
          id={id}
          role="menu"
          onKeyDown={onKeyDown}
          style={style}
          className="animate-in fixed z-50 max-h-[calc(100vh-1rem)] min-w-[11rem] overflow-y-auto rounded-xl border border-border-default bg-elevated p-1 shadow-xl shadow-black/40"
        >
          {items.map((item) => (
            <button
              key={item.label}
              type="button"
              role="menuitem"
              disabled={item.disabled}
              onClick={() => {
                close();
                item.onSelect();
              }}
              className={cn(
                "flex w-full items-center gap-2.5 rounded-lg px-2.5 py-2 text-left text-sm outline-none transition-colors focus:bg-muted disabled:opacity-40",
                item.danger
                  ? "text-[#ff7b72] hover:bg-danger/10 focus:bg-danger/10"
                  : "text-text-soft hover:bg-muted hover:text-text-primary",
              )}
            >
              {item.icon}
              {item.label}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
