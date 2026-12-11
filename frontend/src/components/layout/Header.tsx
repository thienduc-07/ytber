import React from 'react';
import { Link, useLocation } from 'react-router-dom';
import { Film, LayoutDashboard, MessageSquare } from 'lucide-react';

export const Header: React.FC = () => {
  const { pathname } = useLocation();

  const navItems = [
    {
      to: '/',
      label: 'Dashboard',
      icon: LayoutDashboard,
      isActive: pathname === '/',
      activeClass:
        'bg-white/15 border-white/30 text-white shadow-sm shadow-white/5',
    },
    {
      to: '/studio-25d',
      label: '2.5D Story Studio',
      icon: Film,
      isActive: pathname.startsWith('/studio-25d') || pathname.startsWith('/preview-25d'),
      activeClass:
        'bg-[#ffae4a]/20 border-[#ffae4a]/50 text-[#ffd08a] shadow-sm shadow-[#ffae4a]/10',
    },
    {
      to: '/threads-studio',
      label: 'Threads Studio',
      icon: MessageSquare,
      isActive: pathname.startsWith('/threads-studio'),
      activeClass:
        'bg-fuchsia-500/20 border-fuchsia-400/50 text-fuchsia-200 shadow-sm shadow-fuchsia-500/10',
    },
  ];

  return (
    <header className="sticky top-0 z-40 bg-[#0d0d12]/85 backdrop-blur-xl border-b border-white/10 px-4 sm:px-6 py-3 flex flex-wrap items-center justify-between gap-3">
      <Link to="/" className="flex items-center gap-3 group shrink-0">
        <div className="w-9 h-9 rounded-xl bg-gradient-to-br from-indigo-500 via-purple-500 to-amber-400 flex items-center justify-center shadow-lg shadow-indigo-500/20 group-hover:scale-105 transition">
          <Film className="w-5 h-5 text-white" />
        </div>
        <div>
          <span className="font-extrabold text-base sm:text-lg text-white tracking-tight flex items-center gap-1.5">
            AI VIDEO STUDIO
            <span className="text-[10px] bg-indigo-500/20 border border-indigo-400/30 text-indigo-200 px-2 py-0.5 rounded-full font-bold">
              VN
            </span>
          </span>
          <p className="text-[11px] text-gray-400 hidden sm:block">
            2.5D Story & Threads Reader Hub
          </p>
        </div>
      </Link>

      <nav className="flex items-center gap-2" aria-label="Điều hướng chính">
        {navItems.map((item) => {
          const Icon = item.icon;
          return (
            <Link
              key={item.to}
              to={item.to}
              className={`flex items-center gap-2 text-xs sm:text-sm font-semibold px-3.5 py-2 rounded-xl border transition ${
                item.isActive
                  ? item.activeClass
                  : 'bg-white/[0.03] hover:bg-white/[0.08] border-white/10 text-gray-300 hover:text-white'
              }`}
            >
              <Icon className="w-4 h-4 shrink-0" />
              <span>{item.label}</span>
            </Link>
          );
        })}
      </nav>
    </header>
  );
};
