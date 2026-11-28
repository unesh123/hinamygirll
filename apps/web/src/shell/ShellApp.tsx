import { lazy } from "react";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import App from "../App";
import { ChatHost } from "./ChatHost";
import { ShellLayout } from "./ShellLayout";
import { MODE_PATHS, getShellState } from "./store";

const GoalsPage = lazy(() => import("./pages/GoalsPage"));
const MotionStudioPage = lazy(() => import("./pages/MotionStudioPage"));
const TrainingPage = lazy(() => import("./pages/TrainingPage"));
const AutopilotPage = lazy(() => import("./pages/AutopilotPage"));
const SecurityPage = lazy(() => import("./pages/SecurityPage"));
const IntegrationsPage = lazy(() => import("./pages/IntegrationsPage"));
const MemoryPage = lazy(() => import("./pages/MemoryPage"));
const ProductivityPage = lazy(() => import("./pages/ProductivityPage"));
const NewsPage = lazy(() => import("./pages/NewsPage"));
const OrganisationPage = lazy(() => import("./pages/OrganisationPage"));
const AgentHealthPage = lazy(() => import("./pages/AgentHealthPage"));
const LiveVoicePage = lazy(() => import("./pages/LiveVoicePage"));
const HinaCockpitPage = lazy(() => import("./pages/HinaCockpitPage"));
const TrendClipPage = lazy(() => import("./pages/TrendClipPage"));
const MapsScraperPage = lazy(() => import("./pages/MapsScraperPage"));

function ModeHome() {
  return <Navigate to={MODE_PATHS[getShellState().mode]} replace />;
}

/** Route table, router-agnostic so tests can wrap it in a MemoryRouter. */
export function ShellRoutes() {
  return (
    <Routes>
      <Route path="/dev/voice-lab" element={<App />} />
      <Route element={<ShellLayout />}>
        <Route path="/" element={<ModeHome />} />
        <Route element={<ChatHost />}>
          <Route path="/workspace" element={null} />
          <Route path="/companion" element={null} />
        </Route>
        <Route path="/os" element={<HinaCockpitPage />} />
        <Route path="/trendclip" element={<TrendClipPage />} />
        <Route path="/scraper" element={<MapsScraperPage />} />
        <Route path="/goals" element={<GoalsPage />} />
        <Route path="/studio" element={<MotionStudioPage />} />
        <Route path="/training" element={<TrainingPage />} />
        <Route path="/autopilot" element={<AutopilotPage />} />
        <Route path="/security" element={<SecurityPage />} />
        <Route path="/integrations" element={<IntegrationsPage />} />
        <Route path="/memory" element={<MemoryPage />} />
        <Route path="/productivity" element={<ProductivityPage />} />
        <Route path="/news" element={<NewsPage />} />
        <Route path="/organisation" element={<OrganisationPage />} />
        <Route path="/agent-health" element={<AgentHealthPage />} />
        <Route path="/live" element={<LiveVoicePage />} />
        <Route path="*" element={<ModeHome />} />
      </Route>
    </Routes>
  );
}

export default function ShellApp() {
  return (
    <BrowserRouter>
      <ShellRoutes />
    </BrowserRouter>
  );
}
