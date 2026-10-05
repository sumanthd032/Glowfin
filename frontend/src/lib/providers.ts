// The model providers offered in setup and settings, with sensible starting models. Any model
// the provider serves can be typed in instead.

import type { LLMBackend, Settings } from "./types";

export interface Provider {
  id: string;
  backend: LLMBackend;
  label: string;
  note: string;
  model: string;
  baseUrl: string | null;
  /** Where to create an API key (null: no key needed). */
  keyUrl: string | null;
  keyOptional?: boolean;
}

export const PROVIDERS: Provider[] = [
  {
    id: "groq",
    backend: "groq",
    label: "Groq",
    note: "Free tier · fast open models",
    model: "openai/gpt-oss-120b",
    baseUrl: null,
    keyUrl: "https://console.groq.com/keys",
  },
  {
    id: "gemini",
    backend: "openai-compatible",
    label: "Google Gemini",
    note: "Free tier",
    model: "gemini-3.5-flash-lite",
    baseUrl: "https://generativelanguage.googleapis.com/v1beta/openai/",
    keyUrl: "https://aistudio.google.com/apikey",
  },
  {
    id: "anthropic",
    backend: "anthropic",
    label: "Anthropic",
    note: "Claude models · paid",
    model: "claude-sonnet-5-5",
    baseUrl: null,
    keyUrl: "https://console.anthropic.com/settings/keys",
  },
  {
    id: "openai",
    backend: "openai",
    label: "OpenAI",
    note: "GPT models · paid",
    model: "gpt-5-mini",
    baseUrl: null,
    keyUrl: "https://platform.openai.com/api-keys",
  },
  {
    id: "ollama",
    backend: "ollama",
    label: "Ollama",
    note: "Runs on this computer · no key",
    model: "qwen3:8b",
    baseUrl: null,
    keyUrl: null,
  },
  {
    id: "custom",
    backend: "openai-compatible",
    label: "Other server",
    note: "OpenRouter, LM Studio, vLLM, llama.cpp",
    model: "",
    baseUrl: "",
    keyUrl: null,
    keyOptional: true,
  },
];

/** Which provider the current settings are. */
export function providerOf(settings: Settings): Provider {
  const { llm_backend: backend, base_url: baseUrl } = settings.generation;
  if (backend === "openai-compatible") {
    return baseUrl?.includes("generativelanguage.googleapis.com")
      ? PROVIDERS[1]
      : PROVIDERS[PROVIDERS.length - 1];
  }
  return PROVIDERS.find((p) => p.backend === backend) ?? PROVIDERS[0];
}
