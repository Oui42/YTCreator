import { lazy, Suspense } from "react";
import { Navigate, Route, Routes } from "react-router";
import Layout from "./components/Layout";
import ChannelPage from "./pages/ChannelPage";
import DashboardPage from "./pages/DashboardPage";
import IdeasPage from "./pages/IdeasPage";
import MaterialsPage from "./pages/MaterialsPage";
import ScriptsPage from "./pages/ScriptsPage";
import SettingsPage from "./pages/settings/SettingsPage";
import TrendsPage from "./pages/TrendsPage";
import WizardPage from "./pages/WizardPage";

const ScriptEditorPage = lazy(() => import("./pages/ScriptEditorPage"));
const TitleThumbPage = lazy(() => import("./pages/TitleThumbPage"));
const RoughCutPage = lazy(() => import("./pages/RoughCutPage"));
const VoicePage = lazy(() => import("./pages/VoicePage"));
const VoiceStudioPage = lazy(() => import("./pages/VoiceStudioPage"));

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
        <Route
          path="scenariusze/:id/miniatury"
          element={
            <Suspense fallback={null}>
              <TitleThumbPage />
            </Suspense>
          }
        />
        <Route
          path="scenariusze/:id/lektor"
          element={
            <Suspense fallback={null}>
              <VoicePage />
            </Suspense>
          }
        />
        <Route
          path="montaz"
          element={
            <Suspense fallback={null}>
              <RoughCutPage />
            </Suspense>
          }
        />
        <Route path="nowosci" element={<MaterialsPage key="article" kind="article" />} />
        <Route path="filmy" element={<MaterialsPage key="video" kind="video" />} />
        <Route path="trendy" element={<TrendsPage />} />
        <Route path="trendy/:id" element={<TrendsPage />} />
        <Route
          path="glos"
          element={
            <Suspense fallback={null}>
              <VoiceStudioPage />
            </Suspense>
          }
        />
        <Route path="kanal" element={<ChannelPage />} />
        <Route path="kanal/nowy" element={<Navigate to="/start?nowy=1" replace />} />
        <Route path="start" element={<WizardPage />} />
        <Route path="ustawienia" element={<Navigate to="/ustawienia/ai" replace />} />
        <Route path="ustawienia/:tab" element={<SettingsPage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}
