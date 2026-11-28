import { Navigate, Route, Routes } from "react-router-dom";
import AppShell from "./components/AppShell.jsx";
import { ROUTES } from "./routes.jsx";

export default function App() {
  return (
    <Routes>
      <Route element={<AppShell />}>
        {ROUTES.map(({ id, path, Page }) => (
          <Route key={id} path={path} element={<Page />} />
        ))}
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
