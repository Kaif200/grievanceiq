import { NavLink, Navigate, Route, Routes } from "react-router-dom";
import { useApp } from "./auth";
import Login from "./pages/Login";
import Command from "./pages/Command";
import Complaints from "./pages/Complaints";
import Workspace from "./pages/Workspace";
import Safety from "./pages/Safety";
import Geo from "./pages/Geo";
import Offices from "./pages/Offices";
import ModelLab from "./pages/ModelLab";
import Impact from "./pages/Impact";
import Review from "./pages/Review";

const NAV = [
  ["/", "Command centre"], ["/complaints", "Complaint intelligence"], ["/workspace", "AI prediction workspace"],
  ["/safety", "Safety and urgency"], ["/geo", "Geographic intelligence"], ["/offices", "Office performance"],
  ["/models", "Model performance lab"], ["/impact", "Impact and business case"], ["/review", "Review and audit"],
];

export default function App() {
  const { user, ready, logout, scope, setScope, setPeriod } = useApp();
  if (!ready) return null;
  if (!user) return <Routes><Route path="*" element={<Login />} /></Routes>;
  return (
    <div className="flex h-full">
      <aside className="w-60 shrink-0 bg-navy-900 text-neutral-200 flex flex-col">
        <div className="px-5 py-5">
          <div className="text-white text-lg font-medium">Grievance<span className="text-teal-400">IQ</span></div>
          <div className="text-[11px] text-neutral-400 mt-1">Consumer grievance intelligence</div>
        </div>
        <nav className="flex-1 px-2 space-y-0.5">
          {NAV.map(([to, label]) => (
            <NavLink key={to} to={to} end={to === "/"} className={({ isActive }) =>
              `block rounded-lg px-3 py-2 text-sm transition-colors duration-150 ${isActive ? "bg-navy-700 text-white font-medium shadow-[inset_0_1px_0_rgba(255,255,255,0.12)]" : "text-neutral-300 hover:bg-navy-800"}`}>{label}</NavLink>
          ))}
        </nav>
        <div className="p-4 text-xs border-t border-white/10">
          <div className="text-white font-medium">{user.username}</div>
          <div className="text-neutral-400 capitalize">{user.role}</div>
          <button className="mt-2 text-teal-400 hover:underline" onClick={logout}>Sign out</button>
        </div>
      </aside>
      <main className="flex-1 overflow-auto">
        <header className="sticky top-0 z-10 bg-white border-b border-black/10 px-6 py-3 flex flex-wrap items-center gap-3">
          <div className="text-sm font-medium">Data scope</div>
          <select className="inp !w-auto" value={scope.period} onChange={e => setPeriod(e.target.value)}>
            <option value="val">Validation replay (Dec–Jan, outcomes known)</option>
            <option value="test">Hidden-test intake (Feb–Mar, predictions only)</option>
            <option value="live">Officer-entered (demo)</option>
          </select>
          {scope.period !== "live" && (<>
            <span className="text-sm text-neutral-500">Simulated clock</span>
            <input type="datetime-local" className="inp !w-auto" value={scope.asof} onChange={e => setScope({ ...scope, asof: e.target.value })} />
          </>)}
          <div className="ml-auto text-xs text-neutral-500">Masked data · decisions stay with authorised officers</div>
        </header>
        <div className="p-6 space-y-5">
          <Routes>
            <Route path="/" element={<Command />} />
            <Route path="/complaints" element={<Complaints />} />
            <Route path="/workspace" element={<Workspace />} />
            <Route path="/safety" element={<Safety />} />
            <Route path="/geo" element={<Geo />} />
            <Route path="/offices" element={<Offices />} />
            <Route path="/models" element={<ModelLab />} />
            <Route path="/impact" element={<Impact />} />
            <Route path="/review" element={<Review />} />
            <Route path="*" element={<Navigate to="/" />} />
          </Routes>
        </div>
      </main>
    </div>
  );
}
