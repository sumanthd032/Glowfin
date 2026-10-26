// The keyboard shortcuts ("?"), grouped by where they work.

import { modKey } from "../../lib/storage";
import { Dialog } from "../ui/Dialog";

const GROUPS: { title: string; keys: [string, string][] }[] = [
  {
    title: "Everywhere",
    keys: [
      [modKey("K"), "Command bar: ask, check, tour or jump"],
      [modKey("⇧O"), "New brief"],
      ["g  b", "Briefs"],
      ["g  t", "Tours"],
      ["g  m", "Map"],
      ["g  d", "Doc drift"],
      ["g  h", "All briefs"],
      ["g  r", "Repositories"],
      ["g  s", "Settings"],
      ["?", "These shortcuts"],
    ],
  },
  {
    title: "In a brief",
    keys: [
      ["j  k", "Next and previous claim"],
      ["o", "Read more of the file around the claim's code"],
      ["e", "Open the claim's code in your editor"],
      ["/", "Write a follow-up"],
      ["Esc", "Stop the answer"],
      ["Alt ←  →", "Previous and next tab"],
    ],
  },
  {
    title: "In a tour or a drift report",
    keys: [["j  k", "Next and previous stop or finding"]],
  },
  {
    title: "In the code drawer",
    keys: [
      ["[  ]", "Previous and next span"],
      ["Esc", "Close"],
    ],
  },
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
      className="max-w-lg"
    >
      <div className="flex flex-col gap-5">
        {GROUPS.map((group) => (
          <section key={group.title}>
            <h3 className="mb-1 text-xs text-text-secondary">{group.title}</h3>
            <dl className="divide-y divide-border-subtle">
              {group.keys.map(([keys, action]) => (
                <div
                  key={action}
                  className="flex items-center justify-between gap-4 py-2 text-sm"
                >
                  <dt className="text-text-soft">{action}</dt>
                  <dd className="shrink-0">
                    <kbd className="whitespace-pre rounded-md border border-border-default bg-base px-2 py-0.5 font-mono text-xs text-text-primary">
                      {keys}
                    </kbd>
                  </dd>
                </div>
              ))}
            </dl>
          </section>
        ))}
      </div>
    </Dialog>
  );
}
