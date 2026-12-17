import React from 'react';
import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { DashboardPage } from './pages/DashboardPage';
import { Preview25DPage } from './pages/Preview25DPage';
import { RenderV6Page } from './pages/RenderV6Page';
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
        <Route path="/preview-25d" element={<Preview25DPage />} />
        <Route path="/render-v6" element={<RenderV6Page />} />
        <Route path="/render-v7" element={<RenderV7Page />} />
        <Route path="*" element={<Navigate to="/" replace />} />
      </Routes>
    </BrowserRouter>
  );
};

export default App;
