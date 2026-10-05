// react-query hooks for settings, today's token usage and the local models.

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "../lib/api";
import type { Settings, SettingsChanges } from "../lib/types";

export const SETTINGS_KEY = ["settings"] as const;
export const USAGE_KEY = ["usage"] as const;
export const MODELS_KEY = ["models"] as const;

export function useSettings() {
  return useQuery({
    queryKey: SETTINGS_KEY,
    queryFn: api.getSettings,
    staleTime: 30_000,
  });
}

export function useSaveSettings() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (changes: SettingsChanges) => api.saveSettings(changes),
    onSuccess: (settings: Settings) => {
      queryClient.setQueryData(SETTINGS_KEY, settings);
      void queryClient.invalidateQueries({ queryKey: USAGE_KEY });
    },
  });
}

export function useUsage() {
  return useQuery({
    queryKey: USAGE_KEY,
    queryFn: api.usage,
    staleTime: 15_000,
  });
}

export function useModels() {
  return useQuery({
    queryKey: MODELS_KEY,
    queryFn: api.models,
    staleTime: 60_000,
  });
}
