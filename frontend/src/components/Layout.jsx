import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import {
  Activity,
  Bell,
  BrainCircuit,
  ClipboardList,
  Cpu,
  GitBranch,
  History,
  LayoutDashboard,
  ListOrdered,
  LogOut,
  Menu,
  Radio,
  Search,
  SlidersHorizontal,
  Users,
  X,
} from "lucide-react";
import { alertsApi, assetsApi, healthApi, workOrdersApi } from "../api/services";
import { useAuth } from "../context/AuthContext";
import { useRealtime, useRealtimeRefresh } from "../context/RealtimeContext";
import StatusBadge from "./ui/StatusBadge";

const NAV_GROUPS = [
  {
    group: "Overview & Assets",
    items: [
      { label: "Dashboard", path: "/dashboard", icon: LayoutDashboard, roles: [] },
      { label: "Assets", path: "/assets", icon: Cpu, roles: [] },
      { label: "Sensor Monitoring", path: "/sensors", icon: Activity, roles: [] },
    ],
  },
  {
    group: "Predictive Intelligence",
    items: [
      {
        label: "Risk Prioritization",
        path: "/prioritization",
        icon: ListOrdered,
        roles: ["ADMIN", "MAINTENANCE_MANAGER"],
      },
      {
        label: "AI Insights",
        path: "/ai-insights",
        icon: BrainCircuit,
        roles: ["ADMIN", "MAINTENANCE_MANAGER"],
      },
      {
        label: "Model Retraining",
        path: "/model-ops",
        icon: GitBranch,
        roles: ["ADMIN", "MAINTENANCE_MANAGER"],
      },
    ],
  },
  {
    group: "Maintenance Operations",
    items: [
      {
        label: "Alerts",
        path: "/alerts",
        icon: Bell,
        roles: ["ADMIN", "MAINTENANCE_MANAGER"],
      },
      {
        label: "Work Orders",
        technicianLabel: "My Work Orders",
        path: "/work-orders",
        icon: ClipboardList,
        roles: [],
      },
    ],
  },
  {
    group: "Administration",
    items: [
      {
        label: "Sensor Thresholds",
        path: "/thresholds",
        icon: SlidersHorizontal,
        roles: ["ADMIN"],
      },
      {
        label: "Audit History",
        path: "/thresholds?tab=audits",
        icon: History,
        roles: ["ADMIN"],
      },
      {
        label: "User Management",
        path: "/users",
        icon: Users,
        roles: ["ADMIN"],
      },
    ],
  },
];

function isNavItemActive(itemPath, location) {
  const [targetPathname, targetSearch] = itemPath.split("?");
  if (targetSearch) {
    return location.pathname === targetPathname && location.search === `?${targetSearch}`;
  }
  if (targetPathname === "/thresholds") {
    return location.pathname === "/thresholds" && location.search !== "?tab=audits";
  }
  return location.pathname === targetPathname || location.pathname.startsWith(`${targetPathname}/`);
}

export default function Layout() {
  const { user, logout, hasRole } = useAuth();
  const { connectionState, toasts, dismissToast } = useRealtime();
  const navigate = useNavigate();
  const location = useLocation();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [apiOnline, setApiOnline] = useState(null);
  const [openAlertsCount, setOpenAlertsCount] = useState(0);

  const searchInputRef = useRef(null);
  const searchBoxRef = useRef(null);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchFocused, setSearchFocused] = useState(false);
  const [searchIndex, setSearchIndex] = useState({ loaded: false, assets: [], alerts: [], workOrders: [] });

  const canSeeAlerts = hasRole("ADMIN", "MAINTENANCE_MANAGER");

  const refreshOpenAlertCount = useCallback(() => {
    if (!canSeeAlerts) {
      setOpenAlertsCount(0);
      return;
    }
    alertsApi
      .list({ status: "OPEN" })
      .then((rows) => setOpenAlertsCount(Array.isArray(rows) ? rows.length : 0))
      .catch(() => {});
  }, [canSeeAlerts]);

  useEffect(() => {
    refreshOpenAlertCount();
  }, [refreshOpenAlertCount]);

  useRealtimeRefresh(["alert.created", "alert.updated"], refreshOpenAlertCount);

  const ensureSearchIndex = useCallback(() => {
    if (searchIndex.loaded) return;
    Promise.all([
      assetsApi.list().catch(() => []),
      workOrdersApi.list({ limit: 40 }).catch(() => []),
      canSeeAlerts ? alertsApi.list({ limit: 40 }).catch(() => []) : Promise.resolve([]),
    ]).then(([assets, workOrders, alerts]) => {
      setSearchIndex({ loaded: true, assets, workOrders, alerts });
    });
  }, [canSeeAlerts, searchIndex.loaded]);

  useEffect(() => {
    const onKeyDown = (e) => {
      if (e.key === "/" && !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName)) {
        e.preventDefault();
        searchInputRef.current?.focus();
      } else if (e.key === "Escape") {
        setSearchFocused(false);
        searchInputRef.current?.blur();
      }
    };
    const onClickOutside = (e) => {
      if (searchBoxRef.current && !searchBoxRef.current.contains(e.target)) {
        setSearchFocused(false);
      }
    };
    window.addEventListener("keydown", onKeyDown);
    document.addEventListener("mousedown", onClickOutside);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      document.removeEventListener("mousedown", onClickOutside);
    };
  }, []);

  const searchResults = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return [];
    const results = [];
    for (const a of searchIndex.assets) {
      if (`${a.asset_code} ${a.name} ${a.location} ${a.asset_type}`.toLowerCase().includes(q)) {
        results.push({
          id: `asset-${a.id}`,
          kind: "ASSET",
          title: `${a.asset_code} · ${a.name}`,
          subtitle: `${a.location} · ${a.status}`,
          to: `/assets/${a.id}`,
        });
      }
    }
    for (const wo of searchIndex.workOrders) {
      if (`#${wo.id} ${wo.title || ""} ${wo.description || ""} ${wo.asset_code || ""}`.toLowerCase().includes(q)) {
        results.push({
          id: `wo-${wo.id}`,
          kind: "WORK ORDER",
          title: `WO #${wo.id} · ${wo.title || wo.description || "Maintenance task"}`,
          subtitle: `${wo.priority} · ${wo.status}`,
          to: `/work-orders/${wo.id}`,
        });
      }
    }
    if (canSeeAlerts) {
      for (const al of searchIndex.alerts) {
        if (`${al.alert_type} ${al.description || ""} ${al.severity}`.toLowerCase().includes(q)) {
          results.push({
            id: `al-${al.id}`,
            kind: "ALERT",
            title: `${al.alert_type}`,
            subtitle: `${al.severity} · ${al.status}`,
            to: "/alerts",
          });
        }
      }
    }
    return results.slice(0, 7);
  }, [canSeeAlerts, searchIndex, searchQuery]);

  useEffect(() => {
    let active = true;
    healthApi
      .check()
      .then(() => {
        if (active) setApiOnline(true);
      })
      .catch(() => {
        if (active) setApiOnline(false);
      });
    return () => {
      active = false;
    };
  }, [location.pathname]);

  const isTechnician = user?.role === "TECHNICIAN";

  const visibleGroups = NAV_GROUPS.map((grp) => ({
    ...grp,
    items: grp.items
      .filter((item) => item.roles.length === 0 || hasRole(...item.roles))
      .map((item) => ({
        ...item,
        displayLabel: isTechnician && item.technicianLabel ? item.technicianLabel : item.label,
      })),
  })).filter((grp) => grp.items.length > 0);

  const flatNav = visibleGroups.flatMap((g) => g.items);
  const currentNav =
    flatNav.find((item) => isNavItemActive(item.path, location)) ||
    flatNav.find((item) => location.pathname.startsWith(item.path.split("?")[0]));
  const pageTitle =
    currentNav?.displayLabel ||
    (location.pathname.startsWith("/work-orders/") ? "Work Order Detail" : "Asset Detail");

  const handleLogout = () => {
    logout();
    navigate("/login");
  };

  return (
    <div className="min-h-screen bg-navy-950 text-slate-100 flex">
      {/* Mobile backdrop */}
      {sidebarOpen ? (
        <div
          className="fixed inset-0 z-30 bg-black/60 lg:hidden"
          onClick={() => setSidebarOpen(false)}
        />
      ) : null}

      {/* Sidebar */}
      <aside
        className={`fixed inset-y-0 left-0 z-40 w-64 bg-navy-900 border-r border-navy-800 flex flex-col transform transition-transform duration-200 lg:static lg:translate-x-0 ${
          sidebarOpen ? "translate-x-0" : "-translate-x-full"
        }`}
      >
        <div className="px-5 py-4 border-b border-navy-800 flex items-center justify-between gap-2">
          <div className="flex items-center gap-2.5 min-w-0">
            <img
              src="/aegis-emblem.png"
              alt="AEGIS logo"
              className="w-9 h-9 object-contain shrink-0"
            />
            <div className="min-w-0">
              <p className="text-sm font-bold tracking-wider text-slate-100">AEGIS</p>
              <p className="text-[11px] text-slate-400 leading-tight truncate">
                Asset Intelligence
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={() => setSidebarOpen(false)}
            className="lg:hidden text-slate-400 hover:text-slate-200"
            aria-label="Close navigation"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="px-5 py-2.5 border-b border-navy-800/80 bg-navy-950/40">
          <p className="text-[11px] font-medium text-teal-300/90">
            Predict failures. Explain risks. Prevent downtime.
          </p>
        </div>

        <nav className="flex-1 px-3 py-4 space-y-5 overflow-y-auto">
          {visibleGroups.map((group) => (
            <div key={group.group} className="space-y-1">
              <p className="px-3 pb-1 text-[10px] font-semibold uppercase tracking-wider text-slate-500">
                {group.group}
              </p>
              {group.items.map((item) => {
                const Icon = item.icon;
                const active = isNavItemActive(item.path, location);
                return (
                  <NavLink
                    key={item.path}
                    to={item.path}
                    onClick={() => setSidebarOpen(false)}
                    className={`flex items-center gap-3 px-3 py-2 rounded-lg text-sm font-medium transition-colors ${
                      active
                        ? "bg-teal-500/15 text-teal-300 border border-teal-500/30 shadow-sm"
                        : "text-slate-300 hover:bg-navy-800/80 hover:text-slate-100 border border-transparent"
                    }`}
                  >
                    <Icon className="w-4 h-4 shrink-0" />
                    <span className="truncate flex-1">{item.displayLabel}</span>
                    {item.path === "/alerts" && openAlertsCount > 0 ? (
                      <span className="px-1.5 py-0.5 text-[10px] font-bold rounded-full bg-red-500/20 text-red-300 border border-red-500/40 tabular-nums">
                        {openAlertsCount}
                      </span>
                    ) : null}
                  </NavLink>
                );
              })}
            </div>
          ))}
        </nav>

        {/* User profile section */}
        <div className="p-4 border-t border-navy-800 bg-navy-950/50">
          <div className="min-w-0">
            <p className="text-sm font-medium text-slate-100 truncate">{user?.name}</p>
            <p className="text-xs text-slate-400 truncate">{user?.email}</p>
          </div>
          <div className="mt-2.5 flex items-center justify-between gap-2">
            <StatusBadge value={user?.role} />
            <button
              type="button"
              onClick={handleLogout}
              className="inline-flex items-center gap-1.5 text-xs text-slate-400 hover:text-red-300 px-2 py-1 rounded-md hover:bg-navy-800 transition-colors"
            >
              <LogOut className="w-3.5 h-3.5" />
              <span>Sign out</span>
            </button>
          </div>
        </div>
      </aside>

      {/* Main Content */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-16 bg-navy-900/95 backdrop-blur border-b border-navy-800 px-4 sm:px-6 flex items-center justify-between gap-4 sticky top-0 z-20">
          <div className="flex items-center gap-3 min-w-0">
            <button
              type="button"
              onClick={() => setSidebarOpen(true)}
              className="lg:hidden p-2 rounded-lg text-slate-300 hover:bg-navy-800"
              aria-label="Open navigation"
            >
              <Menu className="w-5 h-5" />
            </button>
            <div className="min-w-0">
              <div className="flex items-center gap-2 text-[11px] text-slate-500">
                <span className="uppercase tracking-wider font-semibold">AEGIS Platform</span>
                <span>/</span>
                <span className="text-slate-400 truncate">{pageTitle}</span>
              </div>
              <h1 className="text-base sm:text-lg font-semibold text-slate-100 truncate leading-tight">
                {pageTitle}
              </h1>
            </div>
          </div>

          <div className="flex items-center gap-2.5 text-xs shrink-0">
            {/* Global Quick Search */}
            <div ref={searchBoxRef} className="relative hidden md:block w-56 lg:w-72">
              <div className="relative flex items-center">
                <Search className="w-3.5 h-3.5 text-slate-400 absolute left-3 pointer-events-none" />
                <input
                  ref={searchInputRef}
                  type="text"
                  value={searchQuery}
                  onFocus={() => {
                    setSearchFocused(true);
                    ensureSearchIndex();
                  }}
                  onChange={(e) => {
                    setSearchQuery(e.target.value);
                    ensureSearchIndex();
                  }}
                  placeholder="Search assets, alerts, work orders..."
                  className="w-full bg-navy-950/90 border border-navy-700/90 focus:border-teal-500/60 rounded-lg pl-8 pr-7 py-1.5 text-xs text-slate-200 placeholder:text-slate-500 focus:outline-none"
                />
                <span className="absolute right-2 px-1.5 py-0.5 rounded bg-navy-800 border border-navy-700 text-[10px] text-slate-400 font-mono">
                  /
                </span>
              </div>

              {searchFocused && searchQuery.trim() ? (
                <div className="absolute right-0 mt-1.5 w-80 bg-navy-900 border border-navy-700 rounded-xl shadow-2xl overflow-hidden z-40">
                  {searchResults.length === 0 ? (
                    <p className="px-3.5 py-3 text-xs text-slate-400">
                      No matching assets, work orders, or alerts.
                    </p>
                  ) : (
                    <ul className="divide-y divide-navy-800 max-h-72 overflow-y-auto">
                      {searchResults.map((hit) => (
                        <li key={hit.id}>
                          <button
                            type="button"
                            onClick={() => {
                              setSearchFocused(false);
                              setSearchQuery("");
                              navigate(hit.to);
                            }}
                            className="w-full text-left px-3.5 py-2.5 hover:bg-navy-800/70 transition-colors"
                          >
                            <div className="flex items-center justify-between gap-2">
                              <span className="text-[10px] font-semibold uppercase tracking-wider text-teal-300">
                                {hit.kind}
                              </span>
                              <span className="text-[10px] text-slate-400 truncate">
                                {hit.subtitle}
                              </span>
                            </div>
                            <p className="text-xs font-medium text-slate-100 truncate mt-0.5">
                              {hit.title}
                            </p>
                          </button>
                        </li>
                      ))}
                    </ul>
                  )}
                </div>
              ) : null}
            </div>

            {canSeeAlerts ? (
              <button
                type="button"
                onClick={() => navigate("/alerts")}
                aria-label="View alerts"
                title="Open active alerts"
                className="relative p-2 rounded-lg bg-navy-950/80 border border-navy-800 hover:border-navy-600 text-slate-300 hover:text-slate-100 transition-colors"
              >
                <Bell className="w-4 h-4" />
                {openAlertsCount > 0 ? (
                  <span className="absolute -top-1 -right-1 min-w-[16px] h-4 px-1 rounded-full bg-red-500 text-white text-[10px] font-bold flex items-center justify-center tabular-nums">
                    {openAlertsCount > 99 ? "99+" : openAlertsCount}
                  </span>
                ) : null}
              </button>
            ) : null}

            <span
              data-testid="ws-status"
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border font-medium ${
                connectionState === "connected"
                  ? "bg-teal-500/10 border-teal-500/30 text-teal-300"
                  : connectionState === "reconnecting"
                  ? "bg-amber-500/10 border-amber-500/30 text-amber-300"
                  : "bg-navy-800 border-navy-700 text-slate-400"
              }`}
              title="Authenticated WebSocket real-time stream"
            >
              <Radio
                className={`w-3.5 h-3.5 ${
                  connectionState === "connected" ? "text-teal-300 animate-pulse" : ""
                }`}
              />
              <span className="hidden sm:inline">
                {connectionState === "connected"
                  ? "Live Sync"
                  : connectionState === "reconnecting"
                  ? "Reconnecting"
                  : "Live Offline"}
              </span>
            </span>

            <span
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full border font-medium ${
                apiOnline === true
                  ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-300"
                  : apiOnline === false
                  ? "bg-red-500/10 border-red-500/30 text-red-300"
                  : "bg-navy-800 border-navy-700 text-slate-400"
              }`}
            >
              <span
                className={`w-2 h-2 rounded-full ${
                  apiOnline === true
                    ? "bg-emerald-400"
                    : apiOnline === false
                    ? "bg-red-400"
                    : "bg-slate-400"
                }`}
              />
              <span>
                {apiOnline === true
                  ? "API Connected"
                  : apiOnline === false
                  ? "API Unreachable"
                  : "Checking API"}
              </span>
            </span>
          </div>
        </header>

        <main className="flex-1 p-4 sm:p-6 max-w-[1440px] w-full mx-auto">
          <Outlet />
        </main>

        {/* Live WebSocket Event Toast Notifications */}
        {toasts.length > 0 ? (
          <div
            aria-live="polite"
            className="fixed bottom-4 right-4 z-50 w-80 max-w-[calc(100vw-2rem)] space-y-2 pointer-events-none"
          >
            {toasts.map((t) => {
              const toneCls =
                t.tone === "critical"
                  ? "border-red-500/50 bg-navy-900/95 text-red-100"
                  : t.tone === "warning"
                  ? "border-amber-500/50 bg-navy-900/95 text-amber-100"
                  : t.tone === "healthy"
                  ? "border-emerald-500/50 bg-navy-900/95 text-emerald-100"
                  : "border-teal-500/40 bg-navy-900/95 text-slate-100";
              return (
                <div
                  key={t.id}
                  className={`pointer-events-auto rounded-xl border px-3.5 py-2.5 shadow-xl backdrop-blur flex items-start justify-between gap-2.5 ${toneCls}`}
                >
                  <div className="min-w-0">
                    <p className="text-xs font-semibold truncate">{t.title}</p>
                    <p className="text-[11px] text-slate-300 mt-0.5 truncate">{t.detail}</p>
                  </div>
                  <button
                    type="button"
                    onClick={() => dismissToast(t.id)}
                    aria-label="Dismiss notification"
                    className="text-slate-400 hover:text-slate-100 shrink-0"
                  >
                    <X className="w-3.5 h-3.5" />
                  </button>
                </div>
              );
            })}
          </div>
        ) : null}
      </div>
    </div>
  );
}
