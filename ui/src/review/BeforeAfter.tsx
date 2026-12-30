import type { Item } from "../shared/types";

/** Two bars that show how much a count went down after treatment. */
export function BeforeAfter({ item }: { item: Item }) {
  const count = (when: "before" | "after") =>
    item.proofs.find((proof) => proof.when === when)?.number ?? null;
  const before = count("before");
  const after = count("after");
  if (before === null || after === null || before <= 0) return null;
  const most = Math.max(before, after);
  const down = Math.round((1 - after / before) * 100);

  return (
    <div>
      <h3>Before and after</h3>
      <div className="compare">
        <span id="before">Before</span>
        <progress className="old" value={before} max={most} aria-labelledby="before" />
        <strong className="num">{before}</strong>
        <span id="after">After</span>
        <progress value={after} max={most} aria-labelledby="after" />
        <strong className="num">{after}</strong>
      </div>
      <p className="soft small">
        {down === 0 ? "No change" : down > 0 ? `Down ${down}%` : `Up ${-down}%`}
      </p>
    </div>
  );
}
