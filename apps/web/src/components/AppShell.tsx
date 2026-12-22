import { Link, useRouterState } from "@tanstack/react-router";
import type { ReactNode } from "react";

export function AppShell({ children }: { children: ReactNode }) {
  const path = useRouterState({ select: (s) => s.location.pathname });
  const onEditor = path.startsWith("/projects/");
  return (
    <div className="app-shell" id="app">
      <aside className="nav">
        <div className="nav-top">
          <div className="logo" title="Chitram">
            <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true">
              <path d="M2 4.5h12v7H2z" fill="none" stroke="#faf7f2" strokeWidth="1.6" />
              <path d="M5 11.5h6" stroke="#fcbe11" strokeWidth="1.8" />
            </svg>
          </div>
          <Link to="/" className="nav-btn">
            <span className="ms">home</span>
            <span>Home</span>
          </Link>
          <Link to="/" className={`nav-btn ${path === "/" || onEditor ? "active" : ""}`}>
            <span className="ms">folder</span>
            <span>Projects</span>
          </Link>
        </div>
        <div className="nav-bottom">
          <button className="nav-btn" type="button" onClick={() => alert("Jobs stay on this machine under data/jobs. Caption defaults stay locked.")}>
            <span className="ms">settings</span>
            <span>Settings</span>
          </button>
          <button className="nav-btn" type="button" onClick={() => alert("Drop an MP4 or MOV talking-head clip. Chitram copies it, captions it, and keeps romanized spellings kinaki, gardaichhu, tar.")}>
            <span className="ms">chat_bubble_outline</span>
            <span>Help</span>
          </button>
          <button className="profile" type="button" title="Profile">
            <img src="/assets/profile.png" alt="" />
          </button>
        </div>
      </aside>
      <main className="workspace">{children}</main>
    </div>
  );
}
