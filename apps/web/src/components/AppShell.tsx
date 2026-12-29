import { Link, useRouterState } from "@tanstack/react-router";
import { Dialog } from "@base-ui/react/dialog";
import { useState } from "react";
import type { ReactNode } from "react";
import { Button, Tip } from "./ui";

const INFO = {
  settings: {
    title: "Settings",
    text: "Jobs stay on this machine under data/jobs. Caption defaults stay locked.",
  },
  help: {
    title: "Help",
    text: "Drop an MP4 or MOV talking-head clip. Chitram copies it, captions it, and keeps romanized spellings kinaki, gardaichhu, tar.",
  },
} as const;

export function AppShell({ children }: { children: ReactNode }) {
  const path = useRouterState({ select: (s) => s.location.pathname });
  const onEditor = path.startsWith("/projects/");
  const [info, setInfo] = useState<keyof typeof INFO | null>(null);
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
          <Tip label="Settings">
            <Button className="nav-btn" onClick={() => setInfo("settings")}>
              <span className="ms">settings</span>
              <span>Settings</span>
            </Button>
          </Tip>
          <Tip label="Help">
            <Button className="nav-btn" onClick={() => setInfo("help")}>
              <span className="ms">chat_bubble_outline</span>
              <span>Help</span>
            </Button>
          </Tip>
          <Tip label="Profile">
            <Button className="profile" aria-label="Profile">
              <img src="/assets/profile.png" alt="" />
            </Button>
          </Tip>
        </div>
      </aside>
      <main className="workspace">{children}</main>
      <Dialog.Root open={info !== null} onOpenChange={(open) => { if (!open) setInfo(null); }}>
        <Dialog.Portal>
          <Dialog.Backdrop className="overlay" />
          <Dialog.Popup className="dialog dialog-small">
            <div style={{ display: "flex", justifyContent: "space-between", alignItems: "flex-start", gap: 16 }}>
              <Dialog.Title className="dialog-title">{info ? INFO[info].title : ""}</Dialog.Title>
              <Dialog.Close className="icon-sq close" aria-label="Close"><span className="ms sm">close</span></Dialog.Close>
            </div>
            <Dialog.Description className="dialog-text">{info ? INFO[info].text : ""}</Dialog.Description>
            <div className="dialog-actions">
              <Dialog.Close className="primary">OK</Dialog.Close>
            </div>
          </Dialog.Popup>
        </Dialog.Portal>
      </Dialog.Root>
    </div>
  );
}
