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
      activeClass: 'bg-white/15 border-white/25 text-white',
    },
    {
      to: '/studio-25d',
      label: '2.5D Studio',
      icon: Film,
      isActive: pathname.startsWith('/studio-25d') || pathname.startsWith('/preview-25d'),
      activeClass: 'bg-amber-400/20 border-amber-400/50 text-amber-200',
    },
    {
      to: '/threads-studio',
      label: 'Threads Studio',
      icon: MessageSquare,
      isActive: pathname.startsWith('/threads-studio'),
      activeClass: 'bg-fuchsia-500/20 border-fuchsia-400/50 text-fuchsia-200',
    },
  ];

  return (
    <header className="sticky top-0 z-40 bg-[#0d0e14]/90 backdrop-blur-xl border-b border-white/10 px-4 sm:px-6 py-2.5 flex items-center justify-between gap-3">
      <Link to="/" className="flex items-center gap-2.5 group shrink-0">
        <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-indigo-500 via-fuchsia-500 to-amber-400 flex items-center justify-center shadow-md shadow-indigo-500/20 group-hover:scale-105 transition">
          <Film className="w-4 h-4 text-white" />
        </div>
        <span className="font-extrabold text-sm sm:text-base text-white tracking-tight">
          YTBER Studio
        </span>
      </Link>

      <nav className="flex items-center gap-1.5" aria-label="Điều hướng chính">
        {navItems.map((item) => {
          const Icon = item.icon;
          return (
            <Link
              key={item.to}
              to={item.to}
              className={`flex items-center gap-1.5 text-xs sm:text-sm font-semibold px-3 py-1.5 rounded-lg border transition ${
                item.isActive
                  ? item.activeClass
                  : 'bg-transparent hover:bg-white/[0.06] border-transparent text-gray-300 hover:text-white'
              }`}
            >
              <Icon className="w-3.5 h-3.5 shrink-0" />
              <span>{item.label}</span>
            </Link>
          );
        })}
      </nav>
    </header>
  );
};
