import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Activity, AlertTriangle, CheckCircle2, Cpu, RefreshCw } from "lucide-react";
import { assetsApi, sensorsApi } from "../api/services";
import DataTable from "../components/ui/DataTable";
import StatCard from "../components/ui/StatCard";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/States";
import StatusBadge from "../components/ui/StatusBadge";

export default function DashboardPage() {
  const navigate = useNavigate();
  const [assets, setAssets] = useState([]);
  const [latestReadings, setLatestReadings] = useState([]);
  const [featuredAsset, setFeaturedAsset] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const loadDashboard = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const assetList = await assetsApi.list();
      setAssets(assetList);
      if (assetList.length > 0) {
        const primary = assetList[0];
        setFeaturedAsset(primary);
        const latest = await sensorsApi.getLatest(primary.id);
        setLatestReadings(latest);
      } else {
        setFeaturedAsset(null);
        setLatestReadings([]);
      }
    } catch (err) {
      setError(err.message || "Failed to load dashboard telemetry.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    loadDashboard();
  }, [loadDashboard]);

  const operationalCount = assets.filter((a) => a.status === "OPERATIONAL").length;
  const warningCount = assets.filter(
    (a) => a.status === "WARNING" || a.status === "UNDER_MAINTENANCE"
  ).length;
  const criticalCount = assets.filter((a) => a.status === "CRITICAL").length;

  const assetColumns = [
    { key: "asset_code", label: "Code" },
    { key: "name", label: "Asset Name" },
    { key: "location", label: "Location" },
    {
      key: "criticality",
      label: "Criticality",
      render: (row) => <StatusBadge value={row.criticality} />,
    },
    {
      key: "status",
      label: "Status",
      render: (row) => <StatusBadge value={row.status} />,
    },
  ];

  return (
    <div className="space-y-6">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-100">Fleet Reliability Overview</h2>
          <p className="text-xs text-slate-400">
            Live asset inventory and latest sensor readings from the AEGIS backend API.
          </p>
        </div>
        <button
          type="button"
          onClick={loadDashboard}
          className="inline-flex items-center gap-2 px-3 py-2 rounded-lg bg-navy-900 border border-navy-700 hover:bg-navy-800 text-xs font-medium text-slate-200 self-start sm:self-auto"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          <span>Refresh</span>
        </button>
      </div>

      {error ? <ErrorState message={error} onRetry={loadDashboard} /> : null}

      <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
        <StatCard
          label="Registered Assets"
          value={loading ? "—" : assets.length}
          helper="Total monitored pumps & units"
          icon={Cpu}
        />
        <StatCard
          label="Operational"
          value={loading ? "—" : operationalCount}
          helper="Within nominal baseline"
          icon={CheckCircle2}
          tone="healthy"
        />
        <StatCard
          label="Warning / Maintenance"
          value={loading ? "—" : warningCount}
          helper="Elevated attention required"
          icon={AlertTriangle}
          tone="warning"
        />
        <StatCard
          label="Critical Status"
          value={loading ? "—" : criticalCount}
          helper="Immediate intervention needed"
          icon={Activity}
          tone="critical"
        />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="lg:col-span-2 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-200">Registered Asset Fleet</h3>
            <button
              type="button"
              onClick={() => navigate("/assets")}
              className="text-xs text-teal-300 hover:text-teal-200"
            >
              Manage assets
            </button>
          </div>
          <DataTable
            columns={assetColumns}
            rows={assets}
            loading={loading}
            error={null}
            emptyTitle="No registered assets"
            emptyDescription="An administrator can register industrial pumps on the Assets page."
            onRowClick={(row) => navigate(`/assets/${row.id}`)}
          />
        </div>

        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-sm font-semibold text-slate-200">
              Latest Snapshot {featuredAsset ? `(${featuredAsset.asset_code})` : ""}
            </h3>
            {featuredAsset ? (
              <button
                type="button"
                onClick={() => navigate(`/assets/${featuredAsset.id}`)}
                className="text-xs text-teal-300 hover:text-teal-200"
              >
                View detail
              </button>
            ) : null}
          </div>

          <div className="bg-navy-900 border border-navy-700 rounded-xl p-4">
            {loading ? (
              <LoadingState message="Loading latest readings..." />
            ) : latestReadings.length === 0 ? (
              <EmptyState
                title="No sensor readings yet"
                description="Run the sensor simulator or ingest readings to view live pump telemetry."
              />
            ) : (
              <div className="divide-y divide-navy-800">
                {latestReadings.slice(0, 7).map((r) => (
                  <div key={r.id} className="py-2.5 flex items-center justify-between gap-2 text-sm">
                    <div>
                      <p className="font-medium text-slate-200">{r.sensor_type}</p>
                      <p className="text-[11px] text-slate-500">
                        {new Date(r.timestamp).toLocaleString()}
                      </p>
                    </div>
                    <p className="font-semibold text-teal-300 tabular-nums">
                      {Number(r.value).toFixed(2)}{" "}
                      <span className="text-xs font-normal text-slate-400">{r.unit}</span>
                    </p>
                  </div>
                ))}
              </div>
            )}
          </div>

          <div className="bg-navy-900/70 border border-navy-700 rounded-xl p-4">
            <p className="text-xs font-semibold text-slate-300">ML Health & SHAP (Day 2)</p>
            <p className="text-xs text-slate-400 mt-1">
              Pump leakage classification scores and SHAP feature attributions will appear here once
              the Day 2 ML inference pipeline is integrated.
            </p>
          </div>
        </div>
      </div>
    </div>
  );
}
