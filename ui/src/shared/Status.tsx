import type { LucideIcon } from "lucide-react";

export type Tone = "good" | "warn" | "bad" | "info" | "quiet";

export function Status({ text, tone, icon: Icon }: { text: string; tone: Tone; icon: LucideIcon }) {
  return (
    <span className={`status ${tone}`}>
      <Icon className="icon" aria-hidden />
      {text}
    </span>
  );
}
