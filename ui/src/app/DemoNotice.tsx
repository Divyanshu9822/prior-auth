import { FlaskConical, Pause, Play } from "lucide-react";
import { useState } from "react";

const LINES = [
  "Demo mode",
  "Do not enter real patient details",
  "Every patient, record and result here is made up",
  "The real app has the same screens and steps, with your clinic's own data",
];

/** Moves slowly across the top. It can be paused, and stands still for people who ask for less motion. */
export function DemoNotice() {
  const [paused, setPaused] = useState(false);
  const Icon = paused ? Play : Pause;
  return (
    <aside className={`demo-strip ${paused ? "paused" : ""}`} aria-label="Demo notice">
      <div className="track">
        <Lines />
        {/* The second copy closes the gap, so the loop has no visible end. */}
        <Lines copy />
      </div>
      <button
        aria-label={paused ? "Resume the notice" : "Pause the notice"}
        onClick={() => setPaused(!paused)}
      >
        <Icon className="icon" aria-hidden />
      </button>
    </aside>
  );
}

function Lines({ copy = false }: { copy?: boolean }) {
  return (
    <ul aria-hidden={copy || undefined}>
      {LINES.map((line, n) => (
        <li key={line}>
          {n === 0 && <FlaskConical className="icon" aria-hidden />}
          {line}
        </li>
      ))}
    </ul>
  );
}
