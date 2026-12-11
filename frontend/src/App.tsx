import React from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { AuthProvider } from './contexts/AuthContext';
import { DashboardPage } from './pages/DashboardPage';
import { AuthPage } from './pages/AuthPage';
import { ScriptStudioPage } from './pages/ScriptStudioPage';
import { Preview25DPage } from './pages/Preview25DPage';
import { StoryStudio25DPage } from './pages/StoryStudio25DPage';
import { ThreadsStudioPage } from './pages/ThreadsStudioPage';

export const App: React.FC = () => {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/" element={<DashboardPage />} />
          <Route path="/auth" element={<AuthPage />} />
          <Route path="/studio" element={<ScriptStudioPage />} />
          <Route path="/studio/:projectId" element={<ScriptStudioPage />} />
          <Route path="/studio-25d" element={<StoryStudio25DPage />} />
          <Route path="/threads-studio" element={<ThreadsStudioPage />} />
          <Route path="/preview-25d" element={<Preview25DPage />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
};

export default App;
