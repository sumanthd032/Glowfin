// What one page asks another to do when it navigates there (React Router location state): the
// command palette starting a brief, a check or a tour, or the code drawer asking about a
// definition or drawing its call flow.

import type { FocusChoice } from "./types";

export interface BriefsNav {
  /** A live answer started elsewhere (its turn id), to follow until it is saved. */
  turn?: string;
  /** Run this fact-check on arrival. */
  check?: string;
  /** Focus the next question on this definition. */
  focus?: FocusChoice;
}

export interface ToursNav {
  topic?: string;
}

export interface MapNav {
  calls?: FocusChoice;
}
