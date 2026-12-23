import type { Agent } from "@/lib/api";

export const RISKS: { value: Agent["risk"]; label: string; hint: string }[] = [
  { value: "read_only", label: "Listen only", hint: "Reads captions. It cannot ask to speak." },
  { value: "draft_write", label: "Ask me before speaking", hint: "You approve each thing it wants to say." },
  {
    value: "sensitive_write",
    label: "Act on its own",
    hint: "Speaks when asked, shares the screen, and can send the bot into meetings.",
  },
];

export const VISIBILITIES: { value: Agent["visibility"]; label: string; hint: string }[] = [
  { value: "call_shareable", label: "The call", hint: "What it says can be heard by everyone." },
  { value: "private_only", label: "Only me, here", hint: "Its words stay in this console and are never spoken." },
];
