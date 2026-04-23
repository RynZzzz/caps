import React from "react";
import { useNavigate, useLocation } from "react-router-dom";
import {
  Upload, Grid, FileText, BarChart3, TrendingUp, Download, User, Brain,
} from "lucide-react";

const NAV_ITEMS = [
  { name: "Upload",    icon: Upload,     path: "/upload" },
  { name: "Profiling", icon: Grid,       path: "/profiling" },
  { name: "Log",       icon: FileText,   path: "/log" },
  { name: "Visualize", icon: BarChart3,  path: "/visualize" },
  { name: "ML Model",  icon: Brain,      path: "/ml" },
  { name: "Export",    icon: Download,   path: "/export" },
];

export default function AppHeader({ onLogout, extra }) {
  const navigate  = useNavigate();
  const location  = useLocation();

  const displayName = (() => {
    const stored = localStorage.getItem("user_name");
    return !stored || stored === "undefined" || stored === "null" ? "Guest" : stored;
  })();

  return (
    <header className="fixed top-0 left-0 right-0 h-[110px] bg-white border-b border-gray-200 pt-[50px] pb-5 flex justify-between items-end z-10 px-6 lg:px-[100px]">
      {/* Logo */}
      <div className="flex items-center gap-4">
        <div className="flex items-center gap-3">
          <div className="flex items-center gap-2">
            <div className="flex flex-col items-center gap-0.5">
              <div className="w-1.5 h-1.5 bg-[#2980FD] rounded-full" />
              <div className="w-2 h-8 bg-gradient-to-b from-[#2B7FFF] to-[#00B8DB] rounded-full" />
            </div>
            <div className="flex flex-col items-center gap-0.5">
              <div className="w-1.5 h-1.5 bg-[#AE45FC] rounded-full" />
              <div className="w-1.5 h-6 bg-gradient-to-b from-[#AD46FF] to-[#F6339A] rounded-full" />
            </div>
            <div className="flex flex-col items-center gap-0.5">
              <div className="w-1.5 h-1.5 bg-[#50A0FE] rounded-full" />
              <div className="w-2 h-10 bg-gradient-to-b from-[#51A2FF] to-[#9810FA] rounded-full" />
            </div>
          </div>
          <h1 className="text-2xl text-[#0F172A] leading-8">CleanLogic</h1>
        </div>
      </div>

      {/* Nav */}
      <nav className="flex items-center gap-2">
        {NAV_ITEMS.map((item) => {
          const active = location.pathname === item.path;
          return (
            <button
              key={item.path}
              onClick={() => navigate(item.path)}
              className={`h-9 px-4 rounded-[10px] flex items-center gap-2 transition-colors ${
                active
                  ? "bg-gradient-to-b from-[#2B7FFF] to-[#AD46FF] text-white"
                  : "bg-white text-[#4A5565] hover:bg-gray-50"
              }`}
            >
              <item.icon className="w-4 h-4" />
              <span className="text-sm leading-5">{item.name}</span>
            </button>
          );
        })}
      </nav>

      {/* Extra slot (e.g. Save button on Profiling page) */}
      {extra && <div className="flex items-center gap-3">{extra}</div>}

      {/* User */}
      <div className="flex items-center gap-3">
        <div className="flex items-center gap-3 bg-white rounded-[10px] p-2">
          <div className="w-8 h-8 bg-gradient-to-r from-[#2B7FFF] to-[#9810FA] rounded-full flex items-center justify-center shadow-md">
            <User className="w-4 h-4 text-white" />
          </div>
          <div className="w-[140px]">
            <p className="text-sm font-medium text-[#101828] truncate">{displayName}</p>
          </div>
          {onLogout && (
            <button
              type="button"
              onClick={onLogout}
              className="ml-1 text-xs text-[#4A5565] hover:text-[#EF4444]"
            >
              Logout
            </button>
          )}
        </div>
      </div>
    </header>
  );
}
