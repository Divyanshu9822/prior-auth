import { ChevronDown, Lock, LogOut } from "lucide-react";

import { usePerson, useSession } from "../shared/session";
import { ROLES } from "../shared/words";

export function AccountMenu() {
  const person = usePerson();
  const { leave } = useSession();
  const roles = person.roles.map((role) => ROLES[role]).join(", ");

  return (
    <>
      {/* Its own button, because a shared computer has to be locked quickly. */}
      <button
        className="bar-button"
        aria-label="Lock"
        title="Lock"
        onClick={() => void leave("lock")}
      >
        <Lock className="icon" aria-hidden />
      </button>
      <button className="bar-button me" popoverTarget="account">
        <span className="hidden-label">Account: </span>
        <span className="initials" aria-hidden>
          {initialsOf(person.name)}
        </span>
        <span className="my-name">
          <strong>{person.name}</strong>
          <span className="small">{roles}</span>
        </span>
        <ChevronDown className="icon" aria-hidden />
      </button>
      <div id="account" className="drop account-menu" popover="auto">
        <div className="about">
          <strong>{person.name}</strong>
          <span className="soft small">{person.email}</span>
          <span className="soft small">{roles}</span>
        </div>
        <button onClick={() => void leave("lock")}>
          <Lock className="icon" aria-hidden />
          Lock screen
        </button>
        <button onClick={() => void leave("button")}>
          <LogOut className="icon" aria-hidden />
          Sign out
        </button>
      </div>
    </>
  );
}

function initialsOf(name: string): string {
  const words = name.trim().split(/\s+/);
  const last = words.length > 1 ? words.at(-1) : undefined;
  return [words[0], last].map((word) => word?.charAt(0) ?? "").join("");
}
