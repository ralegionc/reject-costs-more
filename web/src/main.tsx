import { StrictMode, useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Link, Route, Routes } from "react-router";
import { api, type Me } from "./api";
import "./index.css";
import LabelPage from "./pages/LabelPage";
import Overview from "./pages/Overview";
import SitePage from "./pages/SitePage";

function Account() {
  const [me, setMe] = useState<Me | null>(null);
  useEffect(() => { api.me().then(setMe).catch(() => setMe(null)); }, []);
  if (!me?.enabled) return null;
  if (!me.user) return <a href="/api/auth/login" className="text-sm text-ink-2 hover:text-ink">Sign in with GitHub</a>;
  return (
    <form method="post" action="/api/auth/logout" className="flex items-center gap-3 text-sm text-ink-2">
      {me.user.login}<button className="hover:text-ink">Sign out</button>
    </form>
  );
}

function Shell() {
  return (
    <div className="mx-auto max-w-6xl px-5 pb-20">
      <header className="flex items-baseline justify-between border-b border-line py-5">
        <Link to="/" className="text-lg font-semibold tracking-tight text-ink no-underline">
          Reject Costs More
        </Link>
        <div className="flex items-center gap-5">
          <span className="hidden text-sm text-ink-2 sm:inline">Weekly cookie-banner audit of Quebec websites</span>
          <Account />
        </div>
      </header>
      <Routes>
        <Route path="/" element={<Overview />} />
        <Route path="/sites/:id" element={<SitePage />} />
        <Route path="/label" element={<LabelPage />} />
      </Routes>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <BrowserRouter>
      <Shell />
    </BrowserRouter>
  </StrictMode>,
);
