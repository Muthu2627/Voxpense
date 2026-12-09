import { useTranslation } from "react-i18next";
import { Navigate, Route, Routes, useLocation } from "react-router-dom";
import Alert from "./components/Alert.jsx";
import AppShell from "./components/AppShell.jsx";
import PageLoader from "./components/PageLoader.jsx";
import JoinBook from "./pages/JoinBook.jsx";
import Login from "./pages/Login.jsx";
import { ROUTES, SUB_ROUTES } from "./routes.jsx";
import { useSession } from "./session/SessionContext.jsx";

// Everything except the login screen needs a signed-in person. Someone who
// isn't is sent to /login and comes back to the address they asked for (with
// its state, so "open the voice panel" survives the trip).
function RequireAuth({ children }) {
  const { t } = useTranslation();
  const session = useSession();
  const location = useLocation();

  if (session.status === "loading") return <PageLoader />;
  if (session.status === "error") {
    return (
      <div className="auth">
        <div className="auth-card">
          <Alert kind="error">{t("errors.offline")}</Alert>
          <button type="button" className="btn btn-primary" onClick={session.retry}>
            {t("common.tryAgain")}
          </button>
        </div>
      </div>
    );
  }
  if (session.status === "anon") return <Navigate to="/login" replace state={{ from: location }} />;
  return children;
}

export default function App() {
  return (
    <Routes>
      <Route path="/login" element={<Login />} />
      <Route
        path="/join/:code"
        element={
          <RequireAuth>
            <JoinBook />
          </RequireAuth>
        }
      />
      <Route
        element={
          <RequireAuth>
            <AppShell />
          </RequireAuth>
        }
      >
        {[...ROUTES, ...SUB_ROUTES].map(({ id, path, Page }) => (
          <Route key={id} path={path} element={<Page />} />
        ))}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
