/** Plain-language view of a twin profile: a few questions a first-time user can answer, mapped onto the full profile.
 * Fields the simple view does not cover are left as they are, so switching between simple and advanced loses nothing. */
import type { Level, TwinProfile } from "./types";

export type Comfort = "low" | "medium" | "high";
export type Device = "laptop" | "tablet" | "phone";
export type Patience = "low" | "medium" | "high";

export interface Simple {
  comfort: Comfort;
  device: Device;
  largeText: boolean;
  keyboardOnly: boolean;
  readsSlowly: boolean;
  patience: Patience;
}

export const DEVICES: Record<Device, { label: string; width: number; height: number }> = {
  laptop: { label: "Laptop or desktop", width: 1100, height: 750 },
  tablet: { label: "Tablet", width: 820, height: 1180 },
  phone: { label: "Phone", width: 390, height: 844 },
};

export const COMFORT: Record<Comfort, { label: string; experience: TwinProfile["experience_level"] }> = {
  low: { label: "Not very comfortable", experience: "beginner" },
  medium: { label: "Somewhat comfortable", experience: "intermediate" },
  high: { label: "Very comfortable", experience: "expert" },
};

export const PATIENCE: Record<Patience, { label: string; value: number; steps: number }> = {
  low: { label: "Gives up fast", value: 20, steps: 15 },
  medium: { label: "Average", value: 50, steps: 30 },
  high: { label: "Very patient", value: 85, steps: 40 },
};

const NEED_LARGE = "200% zoom (large text)";
const NEED_KEYBOARD = "keyboard-only navigation";
const NEED_SLOW = "reads slowly";
const LARGE_ZOOM = 2;

const deviceOf = (p: TwinProfile): Device => {
  const { width, height } = p.browser.viewport;
  if (width <= 500) return "phone";
  return height > width ? "tablet" : "laptop";
};

const patienceOf = (value: number): Patience => (value < 40 ? "low" : value < 70 ? "medium" : "high");

export function toSimple(p: TwinProfile): Simple {
  const comfort: Comfort = p.experience_level === "beginner" ? "low" : p.experience_level === "expert" ? "high" : "medium";
  return {
    comfort,
    device: deviceOf(p),
    largeText: p.browser.zoom >= 1.5,
    keyboardOnly: p.browser.keyboard_only,
    readsSlowly: p.abilities.reading_ability === "low",
    patience: patienceOf(p.tendencies.patience),
  };
}

/** The profile with the simple answers applied. Only fields whose answer changed are rewritten. */
export function applySimple(p: TwinProfile, s: Simple): TwinProfile {
  const before = toSimple(p);
  const out: TwinProfile = structuredClone(p);
  if (s.comfort !== before.comfort) {
    out.experience_level = COMFORT[s.comfort].experience;
    out.abilities.technical_literacy = s.comfort as Level;
  }
  if (s.device !== before.device) {
    const d = DEVICES[s.device];
    out.browser.viewport = { width: d.width, height: d.height };
  }
  const needs = new Set(out.abilities.accessibility_needs);
  const need = (on: boolean, text: string) => (on ? needs.add(text) : needs.delete(text));
  if (s.largeText !== before.largeText) {
    out.browser.zoom = s.largeText ? LARGE_ZOOM : 1;
    need(s.largeText, NEED_LARGE);
  }
  if (s.keyboardOnly !== before.keyboardOnly) {
    out.browser.keyboard_only = s.keyboardOnly;
    out.abilities.interaction = s.keyboardOnly ? ["keyboard"] : ["mouse", "keyboard"];
    need(s.keyboardOnly, NEED_KEYBOARD);
  }
  if (s.readsSlowly !== before.readsSlowly) {
    out.abilities.reading_ability = s.readsSlowly ? "low" : "medium";
    out.tendencies.reading = s.readsSlowly ? "low" : "medium";
    need(s.readsSlowly, NEED_SLOW);
  }
  out.abilities.accessibility_needs = [...needs].slice(0, 8);
  if (s.patience !== before.patience) {
    out.tendencies.patience = PATIENCE[s.patience].value;
    out.limits.max_steps = PATIENCE[s.patience].steps;
    out.tendencies.error_recovery = s.patience === "low" ? "low" : s.patience === "high" ? "high" : "medium";
  }
  return out;
}

/** One sentence describing the profile, for people who have not seen the form. */
export function summary(p: TwinProfile): string {
  const s = toSimple(p);
  const who = p.name.trim() || "This tester";
  const device = { laptop: "a laptop", tablet: "a tablet", phone: "a phone" }[s.device];
  const zoom = p.browser.zoom > 1 ? ` at ${Math.round(p.browser.zoom * 100)}% zoom` : "";
  const keys = p.browser.keyboard_only ? ", using only the keyboard" : "";
  const comfort = { low: "is new to technology", medium: "is fairly comfortable with technology", high: "is an experienced user" }[s.comfort];
  const reads = s.readsSlowly ? ", reads slowly" : "";
  return `${who} uses ${device}${zoom}${keys}, ${comfort}${reads} and gives up after about ${p.limits.max_steps} steps.`;
}
