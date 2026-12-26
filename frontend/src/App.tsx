import { Link, Navigate, Outlet, Route, Routes } from "react-router";
import { useAuth } from "./auth/AuthProvider";
import { WorkspaceProvider } from "./auth/WorkspaceProvider";
import { ActiveConnectionProvider } from "./layout/ActiveConnection";
import { Shell } from "./layout/Shell";
import { Ask } from "./pages/Ask";
import { Connections } from "./pages/Connections";
import { Dashboard } from "./pages/Dashboard";
import { Evaluations } from "./pages/Evaluations";
import { HistoryPage } from "./pages/HistoryPage";
import { SavedQueries } from "./pages/SavedQueries";
import { Settings } from "./pages/Settings";
import { SignIn } from "./pages/SignIn";
import { SystemStatus } from "./pages/SystemStatus";
import { Loading, PageTitle } from "./ui/page";

export function App() {
  return (
    <Routes>
      <Route path="/login" element={<SignIn key="login" mode="login" />} />
      <Route path="/register" element={<SignIn key="register" mode="register" />} />
      <Route path="/status" element={<SystemStatus />} />
      <Route element={<SignedIn />}>
        <Route element={<Shell />}>
          <Route path="/" element={<Dashboard />} />
          <Route path="/ask/:queryId?" element={<Ask />} />
          <Route path="/history" element={<HistoryPage />} />
          <Route path="/saved" element={<SavedQueries />} />
          <Route path="/connections" element={<Connections />} />
          <Route path="/evaluations" element={<Evaluations />} />
          <Route path="/settings" element={<Settings />} />
          <Route path="*" element={<NotFound />} />
        </Route>
      </Route>
    </Routes>
  );
}

/** Hides pages from signed-out visitors. The real protection is in the API. */
function SignedIn() {
  const { user } = useAuth();
  if (user === undefined) return <Loading />;
  if (user === null) return <Navigate to="/login" replace />;
  return (
    <WorkspaceProvider>
      <ActiveConnectionProvider>
        <Outlet />
      </ActiveConnectionProvider>
    </WorkspaceProvider>
  );
}

function NotFound() {
  return (
    <>
      <PageTitle title="Page not found" />
      <Link to="/" className="text-brand underline">
        Go to the dashboard
      </Link>
    </>
  );
}
