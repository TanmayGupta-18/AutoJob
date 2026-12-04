import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AppLayout } from "./layouts/AppLayout";
import {
  ApplicationTrackerPage,
  DashboardPage,
  JobMarketplacePage,
  ProfilePage,
  RecommendationsPage,
  ResumeStudioPage,
  SkillIntelligencePage,
} from "./pages";

export function AppRoutes() {
  return (
    <Routes>
      <Route element={<AppLayout />}>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/jobs" element={<JobMarketplacePage />} />
        <Route path="/recommendations" element={<RecommendationsPage />} />
        <Route path="/skills" element={<SkillIntelligencePage />} />
        <Route path="/resumes" element={<ResumeStudioPage />} />
        <Route path="/applications" element={<ApplicationTrackerPage />} />
        <Route path="/profile" element={<ProfilePage />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Route>
    </Routes>
  );
}

export default function App() {
  return (
    <BrowserRouter>
      <AppRoutes />
    </BrowserRouter>
  );
}
