import { Navigate, Route, Routes } from "react-router";

import { ActivityPage } from "../activity/ActivityPage";
import { ClinicPage } from "../clinic/ClinicPage";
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
import { DemoNotice } from "./DemoNotice";

export function App() {
  const { session, person, locked } = useSession();
  return (
    <>
      {session.mode === "demo" && person && <DemoNotice />}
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
      <Route path="/sign-in" element={<SignIn />} />
      {/* The address of a patient's request does not stay behind for the next person. */}
      <Route path="*" element={<Navigate to="/sign-in" replace />} />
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
          {hasRole(person, "administrator") && <Route path="/clinic" element={<ClinicPage />} />}
          <Route path="/checklists" element={<ChecklistsPage />} />
          <Route path="/checklists/:id" element={<ChecklistPage />} />
          <Route path="*" element={<Navigate to={home} replace />} />
        </Routes>
      </Shell>
    </SearchProvider>
  );
}
