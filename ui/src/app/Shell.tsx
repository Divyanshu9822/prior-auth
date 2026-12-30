import {
  History,
  ListChecks,
  Inbox,
  LayoutDashboard,
  Lock,
  LogOut,
  Settings,
  ShieldCheck,
  Users,
} from "lucide-react";
import type { ReactNode } from "react";
import { NavLink } from "react-router";

import { BackgroundWork } from "../background/BackgroundWork";
import { hasRole, usePerson, useSession } from "../shared/session";
import { useIdleLock } from "../shared/useIdleLock";
import { ROLES } from "../shared/words";
import { FindPatient } from "../worklist/FindPatient";

export function Shell({ children }: { children: ReactNode }) {
  const person = usePerson();
  const { leave } = useSession();
  useIdleLock();

  const staff = hasRole(person, "specialist", "manager");
  const links = [
    {
      to: "/overview",
      text: "Overview",
      icon: LayoutDashboard,
      show: hasRole(person, "manager"),
    },
    { to: "/work", text: "Work list", icon: Inbox, show: staff },
    {
      to: "/activity",
      text: hasRole(person, "manager") ? "Activity log" : "Account activity",
      icon: History,
      show: hasRole(person, "manager", "administrator"),
    },
    { to: "/checklists", text: "Checklists", icon: ListChecks, show: true },
    { to: "/people", text: "People", icon: Users, show: hasRole(person, "administrator") },
    {
      to: "/clinic",
      text: "Clinic settings",
      icon: Settings,
      show: hasRole(person, "administrator"),
    },
  ].filter((link) => link.show);

  return (
    <div className="shell">
      <a className="skip" href="#main">
        Skip to content
      </a>
      <aside className="side">
        <div className="brand">
          <ShieldCheck className="icon" aria-hidden />
          Prior Authorization
        </div>
        <nav aria-label="Main">
          {links.map(({ to, text, icon: Icon }) => (
            <NavLink key={to} to={to}>
              <Icon className="icon" aria-hidden />
              {text}
            </NavLink>
          ))}
        </nav>
      </aside>
      <header className="top">
        {staff ? <FindPatient /> : <span />}
        <div className="account">
          {staff && <BackgroundWork />}
          <div className="who">
            <strong>{person.name}</strong>
            <span className="soft small">{person.roles.map((r) => ROLES[r]).join(", ")}</span>
          </div>
          <button className="btn" onClick={() => void leave("lock")}>
            <Lock className="icon" aria-hidden />
            Lock
          </button>
          <button className="btn" onClick={() => void leave("button")}>
            <LogOut className="icon" aria-hidden />
            Sign out
          </button>
        </div>
      </header>
      <main id="main" tabIndex={-1}>
        {children}
      </main>
    </div>
  );
}
