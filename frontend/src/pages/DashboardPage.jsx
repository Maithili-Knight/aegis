import { useCallback, useEffect, useMemo, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  Activity,
  AlertOctagon,
  AlertTriangle,
  ArrowRight,
  Bell,
  BrainCircuit,
  CheckCircle2,
  ClipboardList,
  Cpu,
  Gauge,
  History,
  Radar,
  RefreshCw,
  ShieldCheck,
  SlidersHorizontal,
  Users,
  Workflow,
} from "lucide-react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import {
  alertsApi,
  assetsApi,
  sensorsApi,
  thresholdsApi,
  workOrdersApi,
} from "../api/services";
import SectionCard from "../components/ui/SectionCard";
import StatCard from "../components/ui/StatCard";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/States";
import StatusBadge from "../components/ui/StatusBadge";
import { useAuth } from "../context/AuthContext";
import { useRealtimeRefresh } from "../context/RealtimeContext";
import { formatDateTime, parseAlertDescription } from "../utils/diagnostics";

const ACTIVE_WO_STATUSES = new Set(["OPEN", "ASSIGNED", "IN_PROGRESS", "ON_HOLD"]);
const CHART_SENSORS = ["PS1", "EPS1", "FS1", "TS1", "VS1", "SE"];

function formatShortTime(isoStr) {
  if (!isoStr) return "";
  const d = new Date(isoStr);
  if (Number.isNaN(d.getTime())) return "";
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

function formatRelativeTime(isoStr) {
  if (!isoStr) return "—";
  const ts = new Date(isoStr).getTime();
  if (Number.isNaN(ts)) return "—";
  const diffMins = Math.max(0, Math.round((Date.now() - ts) / 60000));
  if (diffMins < 1) return "just now";
  if (diffMins < 60) return `${diffMins}m ago`;
  const diffHours = Math.round(diffMins / 60);
  if (diffHours < 24) return `${diffHours}h ago`;
  return `${Math.round(diffHours / 24)}d ago`;
}

function AssetHealthTopology({ items, onSelectAsset }) {
  const nodes = items.slice(0, 4);
  const coords = [
    { x: 90, y: 52 },
    { x: 245, y: 42 },
    { x: 95, y: 152 },
    { x: 250, y: 146 },
  ];

  if (nodes.length === 0) {
    return (
      <EmptyState
        title="No registered assets"
        description="Register hydraulic assets to render live topology health nodes."
      />
    );
  }

  return (
    <div className="relative rounded-xl bg-navy-950/90 border border-navy-800/90 p-3 overflow-hidden">
      <svg
        viewBox="0 0 340 200"
        className="w-full h-44 select-none"
        role="img"
        aria-label="Hydraulic pump health topology"
      >
        <defs>
          <radialGradient id="plantGlow" cx="50%" cy="50%" r="55%">
            <stop offset="0%" stopColor="#14b8a6" stopOpacity="0.16" />
            <stop offset="100%" stopColor="#050b16" stopOpacity="0" />
          </radialGradient>
        </defs>
        <rect x="0" y="0" width="340" height="200" fill="url(#plantGlow)" />

        {/* Subtle floor grid */}
        <g stroke="#1e293b" strokeWidth="0.6" opacity="0.55">
          <line x1="20" y1="100" x2="320" y2="100" />
          <line x1="170" y1="15" x2="170" y2="185" />
          <polygon points="170,22 308,100 170,178 32,100" fill="none" strokeDasharray="3 3" />
        </g>

        {/* Hydraulic manifold lines connecting pumps to central collector */}
        <g stroke="#334155" strokeWidth="2" strokeLinecap="round">
          {nodes.map((item, idx) => {
            const pt = coords[idx];
            return (
              <line
                key={`pipe-${item.asset.id}`}
                x1={pt.x}
                y1={pt.y}
                x2="170"
                y2="100"
                strokeDasharray="4 3"
              />
            );
          })}
        </g>

        {/* Central Hydraulic Collector Hub */}
        <g transform="translate(170, 100)">
          <rect
            x="-22"
            y="-14"
            width="44"
            height="28"
            rx="6"
            fill="#0f172a"
            stroke="#38bdf8"
            strokeOpacity="0.45"
            strokeWidth="1.2"
          />
          <text
            x="0"
            y="-1"
            textAnchor="middle"
            fill="#cbd5e1"
            fontSize="7.5"
            fontWeight="700"
          >
            HYD LOOP
          </text>
          <text x="0" y="8" textAnchor="middle" fill="#5eead4" fontSize="6.5">
            {nodes.length} UNITS
          </text>
        </g>

        {/* Individual Pump Health Ring Nodes */}
        {nodes.map((item, idx) => {
          const pt = coords[idx];
          const pred = item.latest_prediction;
          const score = pred ? Math.round(Number(pred.derived_health_score) || 0) : null;
          const radius = 19;
          const circumference = 2 * Math.PI * radius;
          const dashOffset =
            score !== null ? circumference * (1 - Math.max(0, Math.min(100, score)) / 100) : 0;
          const ringColor =
            score === null
              ? "#64748b"
              : score >= 70
              ? "#10b981"
              : score >= 40
              ? "#f59e0b"
              : "#ef4444";

          return (
            <g
              key={item.asset.id}
              transform={`translate(${pt.x}, ${pt.y})`}
              onClick={() => onSelectAsset(item.asset.id)}
              className="cursor-pointer group"
            >
              <circle r="24" fill="#070f20" stroke="#1e293b" strokeWidth="1" />
              <circle
                r={radius}
                fill="none"
                stroke="#1e293b"
                strokeWidth="3.2"
              />
              {score !== null ? (
                <circle
                  r={radius}
                  fill="none"
                  stroke={ringColor}
                  strokeWidth="3.2"
                  strokeLinecap="round"
                  strokeDasharray={circumference}
                  strokeDashoffset={dashOffset}
                  transform="rotate(-90)"
                />
              ) : null}
              <text
                x="0"
                y="3.5"
                textAnchor="middle"
                fill="#f8fafc"
                fontSize="11"
                fontWeight="700"
              >
                {score !== null ? score : "--"}
              </text>
              <rect
                x="-34"
                y="24"
                width="68"
                height="13"
                rx="4"
                fill="#0f172a"
                stroke="#334155"
                strokeWidth="0.7"
              />
              <text
                x="0"
                y="33"
                textAnchor="middle"
                fill="#5eead4"
                fontSize="7"
                fontWeight="600"
              >
                {item.asset.asset_code}
              </text>
            </g>
          );
        })}
      </svg>
    </div>
  );
}

export default function DashboardPage() {
  const { user, hasRole } = useAuth();
  const isAdmin = hasRole("ADMIN");
  const canManageOps = hasRole("ADMIN", "MAINTENANCE_MANAGER");
  const navigate = useNavigate();

  const [prioritized, setPrioritized] = useState([]);
  const [alerts, setAlerts] = useState([]);
  const [workOrders, setWorkOrders] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const [selectedAssetId, setSelectedAssetId] = useState("");
  const [selectedSensor, setSelectedSensor] = useState("PS1");
  const [sensorTrend, setSensorTrend] = useState([]);
  const [trendLoading, setTrendLoading] = useState(false);
  const [effectiveThreshold, setEffectiveThreshold] = useState(null);

  const loadDashboard = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const [prioData, alertsData, woData] = await Promise.all([
        assetsApi.prioritized(),
        alertsApi.list({ limit: 100 }),
        workOrdersApi.list({ limit: 30 }),
      ]);
      const items = prioData.assets || [];
      setPrioritized(items);
      setAlerts(alertsData || []);
      setWorkOrders(woData || []);
      setSelectedAssetId((prev) => {
        if (prev && items.some((i) => String(i.asset.id) === String(prev))) {
          return prev;
        }
        const preferred =
          items.find((i) => i.latest_prediction) || items[0];
        return preferred ? String(preferred.asset.id) : "";
      });
    } catch (err) {
      setError(err.message || "Failed to load dashboard intelligence.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadDashboard();
  }, [loadDashboard]);

  const loadTrend = useCallback(async () => {
    if (!selectedAssetId) {
      setSensorTrend([]);
      return;
    }
    setTrendLoading(true);
    try {
      const [readings, effData] = await Promise.all([
        sensorsApi.getHistory(selectedAssetId, { sensor_type: selectedSensor, limit: 40 }),
        isAdmin
          ? thresholdsApi.getEffective(selectedAssetId).catch(() => null)
          : Promise.resolve(null),
      ]);
      const chronological = [...(readings || [])].reverse().map((r) => ({
        time: formatShortTime(r.timestamp),
        fullTime: formatDateTime(r.timestamp),
        value: Number(r.value),
        unit: r.unit,
        isSimulated: Boolean(r.is_simulated),
      }));
      setSensorTrend(chronological);

      const resolvedRule = effData?.sensors?.find(
        (s) => s.sensor_type === selectedSensor && s.configured
      )?.threshold;
      setEffectiveThreshold(resolvedRule || null);
    } catch {
      setSensorTrend([]);
      setEffectiveThreshold(null);
    } finally {
      setTrendLoading(false);
    }
  }, [isAdmin, selectedAssetId, selectedSensor]);

  useEffect(() => {
    loadTrend();
  }, [loadTrend]);

  useRealtimeRefresh(
    [
      "sensor.ingested",
      "prediction.generated",
      "alert.created",
      "alert.updated",
      "work_order.created",
      "work_order.assigned",
      "work_order.status_changed",
      "maintenance_log.recorded",
      "model.promoted",
      "model.rolled_back",
    ],
    () => {
      loadDashboard();
      loadTrend();
    }
  );

  const assetMap = useMemo(
    () => Object.fromEntries(prioritized.map((item) => [item.asset.id, item.asset])),
    [prioritized]
  );

  // Fleet KPI derivations strictly from live API records
  const totalAssets = prioritized.length;
  const healthyAssets = prioritized.filter(
    (p) =>
      p.asset.status === "OPERATIONAL" &&
      p.priority_tier === "LOW" &&
      p.latest_prediction?.predicted_condition !== "SEVERE_LEAKAGE"
  ).length;
  const criticalAssets = prioritized.filter(
    (p) =>
      p.asset.status === "CRITICAL" ||
      p.priority_tier === "CRITICAL" ||
      p.latest_prediction?.predicted_condition === "SEVERE_LEAKAGE"
  ).length;
  const atRiskAssets = prioritized.filter((p) => {
    const isCrit =
      p.asset.status === "CRITICAL" ||
      p.priority_tier === "CRITICAL" ||
      p.latest_prediction?.predicted_condition === "SEVERE_LEAKAGE";
    if (isCrit) return false;
    return (
      p.asset.status === "WARNING" ||
      p.asset.status === "UNDER_MAINTENANCE" ||
      p.priority_tier === "HIGH" ||
      p.priority_tier === "MEDIUM" ||
      p.latest_prediction?.predicted_condition === "WEAK_LEAKAGE"
    );
  }).length;

  const scoredItems = prioritized.filter((p) => p.latest_prediction);
  const avgFleetHealth =
    scoredItems.length > 0
      ? (
          scoredItems.reduce(
            (sum, p) => sum + (Number(p.latest_prediction.derived_health_score) || 0),
            0
          ) / scoredItems.length
        ).toFixed(1)
      : "—";

  const activeAlerts = alerts.filter((a) => a.status !== "RESOLVED");
  const openAlerts = alerts.filter((a) => a.status === "OPEN");
  const criticalAlertCount = openAlerts.filter((a) => a.severity === "CRITICAL").length;

  const alertSeverityCounts = {
    CRITICAL: activeAlerts.filter((a) => a.severity === "CRITICAL").length,
    HIGH: activeAlerts.filter((a) => a.severity === "HIGH").length,
    MEDIUM: activeAlerts.filter((a) => a.severity === "MEDIUM").length,
    LOW: activeAlerts.filter((a) => a.severity === "LOW").length,
  };

  const activeWorkOrders = workOrders.filter((w) => ACTIVE_WO_STATUSES.has(w.status));
  const inProgressWoCount = activeWorkOrders.filter((w) => w.status === "IN_PROGRESS").length;

  const conditionCounts = prioritized.reduce(
    (acc, item) => {
      const cond = item.latest_prediction?.predicted_condition || "UNSCORED";
      acc[cond] = (acc[cond] || 0) + 1;
      return acc;
    },
    { NO_LEAKAGE: 0, WEAK_LEAKAGE: 0, SEVERE_LEAKAGE: 0, UNSCORED: 0 }
  );

  const selectedPrioItem = prioritized.find(
    (p) => String(p.asset.id) === String(selectedAssetId)
  );
  const activeModelVersion =
    scoredItems[0]?.latest_prediction?.model_version || "v1.0.0";

  // Unified real System & Maintenance Activity timeline
  const activityFeed = useMemo(() => {
    const events = [];
    for (const wo of workOrders.slice(0, 8)) {
      events.push({
        id: `wo-${wo.id}`,
        kind: "WORK_ORDER",
        title: `Work Order #${wo.id} · ${wo.status}`,
        detail: `${wo.asset_code || `Asset #${wo.asset_id}`} · ${
          wo.assigned_to_name || "Unassigned"
        }`,
        ts: wo.updated_at || wo.created_at,
        tone:
          wo.status === "COMPLETED"
            ? "healthy"
            : wo.priority === "CRITICAL"
            ? "critical"
            : "info",
        to: `/work-orders/${wo.id}`,
      });
    }
    for (const p of scoredItems) {
      const pred = p.latest_prediction;
      events.push({
        id: `pred-${p.asset.id}-${pred.id}`,
        kind: "PREDICTION",
        title: `AI Inference · ${pred.predicted_condition}`,
        detail: `${p.asset.asset_code} · Health ${Number(
          pred.derived_health_score
        ).toFixed(1)}/100`,
        ts: pred.prediction_timestamp,
        tone:
          pred.predicted_condition === "SEVERE_LEAKAGE"
            ? "critical"
            : pred.predicted_condition === "WEAK_LEAKAGE"
            ? "warning"
            : "healthy",
        to: canManageOps ? `/ai-insights?assetId=${p.asset.id}` : `/assets/${p.asset.id}`,
      });
    }
    for (const al of openAlerts.slice(0, 5)) {
      events.push({
        id: `alert-${al.id}`,
        kind: "ALERT",
        title: al.alert_type,
        detail: `${assetMap[al.asset_id]?.asset_code || `Asset #${al.asset_id}`} · ${al.severity}`,
        ts: al.created_at,
        tone: al.severity === "CRITICAL" ? "critical" : "warning",
        to: canManageOps ? "/alerts" : `/assets/${al.asset_id}`,
      });
    }
    return events
      .sort((a, b) => new Date(b.ts || 0) - new Date(a.ts || 0))
      .slice(0, 6);
  }, [assetMap, canManageOps, openAlerts, scoredItems, workOrders]);

  const hasSimulatedTrend = sensorTrend.some((p) => p.isSimulated);

  return (
    <div className="space-y-5">
      {/* Executive Header + Compact Role Strip */}
      <div className="flex flex-col xl:flex-row xl:items-center justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2.5">
            <h2 className="text-lg sm:text-xl font-semibold text-slate-100">
              AI Industrial Intelligence Overview
            </h2>
            <StatusBadge value={user?.role} />
          </div>
          <p className="text-xs text-slate-400 mt-0.5">
            {isAdmin
              ? "Administrator governance: live telemetry, physical thresholds, fleet diagnostics, and model controls."
              : canManageOps
              ? "Operations visibility: hydraulic pump health, explainable SHAP risk drivers, alerts, and work-order dispatch."
              : "Technician execution summary: assigned maintenance tasks, asset readings, and repair logs."}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {isAdmin ? (
            <>
              <Link
                to="/users"
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-navy-900 hover:bg-navy-800 border border-navy-700 text-xs text-slate-200"
              >
                <Users className="w-3.5 h-3.5 text-teal-300" />
                <span>Users</span>
              </Link>
              <Link
                to="/thresholds"
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-navy-900 hover:bg-navy-800 border border-navy-700 text-xs text-slate-200"
              >
                <SlidersHorizontal className="w-3.5 h-3.5 text-teal-300" />
                <span>Thresholds</span>
              </Link>
              <Link
                to="/thresholds?tab=audits"
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-navy-900 hover:bg-navy-800 border border-navy-700 text-xs text-slate-200"
              >
                <History className="w-3.5 h-3.5 text-teal-300" />
                <span>Audits</span>
              </Link>
            </>
          ) : canManageOps ? (
            <>
              <Link
                to="/prioritization"
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-navy-900 hover:bg-navy-800 border border-navy-700 text-xs text-slate-200"
              >
                <span>Risk Ranking</span>
              </Link>
              <Link
                to="/work-orders"
                className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-teal-500/15 hover:bg-teal-500/25 border border-teal-500/35 text-xs text-teal-300 font-medium"
              >
                <ClipboardList className="w-3.5 h-3.5" />
                <span>Work Orders</span>
              </Link>
            </>
          ) : (
            <Link
              to="/work-orders"
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-teal-500 hover:bg-teal-400 text-navy-950 font-semibold text-xs"
            >
              <ClipboardList className="w-3.5 h-3.5" />
              <span>My Work Orders</span>
            </Link>
          )}
          <button
            type="button"
            onClick={() => {
              loadDashboard();
              loadTrend();
            }}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-navy-900 border border-navy-700 hover:bg-navy-800 text-xs font-medium text-slate-200"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      {error ? <ErrorState message={error} onRetry={loadDashboard} /> : null}

      {/* Row 1: 5 Executive Real-Data KPI Cards */}
      <div className="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-5 gap-3.5">
        <StatCard
          label="Assets Monitored"
          value={loading ? "—" : totalAssets}
          helper={loading ? "Registered units" : `${healthyAssets} healthy · ${criticalAssets} critical`}
          icon={Cpu}
        />
        <StatCard
          label="Open Alerts"
          value={loading ? "—" : openAlerts.length}
          helper={
            loading
              ? "Active alert queue"
              : `${criticalAlertCount} critical unacknowledged`
          }
          icon={Bell}
          tone={criticalAlertCount > 0 ? "critical" : openAlerts.length > 0 ? "warning" : "default"}
        />
        <StatCard
          label="Avg Health Index"
          value={loading ? "—" : avgFleetHealth === "—" ? "—" : `${avgFleetHealth}`}
          helper={
            loading
              ? "Heuristic 0–100 index"
              : `${scoredItems.length}/${totalAssets} scored (heuristic)`
          }
          icon={Gauge}
          tone="healthy"
        />
        <StatCard
          label="Leakage & At-Risk"
          value={loading ? "—" : criticalAssets + atRiskAssets}
          helper={
            loading
              ? "Weak & severe classes"
              : `${conditionCounts.SEVERE_LEAKAGE} severe · ${conditionCounts.WEAK_LEAKAGE} weak`
          }
          icon={AlertTriangle}
          tone={criticalAssets > 0 ? "critical" : atRiskAssets > 0 ? "warning" : "default"}
        />
        <StatCard
          label="Active Work Orders"
          value={loading ? "—" : activeWorkOrders.length}
          helper={loading ? "Maintenance queue" : `${inProgressWoCount} in progress`}
          icon={ClipboardList}
          tone="info"
        />
      </div>

      {/* Row 2: 4-Column Middle Bento Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-12 gap-4 items-stretch">
        {/* Card A: Asset Health Overview Topology */}
        <div className="xl:col-span-4 flex flex-col">
          <SectionCard
            title="Asset Health Overview"
            subtitle="Live heuristic health rings across hydraulic loop"
            icon={Cpu}
            action={
              <Link
                to="/assets"
                className="inline-flex items-center gap-1 text-xs font-medium text-teal-300 hover:text-teal-200"
              >
                <span>View all assets</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </Link>
            }
          >
            {loading ? (
              <LoadingState message="Loading topology..." />
            ) : (
              <div className="space-y-3">
                <AssetHealthTopology
                  items={prioritized}
                  onSelectAsset={(id) => navigate(`/assets/${id}`)}
                />
                <div className="grid grid-cols-4 gap-1.5 text-center">
                  <div className="px-2 py-1.5 rounded-lg bg-emerald-500/10 border border-emerald-500/20">
                    <p className="text-[10px] text-emerald-300 truncate">Healthy</p>
                    <p className="text-sm font-bold text-slate-100 tabular-nums">
                      {conditionCounts.NO_LEAKAGE}
                    </p>
                  </div>
                  <div className="px-2 py-1.5 rounded-lg bg-amber-500/10 border border-amber-500/20">
                    <p className="text-[10px] text-amber-300 truncate">Weak</p>
                    <p className="text-sm font-bold text-slate-100 tabular-nums">
                      {conditionCounts.WEAK_LEAKAGE}
                    </p>
                  </div>
                  <div className="px-2 py-1.5 rounded-lg bg-red-500/10 border border-red-500/20">
                    <p className="text-[10px] text-red-300 truncate">Severe</p>
                    <p className="text-sm font-bold text-slate-100 tabular-nums">
                      {conditionCounts.SEVERE_LEAKAGE}
                    </p>
                  </div>
                  <div className="px-2 py-1.5 rounded-lg bg-navy-800/80 border border-navy-700">
                    <p className="text-[10px] text-slate-400 truncate">Unscored</p>
                    <p className="text-sm font-bold text-slate-100 tabular-nums">
                      {conditionCounts.UNSCORED}
                    </p>
                  </div>
                </div>
              </div>
            )}
          </SectionCard>
        </div>

        {/* Card B: Alert Summary */}
        <div className="xl:col-span-2 flex flex-col">
          <SectionCard
            title="Alert Summary"
            subtitle="Active severity"
            action={
              canManageOps ? (
                <Link to="/alerts" className="text-xs text-teal-300 hover:text-teal-200">
                  View all
                </Link>
              ) : null
            }
          >
            <div className="space-y-2.5">
              {[
                { label: "Critical", count: alertSeverityCounts.CRITICAL, cls: "text-red-400", dot: "bg-red-500" },
                { label: "High", count: alertSeverityCounts.HIGH, cls: "text-orange-300", dot: "bg-orange-400" },
                { label: "Medium", count: alertSeverityCounts.MEDIUM, cls: "text-amber-300", dot: "bg-amber-400" },
                { label: "Low", count: alertSeverityCounts.LOW, cls: "text-sky-300", dot: "bg-sky-400" },
              ].map((row) => (
                <div
                  key={row.label}
                  className="flex items-center justify-between px-2.5 py-2 rounded-lg bg-navy-950/70 border border-navy-800/80"
                >
                  <div className="flex items-center gap-2">
                    <span className={`w-2 h-2 rounded-full ${row.dot}`} />
                    <span className="text-xs text-slate-300">{row.label}</span>
                  </div>
                  <span className={`text-sm font-bold tabular-nums ${row.cls}`}>
                    {loading ? "—" : row.count}
                  </span>
                </div>
              ))}
              <div className="flex items-center justify-between pt-2 border-t border-navy-800 text-xs">
                <span className="text-slate-400 font-medium">Total Active</span>
                <span className="text-base font-bold text-slate-100 tabular-nums">
                  {loading ? "—" : activeAlerts.length}
                </span>
              </div>
            </div>
          </SectionCard>
        </div>

        {/* Card C: Recent Alerts */}
        <div className="xl:col-span-3 flex flex-col">
          <SectionCard
            title="Recent Alerts"
            subtitle={`${openAlerts.length} open`}
            icon={AlertOctagon}
            action={
              canManageOps ? (
                <Link
                  to="/alerts"
                  className="inline-flex items-center gap-1 text-xs font-medium text-teal-300 hover:text-teal-200"
                >
                  <span>View all</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </Link>
              ) : null
            }
          >
            {loading ? (
              <LoadingState message="Loading alerts..." />
            ) : activeAlerts.length === 0 ? (
              <EmptyState
                title="No active alerts"
                description="Threshold breaches and anomaly flags appear here."
              />
            ) : (
              <ul className="space-y-2.5">
                {activeAlerts.slice(0, 3).map((al) => {
                  const parsed = parseAlertDescription(al.description);
                  return (
                    <li key={al.id}>
                      <button
                        type="button"
                        onClick={() => navigate(canManageOps ? "/alerts" : `/assets/${al.asset_id}`)}
                        className="w-full text-left p-2.5 rounded-xl bg-navy-950/75 border border-navy-800 hover:border-navy-600 transition-colors"
                      >
                        <div className="flex items-center justify-between gap-2">
                          <div className="flex items-center gap-1.5 min-w-0">
                            <StatusBadge value={al.severity} />
                            <span className="text-xs font-semibold text-slate-100 truncate">
                              {al.alert_type}
                            </span>
                          </div>
                          <span className="text-[10px] text-slate-500 shrink-0 tabular-nums">
                            {formatRelativeTime(al.created_at)}
                          </span>
                        </div>
                        <p className="text-[11px] text-slate-400 mt-1.5 line-clamp-1">
                          {assetMap[al.asset_id]?.asset_code || `Asset #${al.asset_id}`} ·{" "}
                          {parsed.headline}
                        </p>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </SectionCard>
        </div>

        {/* Card D: AI Insights */}
        <div className="xl:col-span-3 flex flex-col">
          <SectionCard
            title="AI Insights"
            subtitle="ML predictions & anomalies"
            icon={BrainCircuit}
            action={
              canManageOps ? (
                <Link
                  to="/ai-insights"
                  className="inline-flex items-center gap-1 text-xs font-medium text-teal-300 hover:text-teal-200"
                >
                  <span>View all</span>
                  <ArrowRight className="w-3.5 h-3.5" />
                </Link>
              ) : null
            }
          >
            {loading ? (
              <LoadingState message="Loading AI insights..." />
            ) : scoredItems.length === 0 ? (
              <EmptyState
                title="No AI predictions yet"
                description="Run diagnostic inference on any asset to view SHAP insights."
              />
            ) : (
              <div className="space-y-2.5">
                {scoredItems.slice(0, 3).map((item) => {
                  const pred = item.latest_prediction;
                  const isAnom = Boolean(pred.anomaly_status?.is_anomaly);
                  const anomScore = pred.anomaly_status?.anomaly_score;
                  const insightTarget = canManageOps
                    ? `/ai-insights?assetId=${item.asset.id}`
                    : `/assets/${item.asset.id}`;
                  return (
                    <div
                      key={item.asset.id}
                      className="p-2.5 rounded-xl bg-navy-950/75 border border-navy-800 space-y-1.5"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-1.5">
                        <span className="text-xs font-semibold text-teal-300 whitespace-nowrap">
                          {item.asset.asset_code}
                        </span>
                        <StatusBadge value={pred.predicted_condition} />
                      </div>
                      <p className="text-[11px] text-slate-400 line-clamp-2">
                        {isAnom
                          ? `Isolation Forest anomaly (score ${Number(anomScore || 0).toFixed(
                              2
                            )}) · Health ${Number(pred.derived_health_score).toFixed(1)}/100.`
                          : `Normal baseline signature · Health ${Number(
                              pred.derived_health_score
                            ).toFixed(1)}/100 (${pred.model_version}).`}
                      </p>
                      <div className="flex items-center justify-between pt-0.5">
                        <span className="text-[10px] text-slate-500 tabular-nums">
                          {formatRelativeTime(pred.prediction_timestamp)}
                        </span>
                        <button
                          type="button"
                          onClick={() => navigate(insightTarget)}
                          className="px-2 py-1 rounded-md bg-navy-800 hover:bg-navy-700 border border-navy-600 text-[11px] font-medium text-slate-200"
                        >
                          View Insight
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            )}
          </SectionCard>
        </div>
      </div>

      {/* Row 3: 3-Column Bottom Bento Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-4 items-stretch">
        {/* Card E: Live Sensor Telemetry Trend */}
        <div className="lg:col-span-5 flex flex-col">
          <SectionCard
            title="Live Sensor Telemetry"
            subtitle={
              hasSimulatedTrend
                ? "Includes SIMULATED telemetry + threshold bounds"
                : "Recorded sensor history & physical bounds"
            }
            icon={Activity}
            action={
              <div className="flex items-center gap-1.5">
                <select
                  aria-label="Select asset for telemetry chart"
                  value={selectedAssetId}
                  onChange={(e) => setSelectedAssetId(e.target.value)}
                  className="bg-navy-950 border border-navy-700 rounded-lg px-2 py-1 text-[11px] text-slate-200"
                >
                  {prioritized.map((p) => (
                    <option key={p.asset.id} value={String(p.asset.id)}>
                      {p.asset.asset_code}
                    </option>
                  ))}
                </select>
                <select
                  aria-label="Select sensor channel"
                  value={selectedSensor}
                  onChange={(e) => setSelectedSensor(e.target.value)}
                  className="bg-navy-950 border border-navy-700 rounded-lg px-2 py-1 text-[11px] text-teal-300 font-semibold"
                >
                  {CHART_SENSORS.map((s) => (
                    <option key={s} value={s}>
                      {s}
                    </option>
                  ))}
                </select>
              </div>
            }
          >
            {trendLoading ? (
              <LoadingState message="Loading sensor history..." />
            ) : sensorTrend.length === 0 ? (
              <EmptyState
                title={`No ${selectedSensor} readings yet`}
                description="Ingest or simulate telemetry for this pump to plot live channel trends."
              />
            ) : (
              <div className="space-y-3">
                <div className="h-48 w-full">
                  <ResponsiveContainer width="100%" height="100%">
                    <AreaChart data={sensorTrend} margin={{ top: 8, right: 10, left: -12, bottom: 0 }}>
                      <defs>
                        <linearGradient id="aegisTelemetryFill" x1="0" y1="0" x2="0" y2="1">
                          <stop offset="5%" stopColor="#38bdf8" stopOpacity={0.35} />
                          <stop offset="95%" stopColor="#38bdf8" stopOpacity={0.02} />
                        </linearGradient>
                      </defs>
                      <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                      <XAxis dataKey="time" tick={{ fill: "#94a3b8", fontSize: 10 }} />
                      <YAxis
                        tick={{ fill: "#94a3b8", fontSize: 10 }}
                        domain={["auto", "auto"]}
                      />
                      <Tooltip
                        contentStyle={{
                          backgroundColor: "#0b1120",
                          borderColor: "#334155",
                          borderRadius: "0.75rem",
                          fontSize: "12px",
                          color: "#e2e8f0",
                        }}
                        formatter={(val, _name, props) => [
                          `${Number(val).toFixed(2)} ${props?.payload?.unit || ""}`,
                          selectedSensor,
                        ]}
                        labelFormatter={(_lbl, items) => items?.[0]?.payload?.fullTime || ""}
                      />
                      {effectiveThreshold?.warning_threshold != null ? (
                        <ReferenceLine
                          y={effectiveThreshold.warning_threshold}
                          stroke="#f59e0b"
                          strokeDasharray="4 4"
                        />
                      ) : null}
                      {effectiveThreshold?.critical_threshold != null ? (
                        <ReferenceLine
                          y={effectiveThreshold.critical_threshold}
                          stroke="#ef4444"
                          strokeDasharray="4 4"
                        />
                      ) : null}
                      <Area
                        type="monotone"
                        dataKey="value"
                        stroke="#38bdf8"
                        strokeWidth={2}
                        fill="url(#aegisTelemetryFill)"
                      />
                    </AreaChart>
                  </ResponsiveContainer>
                </div>

                {/* Governance-safe bottom strip */}
                <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-xl bg-navy-950/90 border border-navy-800 text-xs">
                  <div className="flex items-center gap-2 min-w-0">
                    {selectedPrioItem?.latest_prediction ? (
                      <>
                        <StatusBadge value={selectedPrioItem.latest_prediction.predicted_condition} />
                        <span className="text-[11px] text-slate-400 truncate">
                          Health {Number(selectedPrioItem.latest_prediction.derived_health_score).toFixed(1)}
                          /100 · Heuristic index (not RUL)
                        </span>
                      </>
                    ) : (
                      <span className="text-[11px] text-slate-400">
                        Asset awaiting initial AI prediction run
                      </span>
                    )}
                  </div>
                  {selectedAssetId ? (
                    <Link
                      to={`/assets/${selectedAssetId}`}
                      className="inline-flex items-center gap-1 text-[11px] font-medium text-teal-300 hover:text-teal-200 shrink-0"
                    >
                      <span>View Analysis</span>
                      <ArrowRight className="w-3 h-3" />
                    </Link>
                  ) : null}
                </div>
              </div>
            )}
          </SectionCard>
        </div>

        {/* Card F: AEGIS Detection-to-Dispatch Pipeline */}
        <div className="lg:col-span-4 flex flex-col">
          <SectionCard
            title="Reliability Pipeline Flow"
            subtitle="End-to-end automated detection to dispatch"
            icon={Workflow}
            action={
              <Link
                to="/work-orders"
                className="inline-flex items-center gap-1 text-xs font-medium text-teal-300 hover:text-teal-200"
              >
                <span>Operations</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </Link>
            }
          >
            <div className="rounded-xl bg-navy-950/90 border border-navy-800/90 p-3.5 space-y-2.5">
              {/* Stage 1 & 2 */}
              <div className="grid grid-cols-2 gap-2.5">
                <button
                  type="button"
                  onClick={() => navigate("/sensors")}
                  className="text-left p-2.5 rounded-xl bg-navy-900 border border-sky-500/35 hover:border-sky-400/60 transition-colors"
                >
                  <div className="flex items-center gap-1.5 text-[11px] font-semibold text-sky-300">
                    <Activity className="w-3.5 h-3.5 shrink-0" />
                    <span>Telemetry</span>
                  </div>
                  <p className="text-xs font-bold text-slate-100 mt-1 tabular-nums">
                    {totalAssets} pumps
                  </p>
                  <p className="text-[10px] text-slate-400">Threshold guard</p>
                </button>

                <button
                  type="button"
                  onClick={() => navigate(canManageOps ? "/ai-insights" : "/assets")}
                  className="text-left p-2.5 rounded-xl bg-navy-900 border border-purple-500/35 hover:border-purple-400/60 transition-colors"
                >
                  <div className="flex items-center gap-1.5 text-[11px] font-semibold text-purple-300">
                    <BrainCircuit className="w-3.5 h-3.5 shrink-0" />
                    <span>ML + SHAP</span>
                  </div>
                  <p className="text-xs font-bold text-slate-100 mt-1 tabular-nums">
                    {scoredItems.length} scored
                  </p>
                  <p className="text-[10px] text-slate-400">Model {activeModelVersion}</p>
                </button>
              </div>

              {/* Stage 3: Branching Alerts & Work Orders */}
              <div className="grid grid-cols-2 gap-2.5">
                <button
                  type="button"
                  onClick={() => navigate(canManageOps ? "/alerts" : "/assets")}
                  className="w-full text-left p-2.5 rounded-xl bg-navy-900 border border-amber-500/35 hover:border-amber-400/60 transition-colors"
                >
                  <div className="flex items-center justify-between gap-1 text-[11px] font-semibold text-amber-300">
                    <span className="flex items-center gap-1">
                      <Bell className="w-3 h-3 shrink-0" />
                      Alerts
                    </span>
                    <span className="tabular-nums text-slate-100">{openAlerts.length}</span>
                  </div>
                  <p className="text-[10px] text-slate-400 mt-0.5">Deduplicated</p>
                </button>

                <button
                  type="button"
                  onClick={() => navigate("/work-orders")}
                  className="w-full text-left p-2.5 rounded-xl bg-navy-900 border border-teal-500/35 hover:border-teal-400/60 transition-colors"
                >
                  <div className="flex items-center justify-between gap-1 text-[11px] font-semibold text-teal-300">
                    <span className="flex items-center gap-1">
                      <ClipboardList className="w-3 h-3 shrink-0" />
                      Work Orders
                    </span>
                    <span className="tabular-nums text-slate-100">{activeWorkOrders.length}</span>
                  </div>
                  <p className="text-[10px] text-slate-400 mt-0.5">
                    {inProgressWoCount} in progress
                  </p>
                </button>
              </div>

              {/* Stage 4: Governance */}
              <button
                type="button"
                onClick={() => navigate(canManageOps ? "/model-ops" : "/work-orders")}
                className="w-full flex items-center justify-between px-3 py-2 rounded-xl bg-navy-900 border border-navy-700 hover:border-teal-500/40 text-xs transition-colors"
              >
                <span className="flex items-center gap-2 text-slate-200 font-medium">
                  <Radar className="w-3.5 h-3.5 text-teal-300 shrink-0" />
                  <span>Verified Outcome & Retraining</span>
                </span>
                <span className="text-[11px] text-teal-300 font-semibold shrink-0">
                  {canManageOps ? "Governed" : "Logged"}
                </span>
              </button>
            </div>
          </SectionCard>
        </div>

        {/* Card G: System & Maintenance Activity */}
        <div className="lg:col-span-3 flex flex-col">
          <SectionCard
            title="System Activity"
            subtitle="Live platform & dispatch events"
            icon={History}
            action={
              <Link to="/work-orders" className="text-xs text-teal-300 hover:text-teal-200">
                View all
              </Link>
            }
          >
            {loading ? (
              <LoadingState message="Loading activity..." />
            ) : activityFeed.length === 0 ? (
              <EmptyState
                title="No activity yet"
                description="Predictions, alerts, and work orders appear here."
              />
            ) : (
              <ul className="space-y-2">
                {activityFeed.map((ev) => {
                  const Icon =
                    ev.kind === "WORK_ORDER"
                      ? ClipboardList
                      : ev.kind === "PREDICTION"
                      ? BrainCircuit
                      : Bell;
                  const iconCls =
                    ev.tone === "critical"
                      ? "bg-red-500/15 text-red-300 border-red-500/30"
                      : ev.tone === "warning"
                      ? "bg-amber-500/15 text-amber-300 border-amber-500/30"
                      : ev.tone === "healthy"
                      ? "bg-emerald-500/15 text-emerald-300 border-emerald-500/30"
                      : "bg-sky-500/15 text-sky-300 border-sky-500/30";
                  return (
                    <li key={ev.id}>
                      <button
                        type="button"
                        onClick={() => navigate(ev.to)}
                        className="w-full text-left flex items-start gap-2.5 p-2 rounded-xl hover:bg-navy-800/60 transition-colors"
                      >
                        <div className={`p-1.5 rounded-lg border shrink-0 mt-0.5 ${iconCls}`}>
                          <Icon className="w-3.5 h-3.5" />
                        </div>
                        <div className="min-w-0 flex-1">
                          <div className="flex items-center justify-between gap-2">
                            <p className="text-xs font-medium text-slate-100 truncate">
                              {ev.title}
                            </p>
                            <span className="text-[10px] text-slate-500 shrink-0 tabular-nums">
                              {formatRelativeTime(ev.ts)}
                            </span>
                          </div>
                          <p className="text-[11px] text-slate-400 truncate mt-0.5">{ev.detail}</p>
                        </div>
                      </button>
                    </li>
                  );
                })}
              </ul>
            )}
          </SectionCard>
        </div>
      </div>
    </div>
  );
}
