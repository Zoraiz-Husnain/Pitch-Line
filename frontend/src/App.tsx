import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { MotionConfig } from "motion/react";
import { BrowserRouter, Route, Routes } from "react-router-dom";
import { AppShell } from "./components/AppShell";
import { ThemeProvider } from "./components/ui/ThemeProvider";
import { ToastProvider } from "./components/ui/Toast";
import { AnalysisWorkspacePage } from "./pages/AnalysisWorkspacePage";
import { HomePage } from "./pages/HomePage";
import { JobProgressPage } from "./pages/JobProgressPage";
import { NewAnalysisPage } from "./pages/NewAnalysisPage";
import { RecentAnalysesPage } from "./pages/RecentAnalysesPage";
import { SettingsPage } from "./pages/SettingsPage";

const defaultQueryClient = new QueryClient({
  defaultOptions: {
    queries: { staleTime: 5000, refetchOnWindowFocus: false },
  },
});

export function AppRoutes() {
  return (
    <ThemeProvider>
      <MotionConfig reducedMotion="user">
        <ToastProvider>
          <AppShell>
            <Routes>
              <Route path="/" element={<HomePage />} />
              <Route path="/new" element={<NewAnalysisPage />} />
              <Route path="/recent" element={<RecentAnalysesPage />} />
              <Route path="/jobs/:jobId" element={<JobProgressPage />} />
              <Route path="/analysis/:jobId" element={<AnalysisWorkspacePage />} />
              <Route path="/settings" element={<SettingsPage />} />
            </Routes>
          </AppShell>
        </ToastProvider>
      </MotionConfig>
    </ThemeProvider>
  );
}

export function App() {
  return (
    <QueryClientProvider client={defaultQueryClient}>
      <BrowserRouter>
        <AppRoutes />
      </BrowserRouter>
    </QueryClientProvider>
  );
}

export default App;
