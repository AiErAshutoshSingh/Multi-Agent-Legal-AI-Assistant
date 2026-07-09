// src/App.tsx
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { Toaster } from 'react-hot-toast';
import { useEffect } from 'react';
import { useAuthStore } from '@/store/authStore';

// Pages
import LandingPage     from '@/pages/LandingPage';
import LoginPage       from '@/pages/LoginPage';
import RegisterPage    from '@/pages/RegisterPage';
import DashboardPage   from '@/pages/DashboardPage';
import ChatPage        from '@/pages/ChatPage';
import DocumentsPage   from '@/pages/DocumentsPage';
import AnalyticsPage   from '@/pages/AnalyticsPage';
import SettingsPage    from '@/pages/SettingsPage';
import KnowledgePage   from '@/pages/KnowledgePage';
import HistoryPage     from '@/pages/HistoryPage';

// Layout
import AppLayout from '@/components/layout/AppLayout';
import AuthGuard from '@/components/layout/AuthGuard';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 1000 * 60 * 5, // 5 minutes
      retry: 1,
    },
  },
});

export default function App() {
  const { isAuthenticated, fetchMe } = useAuthStore();

  useEffect(() => {
    if (isAuthenticated) fetchMe();
  }, []);

  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <Routes>
          {/* Public */}
          <Route path="/"         element={<LandingPage />} />
          <Route path="/login"    element={<LoginPage />} />
          <Route path="/register" element={<RegisterPage />} />

          {/* Protected */}
          <Route element={<AuthGuard />}>
            <Route element={<AppLayout />}>
              <Route path="/dashboard"  element={<DashboardPage />} />
              <Route path="/chat"       element={<ChatPage />} />
              <Route path="/chat/:id"   element={<ChatPage />} />
              <Route path="/documents"  element={<DocumentsPage />} />
              <Route path="/analytics"  element={<AnalyticsPage />} />
              <Route path="/knowledge"  element={<KnowledgePage />} />
              <Route path="/history"    element={<HistoryPage />} />
              <Route path="/settings"   element={<SettingsPage />} />
              <Route path="/app"        element={<Navigate to="/dashboard" replace />} />
            </Route>
          </Route>

          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>

      <Toaster
        position="top-right"
        toastOptions={{
          style: {
            background: '#16161f',
            color: '#e2e8f0',
            border: '1px solid rgba(255,255,255,0.08)',
            borderRadius: '12px',
            fontSize: '13px',
          },
          success: { iconTheme: { primary: '#10b981', secondary: '#fff' } },
          error:   { iconTheme: { primary: '#ef4444', secondary: '#fff' } },
        }}
      />
    </QueryClientProvider>
  );
}
