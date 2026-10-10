// How drift findings read in the app.

import type { DriftConfidence } from "./types";

/** What each confidence level is called, what it means, and how its label looks. */
export const CONFIDENCE: Record<
  DriftConfidence,
  { label: string; help: string; className: string }
> = {
  high: {
    label: "Certain",
    help: "Hard evidence: the commit that removed it, or a default the code sets differently. CI fails on these.",
    className: "border-[#ff9b94]/40 text-[#ffb4ae]",
  },
  medium: {
    label: "Likely",
    help: "Probably out of date, but worth a look before changing the docs. CI doesn't fail on these unless asked to.",
    className: "border-[#f0b860]/40 text-[#f5c98a]",
  },
  low: {
    label: "Possible",
    help: "The project only used this name; the docs may be about another library that still has it.",
    className: "border-border-strong text-text-secondary",
  },
};
