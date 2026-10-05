// Opens the sidebar from a page's top bar when the sidebar is hidden.

import { PanelLeftOpen } from "lucide-react";

import { modKey } from "../../lib/storage";
import { useShell } from "../../state/shell";

export function SidebarToggle() {
  const { sidebarOpen, toggleSidebar } = useShell();
  if (sidebarOpen) return null;
  return (
    <button
      type="button"
      onClick={toggleSidebar}
      aria-label={`Open sidebar (${modKey("⇧S")})`}
      title={`Open sidebar (${modKey("⇧S")})`}
      className="icon-btn"
    >
      <PanelLeftOpen size={18} />
    </button>
  );
}
