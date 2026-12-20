import { useSyncExternalStore } from "react";
import type { ScoutingProfile } from "../api/types";

// Profiles the scout created or duplicated locally -- same design as the
// Shortlist (localStorage + useSyncExternalStore): no account and no
// sharing across devices for now. The 3 built-in profiles stay in the
// backend (source of truth, read-only); "duplicate" copies a definition
// here, where it becomes editable (weights/minimums/maximums) without
// changing the original.
const STORAGE_KEY = "gk-scouting.custom-profiles.v1";

function readStorage(): ScoutingProfile[] {
  try {
    const raw = localStorage.getItem(STORAGE_KEY);
    if (!raw) return [];
    const parsed = JSON.parse(raw);
    return Array.isArray(parsed) ? parsed : [];
  } catch {
    return [];
  }
}

let profiles: ScoutingProfile[] = readStorage();
const listeners = new Set<() => void>();

function emit() {
  listeners.forEach((l) => l());
}

function persist() {
  try {
    localStorage.setItem(STORAGE_KEY, JSON.stringify(profiles));
  } catch {
    // localStorage unavailable -- custom profiles just don't survive a
    // refresh; not fatal.
  }
}

export function getCustomProfiles(): ScoutingProfile[] {
  return profiles;
}

export function duplicateProfile(base: ScoutingProfile): ScoutingProfile {
  const copy: ScoutingProfile = {
    ...base,
    id: `custom-${Date.now()}`,
    name: `${base.name} (copy)`,
    preferences: base.preferences.map((p) => ({ ...p })),
  };
  profiles = [...profiles, copy];
  persist();
  emit();
  return copy;
}

export function updateProfilePreference(
  profileId: string,
  metric: string,
  patch: Partial<{ enabled: boolean; weight: number; minimum: number | null; maximum: number | null }>
): void {
  profiles = profiles.map((p) =>
    p.id !== profileId
      ? p
      : { ...p, preferences: p.preferences.map((pref) => (pref.metric === metric ? { ...pref, ...patch } : pref)) }
  );
  persist();
  emit();
}

export function removeCustomProfile(profileId: string): void {
  profiles = profiles.filter((p) => p.id !== profileId);
  persist();
  emit();
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useCustomProfiles(): ScoutingProfile[] {
  return useSyncExternalStore(subscribe, getCustomProfiles, getCustomProfiles);
}
