// Shared syntax-highlighting setup: the Prism language names for the server's language ids, and
// the One Dark token colours on Glowfin's surfaces.

import { oneDark } from "react-syntax-highlighter/dist/esm/styles/prism";

const PRISM_LANGUAGES: Record<string, string> = {
  c_sharp: "csharp",
  csharp: "csharp",
  shell: "bash",
  sh: "bash",
  bash: "bash",
  dockerfile: "docker",
  yml: "yaml",
  tsx: "tsx",
  jsx: "jsx",
  text: "text",
  markdown: "markdown",
};

export function prismLanguage(language: string | undefined): string {
  if (!language) return "text";
  return PRISM_LANGUAGES[language] ?? language;
}

export const CODE_FONT = '"JetBrains Mono", ui-monospace, monospace';

/** One Dark with a transparent background, so the code sits on the panel's own surface. */
export function codeTheme(fontSize = "12.5px", lineHeight = "1.75") {
  return {
    ...oneDark,
    'pre[class*="language-"]': {
      ...oneDark['pre[class*="language-"]'],
      background: "transparent",
      margin: 0,
      padding: "8px 0",
      fontSize,
      lineHeight,
      fontFamily: CODE_FONT,
      overflow: "visible",
    },
    'code[class*="language-"]': {
      ...oneDark['code[class*="language-"]'],
      background: "transparent",
      fontFamily: CODE_FONT,
      fontSize,
      textShadow: "none",
    },
  };
}

/** How the cited lines are marked: the lure for what the reader is looking at now. */
export const TONES = {
  active: {
    border: "#FFD45C",
    background: "rgba(255, 212, 92, 0.09)",
    number: "#FFD45C",
  },
  idle: {
    border: "#8B7CFF",
    background: "rgba(139, 124, 255, 0.10)",
    number: "#C4B5FD",
  },
} as const;

export type Tone = keyof typeof TONES;
