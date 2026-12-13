import { TrendingUp } from "lucide-react";
import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router";
import Layout from "./components/Layout";
import ChannelPage from "./pages/ChannelPage";
import DashboardPage from "./pages/DashboardPage";
import IdeasPage from "./pages/IdeasPage";
import MaterialsPage from "./pages/MaterialsPage";
import PlaceholderPage from "./pages/PlaceholderPage";
import ScriptsPage from "./pages/ScriptsPage";
import SettingsPage from "./pages/settings/SettingsPage";

const ScriptEditorPage = lazy(() => import("./pages/ScriptEditorPage"));

export default function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<DashboardPage />} />
        <Route path="pomysly" element={<IdeasPage />} />
        <Route path="scenariusze" element={<ScriptsPage />} />
        <Route
          path="scenariusze/:id"
          element={
            <Suspense fallback={null}>
              <ScriptEditorPage />
            </Suspense>
          }
        />
        <Route path="nowosci" element={<MaterialsPage key="article" kind="article" />} />
        <Route path="filmy" element={<MaterialsPage key="video" kind="video" />} />
        <Route path="trendy" element={<PlaceholderPage page="trends" icon={TrendingUp} stage="stage3" />} />
        <Route path="kanal" element={<ChannelPage />} />
        <Route path="kanal/nowy" element={<ChannelPage addNew />} />
        <Route path="ustawienia" element={<Navigate to="/ustawienia/ai" replace />} />
        <Route path="ustawienia/:tab" element={<SettingsPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
