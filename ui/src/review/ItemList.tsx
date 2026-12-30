import { Circle } from "lucide-react";

import type { Item } from "../shared/types";
import { badgeOf, isDone, isWaiting } from "./itemWords";

interface Props {
  items: Item[];
  current: string;
  onOpen: (item: Item) => void;
}

export function ItemList({ items, current, onOpen }: Props) {
  const needed = items.filter((item) => item.status !== "not_needed");
  const done = needed.filter(isDone).length;
  const sections = [...new Set(items.map((item) => item.section))];

  return (
    <nav className="items" aria-label="Checklist items">
      <div className="sum">
        <strong>
          {done} of {needed.length} confirmed
        </strong>
        <progress value={done} max={needed.length} aria-label="Items confirmed" />
      </div>
      {sections.map((section) => (
        <section key={section}>
          <h2>
            <span>{section}</span>
            <span className="num">
              {needed.filter((item) => item.section === section && isDone(item)).length} of{" "}
              {needed.filter((item) => item.section === section).length}
            </span>
          </h2>
          <ul>
            {items
              .filter((item) => item.section === section)
              .map((item) => {
                const [text, tone, Icon] = badgeOf(item);
                const calm = isDone(item) || (item.status === "found" && !isWaiting(item));
                const hollow = item.status === "not_needed" || Icon === Circle;
                return (
                  <li key={item.id}>
                    <button
                      className={isDone(item) ? "done" : undefined}
                      aria-current={item.id === current ? "true" : undefined}
                      onClick={() => onOpen(item)}
                    >
                      <Icon className={`icon ${tone} ${hollow ? "" : "solid"}`} aria-hidden />
                      <span>{item.title}</span>
                      <small className={calm ? "hidden-label" : tone}>{text}</small>
                    </button>
                  </li>
                );
              })}
          </ul>
        </section>
      ))}
    </nav>
  );
}
