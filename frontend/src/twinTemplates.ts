/** Ready-made starting points for a new twin, in plain language. Each one is an ordinary profile the user can change. */
import type { TwinProfile } from "./types";

export const DEFAULT_GOAL = "Complete the task they are given";

export const BLANK: TwinProfile = {
  name: "",
  description: "",
  experience_level: "intermediate",
  goals: { primary: DEFAULT_GOAL, secondary: [], success_conditions: [] },
  abilities: { technical_literacy: "medium", reading_ability: "medium", accessibility_needs: [], interaction: ["mouse", "keyboard"] },
  tendencies: { exploration: "medium", reading: "medium", error_recovery: "medium", patience: 50, decision_style: "" },
  browser: { viewport: { width: 1100, height: 750 }, zoom: 1, keyboard_only: false },
  limits: { max_steps: 30, max_same_action: 3 },
  preferences: {},
  constraints: {},
};

type Patch = {
  name: string;
  description: string;
  experience_level?: TwinProfile["experience_level"];
  abilities?: Partial<TwinProfile["abilities"]>;
  tendencies?: Partial<TwinProfile["tendencies"]>;
  browser?: Partial<TwinProfile["browser"]>;
  limits?: Partial<TwinProfile["limits"]>;
};

const make = (t: Patch): TwinProfile => ({
  ...BLANK,
  name: t.name,
  description: t.description,
  experience_level: t.experience_level ?? BLANK.experience_level,
  goals: { ...BLANK.goals },
  abilities: { ...BLANK.abilities, ...t.abilities },
  tendencies: { ...BLANK.tendencies, ...t.tendencies },
  browser: { ...BLANK.browser, ...t.browser },
  limits: { ...BLANK.limits, ...t.limits },
});

const PHONE = { width: 390, height: 844 };

export interface Template {
  id: string;
  title: string;
  blurb: string;
  chips: string[];
  profile: TwinProfile;
}

export const TEMPLATES: Template[] = [
  {
    id: "first_visit",
    title: "First-time visitor",
    blurb: "Has never seen the site and looks around before acting.",
    chips: ["Laptop", "Explores", "Average patience"],
    profile: make({
      name: "First-time visitor",
      description: "Visits the site for the first time and does not know where things are.",
      experience_level: "beginner",
      abilities: { technical_literacy: "medium" },
      tendencies: { exploration: "high", reading: "medium", decision_style: "looks around before choosing" },
    }),
  },
  {
    id: "older_large_text",
    title: "Older adult, large text",
    blurb: "Reads carefully at 200% zoom and is unsure about technology.",
    chips: ["200% zoom", "New to tech", "Patient"],
    profile: make({
      name: "Older adult with large text",
      description: "Retired, uses the browser zoomed to 200% and reads every label before clicking.",
      experience_level: "beginner",
      abilities: { technical_literacy: "low", reading_ability: "medium", accessibility_needs: ["200% zoom (large text)"] },
      tendencies: { exploration: "low", reading: "high", error_recovery: "low", patience: 80 },
      browser: { zoom: 2 },
      limits: { max_steps: 40 },
    }),
  },
  {
    id: "keyboard_only",
    title: "Keyboard-only user",
    blurb: "Cannot use a mouse; moves with Tab and Enter.",
    chips: ["Keyboard only", "Experienced", "Patient"],
    profile: make({
      name: "Keyboard-only user",
      description: "Has a motor impairment and navigates with the keyboard only. Needs a visible focus indicator.",
      experience_level: "intermediate",
      abilities: { technical_literacy: "high", accessibility_needs: ["keyboard-only navigation", "visible focus"], interaction: ["keyboard"] },
      tendencies: { patience: 70 },
      browser: { keyboard_only: true },
      limits: { max_steps: 40 },
    }),
  },
  {
    id: "busy_phone",
    title: "Busy shopper on a phone",
    blurb: "In a hurry on a small screen; skims and gives up quickly.",
    chips: ["Phone", "Skims", "Gives up fast"],
    profile: make({
      name: "Busy shopper on a phone",
      description: "Uses a phone between meetings, skims text and leaves if something takes too long.",
      abilities: { reading_ability: "medium" },
      tendencies: { exploration: "low", reading: "low", error_recovery: "low", patience: 20, decision_style: "picks the first option that looks right" },
      browser: { viewport: PHONE },
      limits: { max_steps: 15 },
    }),
  },
  {
    id: "magnifier",
    title: "Low-vision user",
    blurb: "Uses 300% zoom and sees only part of the page at once.",
    chips: ["300% zoom", "Reads slowly", "Patient"],
    profile: make({
      name: "Low-vision user",
      description: "Has low vision and uses heavy zoom, so only a small part of the page is visible at a time.",
      abilities: { reading_ability: "low", accessibility_needs: ["300% zoom", "reads slowly", "high contrast"] },
      tendencies: { reading: "low", patience: 75 },
      browser: { zoom: 3 },
      limits: { max_steps: 40 },
    }),
  },
  {
    id: "power_user",
    title: "Expert power user",
    blurb: "Knows sites like this well and expects shortcuts.",
    chips: ["Laptop", "Expert", "Direct"],
    profile: make({
      name: "Expert power user",
      description: "Uses sites like this daily, skips explanations and expects the fastest route.",
      experience_level: "expert",
      abilities: { technical_literacy: "high", reading_ability: "high" },
      tendencies: { exploration: "low", reading: "low", error_recovery: "high", patience: 40, decision_style: "goes straight to the goal" },
      limits: { max_steps: 20 },
    }),
  },
  {
    id: "non_native",
    title: "Non-native reader",
    blurb: "Reads the site's language as a second language; jargon confuses them.",
    chips: ["Reads slowly", "Literal", "Average patience"],
    profile: make({
      name: "Non-native reader",
      description: "Reads the site's language as a second language and takes labels literally. Jargon and idioms are confusing.",
      abilities: { reading_ability: "low", accessibility_needs: ["reads slowly", "plain language"] },
      tendencies: { reading: "high", patience: 60, decision_style: "takes labels literally" },
    }),
  },
  {
    id: "frustrated",
    title: "Easily frustrated",
    blurb: "Low tolerance for errors; one confusing message and they leave.",
    chips: ["Laptop", "New to tech", "Gives up fast"],
    profile: make({
      name: "Easily frustrated visitor",
      description: "Has had bad experiences online and gives up after one or two errors.",
      experience_level: "beginner",
      abilities: { technical_literacy: "low" },
      tendencies: { error_recovery: "low", patience: 15 },
      limits: { max_steps: 15, max_same_action: 2 },
    }),
  },
];
