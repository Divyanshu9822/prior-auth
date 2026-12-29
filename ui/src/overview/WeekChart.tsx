import { showDay } from "../shared/dates";
import type { Overview } from "../shared/types";

const words = (approved: number, notYet: number) =>
  [approved && `${approved} approved`, notYet && `${notYet} not yet`].filter(Boolean).join(", ") ||
  "None";

/** Each bar is drawn as SVG, because the site's rules block styles written into the page. */
export function WeekChart({ weeks }: { weeks: Overview["weeks"] }) {
  const most = Math.max(1, ...weeks.map((week) => week.approved + week.not_yet));
  return (
    <section className="stack">
      <h2>Treatments planned, by week</h2>
      <div className="panel stack">
        <div className="key small">
          <span className="approved">Approved</span>
          <span className="open">Not approved yet</span>
        </div>
        <dl className="weeks">
          {weeks.map(({ week, approved, not_yet }) => {
            const first = (approved / most) * 100;
            const second = (not_yet / most) * 100;
            return (
              <div key={week}>
                <dt className="num">{showDay(week).replace(/, \d+$/, "")}</dt>
                <dd>
                  <svg aria-hidden preserveAspectRatio="none" viewBox="0 0 100 10">
                    <rect className="approved" width={first} height="10" />
                    <rect className="open" x={first} width={second} height="10" />
                  </svg>
                  <span className="small num">{words(approved, not_yet)}</span>
                </dd>
              </div>
            );
          })}
        </dl>
      </div>
    </section>
  );
}
