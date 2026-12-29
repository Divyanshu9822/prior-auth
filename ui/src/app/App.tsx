import { Navigate, Route, Routes } from "react-router";

import { ActivityPage } from "../activity/ActivityPage";
import { OverviewPage } from "../overview/OverviewPage";
import { PeoplePage } from "../people/PeoplePage";
import { ChecklistPage } from "../checklists/ChecklistPage";
import { ChecklistsPage } from "../checklists/ChecklistsPage";
import { hasRole, useSession } from "../shared/session";
import { ChoosePassword } from "../signin/ChoosePassword";
import { ForgotPassword } from "../signin/ForgotPassword";
import { LockScreen } from "../signin/LockScreen";
import { SignIn } from "../signin/SignIn";
import { RequestPage } from "../review/RequestPage";
import { WorkListPage } from "../worklist/WorkListPage";
import { SearchProvider } from "../worklist/search";
import { Shell } from "./Shell";

export function App() {
  const { session, person, locked } = useSession();
  return (
    <>
      {session.mode === "demo" && (
        <aside className="demo-strip" aria-label="Demo notice">
          Demo. Every patient and result here is made up.
        </aside>
      )}
      <Routes>
        <Route path="/set-password" element={<ChoosePassword />} />
        <Route
          path="*"
          element={locked ? <LockScreen person={locked} /> : person ? <Inside /> : <Outside />}
        />
      </Routes>
    </>
  );
}

function Outside() {
  return (
    <Routes>
      <Route path="/forgot-password" element={<ForgotPassword />} />
      <Route path="*" element={<SignIn />} />
    </Routes>
  );
}

function Inside() {
  const { person } = useSession();
  if (!person) return null;
  const staff = hasRole(person, "specialist", "manager");
  const manager = hasRole(person, "manager");
  const home = manager ? "/overview" : staff ? "/work" : "/people";
  return (
    <SearchProvider>
      <Shell>
        <Routes>
          {manager && <Route path="/overview" element={<OverviewPage />} />}
          {staff && <Route path="/work" element={<WorkListPage />} />}
          {staff && <Route path="/requests/:id" element={<RequestPage />} />}
          {hasRole(person, "manager", "administrator") && (
            <Route path="/activity" element={<ActivityPage />} />
          )}
          {hasRole(person, "administrator") && <Route path="/people" element={<PeoplePage />} />}
          <Route path="/checklists" element={<ChecklistsPage />} />
          <Route path="/checklists/:id" element={<ChecklistPage />} />
          <Route path="*" element={<Navigate to={home} replace />} />
        </Routes>
      </Shell>
    </SearchProvider>
  );
}
