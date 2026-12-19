import React from 'react';
import { Header } from '../components/layout/Header';
import { MasterStudioPanel } from '../components/studio/EngineV7Panel';

/** Single entry point for importing, previewing, and exporting a Master Studio project. */
export const StoryStudio25DPage: React.FC = () => (
  <div className="min-h-screen bg-[#110f1a] text-[#f5efe6] font-sans flex flex-col">
    <Header />
    <main className="max-w-[1520px] w-full mx-auto px-4 sm:px-6 py-4 flex-1">
      <MasterStudioPanel />
    </main>
  </div>
);

export default StoryStudio25DPage;
