// The list of keyboard shortcuts ("?").

import { modKey } from "../../lib/storage";
import { Dialog } from "../ui/Dialog";

const SHORTCUTS: [string, string][] = [
  [modKey("K"), "Search chats"],
  [modKey("⇧O"), "New chat"],
  [modKey("⇧S"), "Show or hide the sidebar"],
  ["/", "Write a question"],
  ["Enter", "Send (Shift Enter for a new line)"],
  ["Esc", "Stop the answer, or close the code panel"],
  ["[  ]", "Previous and next citation"],
  ["?", "These shortcuts"],
];

export function ShortcutsDialog({
  open,
  onClose,
}: {
  open: boolean;
  onClose: () => void;
}) {
  return (
    <Dialog
      open={open}
      onClose={onClose}
      title="Keyboard shortcuts"
      className="max-w-md"
    >
      <dl className="divide-y divide-border-subtle">
        {SHORTCUTS.map(([keys, action]) => (
          <div
            key={action}
            className="flex items-center justify-between gap-4 py-2.5 text-sm"
          >
            <dt className="text-text-soft">{action}</dt>
            <dd>
              <kbd className="rounded-md border border-border-default bg-base px-2 py-0.5 font-mono text-xs text-text-primary">
                {keys}
              </kbd>
            </dd>
          </div>
        ))}
      </dl>
    </Dialog>
  );
}
