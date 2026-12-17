import React from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { DashboardPage } from './pages/DashboardPage';
import { RenderV7Page } from './pages/RenderV7Page';
import { StoryStudio25DPage } from './pages/StoryStudio25DPage';
import { ThreadsStudioPage } from './pages/ThreadsStudioPage';

export const App: React.FC = () => {
  return (
    <BrowserRouter>
      <Routes>
        <Route path="/" element={<DashboardPage />} />
        <Route path="/studio" element={<StoryStudio25DPage />} />
        {/* Legacy bookmark adapter: keep older frontend links working. */}
        <Route path="/studio-25d" element={<Navigate to="/studio" replace />} />
        <Route path="/threads-studio" element={<ThreadsStudioPage />} />
        {/* Keep old preview bookmarks inside the one Master Studio workspace. */}
        <Route path="/preview-25d" element={<Navigate to="/studio" replace />} />
        {/* Headless frame renderer used by the Master MP4 export worker. */}
        <Route path="/render-v7" element={<RenderV7Page />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
};

export default App;
