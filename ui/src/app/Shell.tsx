import {
  History,
  ListChecks,
  Inbox,
  LayoutDashboard,
  PanelLeftClose,
  PanelLeftOpen,
  Settings,
  ShieldCheck,
  Users,
} from "lucide-react";
import type { ReactNode } from "react";
import { Link, useLocation } from "react-router";

import { BackgroundWork } from "../background/BackgroundWork";
import { hasRole, usePerson } from "../shared/session";
import { useIdleLock } from "../shared/useIdleLock";
import { FindPatient } from "../worklist/FindPatient";
import { AccountMenu } from "./AccountMenu";
import { useMenu } from "./useMenu";

export function Shell({ children }: { children: ReactNode }) {
  const person = usePerson();
  const { pathname } = useLocation();
  const { collapsed, toggle } = useMenu();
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

  // A patient's request is opened from the work list, so it belongs there.
  const place = pathname.startsWith("/requests/") ? "/work" : pathname;
  const Toggle = collapsed ? PanelLeftOpen : PanelLeftClose;

  return (
    <div className={collapsed ? "shell collapsed" : "shell"}>
      <a className="skip" href="#main">
        Skip to content
      </a>
      <aside className="side">
        <div className="brand">
          <ShieldCheck className="icon" aria-hidden />
          <span>Prior Authorization</span>
        </div>
        <nav aria-label="Main">
          {links.map(({ to, text, icon: Icon }) => (
            <Link
              key={to}
              to={to}
              title={collapsed ? text : undefined}
              aria-current={place === to || place.startsWith(`${to}/`) ? "page" : undefined}
            >
              <Icon className="icon" aria-hidden />
              <span>{text}</span>
            </Link>
          ))}
        </nav>
      </aside>
      <header className="top">
        <button
          className="bar-button toggle"
          aria-label={collapsed ? "Open the menu" : "Collapse the menu"}
          title={collapsed ? "Open the menu" : "Collapse the menu"}
          onClick={toggle}
        >
          <Toggle className="icon" aria-hidden />
        </button>
        {staff && <FindPatient />}
        <div className="account">
          {staff && <BackgroundWork />}
          <AccountMenu />
        </div>
      </header>
      <main id="main" tabIndex={-1}>
        {children}
      </main>
    </div>
  );
}
