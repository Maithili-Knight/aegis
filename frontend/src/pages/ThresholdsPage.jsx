import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import {
  AlertTriangle,
  CheckCircle2,
  Database,
  FilterX,
  History,
  Pencil,
  Plus,
  Power,
  PowerOff,
  RefreshCw,
  ShieldAlert,
  SlidersHorizontal,
} from "lucide-react";
import { assetsApi, thresholdsApi } from "../api/services";
import DataTable from "../components/ui/DataTable";
import Modal from "../components/ui/Modal";
import { EmptyState, ErrorState, LoadingState } from "../components/ui/States";
import StatusBadge from "../components/ui/StatusBadge";
import { useAuth } from "../context/AuthContext";

// Canonical sensor unit & direction metadata (no invented limits; values are entered by Admin or seeded via demo API).
const KNOWN_SENSORS = [
  { code: "PS1", unit: "bar", mode: "ABOVE", label: "PS1 — Pressure 1 (bar)" },
  { code: "PS2", unit: "bar", mode: "ABOVE", label: "PS2 — Pressure 2 (bar)" },
  { code: "PS3", unit: "bar", mode: "ABOVE", label: "PS3 — Pressure 3 (bar)" },
  { code: "PS4", unit: "bar", mode: "ABOVE", label: "PS4 — Pressure 4 (bar)" },
  { code: "PS5", unit: "bar", mode: "ABOVE", label: "PS5 — Pressure 5 (bar)" },
  { code: "PS6", unit: "bar", mode: "ABOVE", label: "PS6 — Pressure 6 (bar)" },
  { code: "EPS1", unit: "W", mode: "ABOVE", label: "EPS1 — Motor Power (W)" },
  { code: "FS1", unit: "l/min", mode: "BELOW", label: "FS1 — Volume Flow 1 (l/min)" },
  { code: "FS2", unit: "l/min", mode: "BELOW", label: "FS2 — Volume Flow 2 (l/min)" },
  { code: "TS1", unit: "C", mode: "ABOVE", label: "TS1 — Temperature 1 (C)" },
  { code: "TS2", unit: "C", mode: "ABOVE", label: "TS2 — Temperature 2 (C)" },
  { code: "TS3", unit: "C", mode: "ABOVE", label: "TS3 — Temperature 3 (C)" },
  { code: "TS4", unit: "C", mode: "ABOVE", label: "TS4 — Temperature 4 (C)" },
  { code: "VS1", unit: "mm/s", mode: "ABOVE", label: "VS1 — Vibration (mm/s)" },
  { code: "CE", unit: "%", mode: "BELOW", label: "CE — Cooling Efficiency (%)" },
  { code: "CP", unit: "kW", mode: "ABOVE", label: "CP — Cooling Power (kW)" },
  { code: "SE", unit: "%", mode: "BELOW", label: "SE — Efficiency Factor (%)" },
];

const SENSOR_META_MAP = Object.fromEntries(KNOWN_SENSORS.map((s) => [s.code, s]));

const EMPTY_FORM = {
  scope_type: "ASSET",
  asset_id: "",
  asset_type: "HYDRAULIC_PUMP",
  sensor_type: "PS1",
  custom_sensor_type: "",
  unit: "bar",
  comparison_mode: "ABOVE",
  min_value: "",
  max_value: "",
  warning_threshold: "",
  critical_threshold: "",
  enabled: true,
  notes: "",
  reason: "",
};

function formatDateTime(value) {
  if (!value) return "—";
  const d = new Date(value);
  return Number.isNaN(d.getTime()) ? "—" : d.toLocaleString();
}

function summarizeAuditDiff(entry) {
  const prev = entry.previous_values;
  const next = entry.new_values;
  if (!next) return "—";
  if (!prev) {
    return `Range [${next.min_value}, ${next.max_value}] ${next.unit} | Warn ${next.warning_threshold}, Crit ${next.critical_threshold} (${next.comparison_mode})`;
  }
  const changes = [];
  const fields = [
    ["min_value", "Min"],
    ["max_value", "Max"],
    ["warning_threshold", "Warn"],
    ["critical_threshold", "Crit"],
    ["comparison_mode", "Mode"],
    ["unit", "Unit"],
    ["enabled", "Enabled"],
  ];
  for (const [key, label] of fields) {
    if (prev[key] !== next[key]) {
      changes.push(`${label}: ${String(prev[key])} → ${String(next[key])}`);
    }
  }
  return changes.length > 0 ? changes.join(" · ") : "Metadata/notes updated";
}

function validateThresholdForm(form, isEditing) {
  const sensorCode = isEditing
    ? form.sensor_type
    : form.sensor_type === "__CUSTOM__"
    ? form.custom_sensor_type.trim().toUpperCase()
    : form.sensor_type;

  if (!sensorCode) return "Sensor type is required.";
  if (!form.unit.trim()) return "Measurement unit is required.";

  if (!isEditing) {
    if (form.scope_type === "ASSET" && !form.asset_id) {
      return "Please select a target asset for per-asset threshold override.";
    }
    if (form.scope_type === "ASSET_TYPE" && !form.asset_type.trim()) {
      return "Please specify an asset type for default threshold configuration.";
    }
  }

  const minVal = Number(form.min_value);
  const maxVal = Number(form.max_value);
  const warnVal = Number(form.warning_threshold);
  const critVal = Number(form.critical_threshold);

  if (
    form.min_value === "" ||
    form.max_value === "" ||
    form.warning_threshold === "" ||
    form.critical_threshold === "" ||
    !Number.isFinite(minVal) ||
    !Number.isFinite(maxVal) ||
    !Number.isFinite(warnVal) ||
    !Number.isFinite(critVal)
  ) {
    return "Minimum, maximum, warning, and critical values must all be finite numbers.";
  }

  if (minVal >= maxVal) {
    return `Minimum value (${minVal}) must be strictly less than maximum value (${maxVal}).`;
  }

  if (warnVal < minVal || warnVal > maxVal) {
    return `Warning threshold (${warnVal}) must lie within [${minVal}, ${maxVal}].`;
  }
  if (critVal < minVal || critVal > maxVal) {
    return `Critical threshold (${critVal}) must lie within [${minVal}, ${maxVal}].`;
  }

  if (form.comparison_mode === "ABOVE" && warnVal >= critVal) {
    return `In ABOVE mode, warning threshold (${warnVal}) must be strictly less than critical threshold (${critVal}).`;
  }
  if (form.comparison_mode === "BELOW" && critVal >= warnVal) {
    return `In BELOW mode, critical threshold (${critVal}) must be strictly less than warning threshold (${warnVal}).`;
  }

  return "";
}

export default function ThresholdsPage() {
  const { hasRole } = useAuth();
  const isAdmin = hasRole("ADMIN");
  const [searchParams] = useSearchParams();

  const initialTab = searchParams.get("tab");
  const [activeTab, setActiveTab] = useState(
    initialTab === "coverage" || initialTab === "audits" ? initialTab : "rules"
  );

  useEffect(() => {
    const tabParam = searchParams.get("tab");
    if (tabParam === "coverage" || tabParam === "audits" || tabParam === "rules") {
      setActiveTab(tabParam);
    }
  }, [searchParams]);
  const [assets, setAssets] = useState([]);
  const [thresholds, setThresholds] = useState([]);
  const [audits, setAudits] = useState([]);
  const [effectiveData, setEffectiveData] = useState(null);

  // Filters for Rules tab
  const [scopeFilter, setScopeFilter] = useState("");
  const [assetFilter, setAssetFilter] = useState("");
  const [assetTypeFilter, setAssetTypeFilter] = useState("");
  const [sensorFilter, setSensorFilter] = useState("");
  const [enabledFilter, setEnabledFilter] = useState("");
  const [sourceFilter, setSourceFilter] = useState("");

  // Selected Asset for Coverage tab
  const [coverageAssetId, setCoverageAssetId] = useState(
    searchParams.get("asset_id") || ""
  );

  // Filters for Audits tab
  const [auditSensorFilter, setAuditSensorFilter] = useState("");

  const [loading, setLoading] = useState(true);
  const [coverageLoading, setCoverageLoading] = useState(false);
  const [auditsLoading, setAuditsLoading] = useState(false);
  const [error, setError] = useState(null);
  const [permissionDenied, setPermissionDenied] = useState(false);
  const [notice, setNotice] = useState(null);

  // Create / Edit Modal
  const [modalOpen, setModalOpen] = useState(false);
  const [editingRule, setEditingRule] = useState(null);
  const [form, setForm] = useState(EMPTY_FORM);
  const [formError, setFormError] = useState("");
  const [saving, setSaving] = useState(false);

  // Toggle status / Deactivate confirmation modal
  const [toggleModal, setToggleModal] = useState({
    open: false,
    rule: null,
    targetEnabled: false,
    reason: "",
  });
  const [toggling, setToggling] = useState(false);

  // Per-rule audit modal
  const [ruleAuditModal, setRuleAuditModal] = useState({
    open: false,
    rule: null,
    audits: [],
    loading: false,
  });

  // Demo seed modal
  const [seedModalOpen, setSeedModalOpen] = useState(false);
  const [seedAssetType, setSeedAssetType] = useState("HYDRAULIC_PUMP");
  const [seeding, setSeeding] = useState(false);

  const lockRef = useRef(false);
  const coverageSeqRef = useRef(0);

  const assetTypes = useMemo(() => {
    const set = new Set(["HYDRAULIC_PUMP"]);
    assets.forEach((a) => {
      if (a.asset_type) set.add(a.asset_type.toUpperCase());
    });
    thresholds.forEach((t) => {
      if (t.asset_type) set.add(t.asset_type.toUpperCase());
    });
    return Array.from(set).sort();
  }, [assets, thresholds]);

  const loadAssets = useCallback(async () => {
    try {
      const list = await assetsApi.list();
      setAssets(list);
      setCoverageAssetId((prev) => prev || (list[0] ? String(list[0].id) : ""));
    } catch {
      // Non-fatal fallback
    }
  }, []);

  const loadRules = useCallback(async () => {
    setLoading(true);
    setError(null);
    setPermissionDenied(false);
    try {
      const params = {};
      if (scopeFilter) params.scope = scopeFilter;
      if (assetFilter) params.asset_id = assetFilter;
      if (assetTypeFilter) params.asset_type = assetTypeFilter;
      if (sensorFilter) params.sensor_type = sensorFilter;
      if (enabledFilter) params.enabled = enabledFilter;
      if (sourceFilter === "DEMO") params.is_demo_default = "true";
      if (sourceFilter === "ADMIN") params.is_demo_default = "false";

      const rows = await thresholdsApi.list(params);
      setThresholds(rows);
    } catch (err) {
      if (err.status === 403) {
        setPermissionDenied(true);
      } else {
        setError(err.message || "Failed to load sensor thresholds.");
      }
    } finally {
      setLoading(false);
    }
  }, [scopeFilter, assetFilter, assetTypeFilter, sensorFilter, enabledFilter, sourceFilter]);

  const loadCoverage = useCallback(async () => {
    if (!coverageAssetId) {
      setEffectiveData(null);
      return;
    }
    const seq = ++coverageSeqRef.current;
    setCoverageLoading(true);
    setError(null);
    try {
      const data = await thresholdsApi.getEffective(coverageAssetId);
      if (seq === coverageSeqRef.current) {
        setEffectiveData(data);
      }
    } catch (err) {
      if (seq !== coverageSeqRef.current) return;
      if (err.status === 403) {
        setPermissionDenied(true);
      } else {
        setError(err.message || "Failed to resolve asset threshold coverage.");
      }
    } finally {
      if (seq === coverageSeqRef.current) {
        setCoverageLoading(false);
      }
    }
  }, [coverageAssetId]);

  const loadAudits = useCallback(async () => {
    setAuditsLoading(true);
    setError(null);
    try {
      const params = {};
      if (auditSensorFilter) params.sensor_type = auditSensorFilter;
      const rows = await thresholdsApi.listAudits(params);
      setAudits(rows);
    } catch (err) {
      if (err.status === 403) {
        setPermissionDenied(true);
      } else {
        setError(err.message || "Failed to load threshold audit history.");
      }
    } finally {
      setAuditsLoading(false);
    }
  }, [auditSensorFilter]);

  useEffect(() => {
    loadAssets();
  }, [loadAssets]);

  useEffect(() => {
    loadRules();
  }, [loadRules]);

  useEffect(() => {
    if (activeTab === "coverage") {
      loadCoverage();
    } else if (activeTab === "audits") {
      loadAudits();
    }
  }, [activeTab, loadCoverage, loadAudits]);

  const openCreateModal = (prefill = {}) => {
    const sensorCode = prefill.sensor_type || "PS1";
    const meta = SENSOR_META_MAP[sensorCode];
    setEditingRule(null);
    setForm({
      ...EMPTY_FORM,
      scope_type: prefill.asset_id ? "ASSET" : prefill.scope_type || "ASSET",
      asset_id: prefill.asset_id ? String(prefill.asset_id) : assets[0] ? String(assets[0].id) : "",
      asset_type: prefill.asset_type || "HYDRAULIC_PUMP",
      sensor_type: meta ? sensorCode : "__CUSTOM__",
      custom_sensor_type: meta ? "" : sensorCode,
      unit: meta ? meta.unit : "",
      comparison_mode: meta ? meta.mode : "ABOVE",
    });
    setFormError("");
    setModalOpen(true);
  };

  const openEditModal = (rule) => {
    setEditingRule(rule);
    setForm({
      scope_type: rule.scope_type,
      asset_id: rule.asset_id ? String(rule.asset_id) : "",
      asset_type: rule.asset_type || "",
      sensor_type: rule.sensor_type,
      custom_sensor_type: "",
      unit: rule.unit,
      comparison_mode: rule.comparison_mode,
      min_value: String(rule.min_value),
      max_value: String(rule.max_value),
      warning_threshold: String(rule.warning_threshold),
      critical_threshold: String(rule.critical_threshold),
      enabled: Boolean(rule.enabled),
      notes: rule.notes || "",
      reason: "",
    });
    setFormError("");
    setModalOpen(true);
  };

  const handleSensorSelection = (nextCode) => {
    const meta = SENSOR_META_MAP[nextCode];
    setForm((prev) => ({
      ...prev,
      sensor_type: nextCode,
      unit: meta ? meta.unit : prev.unit,
      comparison_mode: meta ? meta.mode : prev.comparison_mode,
    }));
  };

  const handleSaveThreshold = async (e) => {
    e.preventDefault();
    if (lockRef.current || saving) return;

    const validationErr = validateThresholdForm(form, Boolean(editingRule));
    if (validationErr) {
      setFormError(validationErr);
      return;
    }

    setFormError("");
    lockRef.current = true;
    setSaving(true);
    try {
      if (editingRule) {
        const payload = {
          unit: form.unit.trim(),
          min_value: Number(form.min_value),
          max_value: Number(form.max_value),
          warning_threshold: Number(form.warning_threshold),
          critical_threshold: Number(form.critical_threshold),
          comparison_mode: form.comparison_mode,
          enabled: form.enabled,
          notes: form.notes.trim() || null,
        };
        if (form.reason.trim()) payload.reason = form.reason.trim();
        await thresholdsApi.update(editingRule.id, payload);
        setNotice({
          type: "success",
          text: `Updated ${editingRule.sensor_type} threshold configuration and recorded audit history.`,
        });
      } else {
        const sensorCode =
          form.sensor_type === "__CUSTOM__"
            ? form.custom_sensor_type.trim().toUpperCase()
            : form.sensor_type;
        const payload = {
          ...(form.scope_type === "ASSET"
            ? { asset_id: Number(form.asset_id) }
            : { asset_type: form.asset_type.trim().toUpperCase() }),
          sensor_type: sensorCode,
          unit: form.unit.trim(),
          min_value: Number(form.min_value),
          max_value: Number(form.max_value),
          warning_threshold: Number(form.warning_threshold),
          critical_threshold: Number(form.critical_threshold),
          comparison_mode: form.comparison_mode,
          enabled: form.enabled,
        };
        if (form.notes.trim()) payload.notes = form.notes.trim();
        if (form.reason.trim()) payload.reason = form.reason.trim();
        await thresholdsApi.create(payload);
        setNotice({
          type: "success",
          text: `Created ${sensorCode} threshold rule and recorded audit history.`,
        });
      }

      setModalOpen(false);
      await loadRules();
      if (activeTab === "coverage") await loadCoverage();
      if (activeTab === "audits") await loadAudits();
    } catch (err) {
      setFormError(err.message || "Failed to save sensor threshold.");
    } finally {
      setSaving(false);
      lockRef.current = false;
    }
  };

  const handleConfirmToggle = async (e) => {
    e.preventDefault();
    if (!toggleModal.rule || lockRef.current || toggling) return;
    lockRef.current = true;
    setToggling(true);
    try {
      if (toggleModal.targetEnabled) {
        await thresholdsApi.activate(toggleModal.rule.id, toggleModal.reason.trim() || undefined);
      } else {
        await thresholdsApi.deactivate(toggleModal.rule.id, toggleModal.reason.trim() || undefined);
      }
      setNotice({
        type: "success",
        text: `${toggleModal.rule.sensor_type} threshold ${
          toggleModal.targetEnabled ? "activated" : "deactivated (historical alerts preserved)"
        }.`,
      });
      setToggleModal({ open: false, rule: null, targetEnabled: false, reason: "" });
      await loadRules();
      if (activeTab === "coverage") await loadCoverage();
      if (activeTab === "audits") await loadAudits();
    } catch (err) {
      setError(err.message || "Could not update threshold status.");
      setToggleModal({ open: false, rule: null, targetEnabled: false, reason: "" });
    } finally {
      setToggling(false);
      lockRef.current = false;
    }
  };

  const openRuleAuditModal = async (rule) => {
    setRuleAuditModal({ open: true, rule, audits: [], loading: true });
    try {
      const rows = await thresholdsApi.getAuditsForThreshold(rule.id);
      setRuleAuditModal({ open: true, rule, audits: rows, loading: false });
    } catch {
      setRuleAuditModal({ open: true, rule, audits: [], loading: false });
    }
  };

  const handleSeedDemo = async (e) => {
    e.preventDefault();
    if (lockRef.current || seeding) return;
    lockRef.current = true;
    setSeeding(true);
    try {
      const res = await thresholdsApi.seedDemoDefaults(seedAssetType);
      setSeedModalOpen(false);
      setNotice({
        type: "success",
        text: `Added ${res.created_count} UCI Dataset 447 demonstration default rule(s) for ${res.asset_type}. Existing Admin rules were not overwritten.`,
      });
      await loadRules();
      if (activeTab === "coverage") await loadCoverage();
      if (activeTab === "audits") await loadAudits();
    } catch (err) {
      setError(err.message || "Failed to load demo defaults.");
      setSeedModalOpen(false);
    } finally {
      setSeeding(false);
      lockRef.current = false;
    }
  };

  const ruleColumns = [
    {
      key: "scope_type",
      label: "Scope",
      render: (r) => (
        <div className="space-y-1">
          <StatusBadge
            value={r.scope_type === "ASSET" ? "ASSET_OVERRIDE" : "ASSET_TYPE_DEFAULT"}
          />
          <p className="text-xs text-slate-300">
            {r.scope_type === "ASSET"
              ? r.asset_code || `Asset #${r.asset_id}`
              : r.asset_type}
          </p>
        </div>
      ),
    },
    {
      key: "sensor_type",
      label: "Sensor",
      render: (r) => (
        <div>
          <span className="font-semibold text-slate-100">{r.sensor_type}</span>
          <span className="text-xs text-slate-400 ml-1.5">({r.unit})</span>
        </div>
      ),
    },
    {
      key: "bounds",
      label: "Valid Physical Bounds",
      render: (r) => (
        <span className="text-xs text-slate-200 tabular-nums">
          [{r.min_value}, {r.max_value}] {r.unit}
        </span>
      ),
    },
    {
      key: "thresholds",
      label: "Alert Levels",
      render: (r) => (
        <div className="text-xs space-y-0.5 tabular-nums">
          <p className="text-amber-300">
            Warn {r.comparison_mode === "ABOVE" ? ">" : "<"} {r.warning_threshold} {r.unit}
          </p>
          <p className="text-red-300">
            Crit {r.comparison_mode === "ABOVE" ? "≥" : "≤"} {r.critical_threshold} {r.unit}
          </p>
        </div>
      ),
    },
    {
      key: "enabled",
      label: "Status & Source",
      render: (r) => (
        <div className="flex flex-col items-start gap-1">
          <StatusBadge value={r.enabled ? "ENABLED" : "DISABLED"} />
          <span
            className={`text-[11px] ${
              r.is_demo_default ? "text-amber-300" : "text-slate-400"
            }`}
          >
            {r.is_demo_default ? "UCI Demo Default" : "Admin Configured"}
          </span>
        </div>
      ),
    },
    {
      key: "updated_by",
      label: "Last Updated",
      render: (r) => (
        <div className="text-xs text-slate-400">
          <p className="text-slate-200">{r.updated_by_name || "System Demo Seed"}</p>
          <p className="tabular-nums text-[11px]">{formatDateTime(r.updated_at)}</p>
        </div>
      ),
    },
    {
      key: "actions",
      label: "Actions",
      render: (r) => (
        <div className="flex items-center gap-1.5">
          {isAdmin ? (
            <>
              <button
                type="button"
                onClick={() => openEditModal(r)}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-navy-800 hover:bg-navy-700 border border-navy-600 text-xs text-slate-200"
              >
                <Pencil className="w-3 h-3" />
                <span>Edit</span>
              </button>
              <button
                type="button"
                onClick={() =>
                  setToggleModal({
                    open: true,
                    rule: r,
                    targetEnabled: !r.enabled,
                    reason: "",
                  })
                }
                className={`inline-flex items-center gap-1 px-2.5 py-1 rounded border text-xs ${
                  r.enabled
                    ? "bg-red-500/15 hover:bg-red-500/25 border-red-500/30 text-red-200"
                    : "bg-emerald-500/15 hover:bg-emerald-500/25 border-emerald-500/30 text-emerald-200"
                }`}
              >
                {r.enabled ? (
                  <>
                    <PowerOff className="w-3 h-3" />
                    <span>Deactivate</span>
                  </>
                ) : (
                  <>
                    <Power className="w-3 h-3" />
                    <span>Activate</span>
                  </>
                )}
              </button>
            </>
          ) : null}
          <button
            type="button"
            onClick={() => openRuleAuditModal(r)}
            className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-navy-800 hover:bg-navy-700 border border-navy-600 text-xs text-teal-300"
          >
            <History className="w-3 h-3" />
            <span>History</span>
          </button>
        </div>
      ),
    },
  ];

  const auditColumns = [
    {
      key: "created_at",
      label: "Timestamp",
      render: (a) => (
        <span className="text-xs text-slate-300 tabular-nums">
          {formatDateTime(a.created_at)}
        </span>
      ),
    },
    {
      key: "action",
      label: "Action",
      render: (a) => <StatusBadge value={a.action} />,
    },
    {
      key: "scope",
      label: "Scope & Sensor",
      render: (a) => (
        <div className="text-xs">
          <span className="font-semibold text-slate-100">{a.sensor_type}</span>
          <span className="text-slate-400 ml-1.5">
            ({a.scope_type === "ASSET" ? `Asset #${a.asset_id}` : a.asset_type})
          </span>
        </div>
      ),
    },
    {
      key: "diff",
      label: "Changes",
      render: (a) => (
        <span className="text-xs text-slate-200 whitespace-normal max-w-md block">
          {summarizeAuditDiff(a)}
        </span>
      ),
    },
    {
      key: "changed_by_name",
      label: "Changed By",
      render: (a) => (
        <span className="text-xs text-slate-300">
          {a.changed_by_name || "System Seed"}
        </span>
      ),
    },
    {
      key: "reason",
      label: "Reason",
      render: (a) => (
        <span className="text-xs text-slate-400 whitespace-normal max-w-xs block">
          {a.reason || "—"}
        </span>
      ),
    },
  ];

  if (permissionDenied) {
    return (
      <div className="p-6 rounded-xl bg-amber-500/10 border border-amber-500/30 flex items-start gap-3">
        <ShieldAlert className="w-6 h-6 text-amber-300 shrink-0 mt-0.5" />
        <div className="space-y-1">
          <h2 className="text-sm font-semibold text-amber-200">Admin Authorization Required</h2>
          <p className="text-xs text-amber-100/90">
            Sensor threshold configuration and audit endpoints are restricted to ADMIN users.
          </p>
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-100">
            Sensor Threshold Configuration
          </h2>
          <p className="text-xs text-slate-400">
            Manage per-asset overrides and asset-type defaults. Readings without active rules are
            explicitly flagged as UNCONFIGURED.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            onClick={() => {
              loadRules();
              if (activeTab === "coverage") loadCoverage();
              if (activeTab === "audits") loadAudits();
            }}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-navy-800 hover:bg-navy-700 border border-navy-600 text-xs text-slate-200"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>Refresh</span>
          </button>

          {isAdmin ? (
            <>
              <button
                type="button"
                onClick={() => setSeedModalOpen(true)}
                className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-navy-800 hover:bg-navy-700 border border-amber-500/35 text-xs text-amber-200"
              >
                <Database className="w-3.5 h-3.5" />
                <span>Load UCI Demo Defaults</span>
              </button>
              <button
                type="button"
                onClick={() => openCreateModal()}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-lg bg-teal-500 hover:bg-teal-400 text-navy-950 font-semibold text-xs"
              >
                <Plus className="w-4 h-4" />
                <span>New Threshold</span>
              </button>
            </>
          ) : null}
        </div>
      </div>

      {notice ? (
        <div className="p-3.5 rounded-xl bg-emerald-500/10 border border-emerald-500/30 flex items-center justify-between gap-3 text-xs text-emerald-200">
          <div className="flex items-center gap-2">
            <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
            <span>{notice.text}</span>
          </div>
          <button
            type="button"
            onClick={() => setNotice(null)}
            className="text-emerald-300 hover:text-emerald-100"
          >
            Dismiss
          </button>
        </div>
      ) : null}

      {/* Tabs */}
      <div className="flex flex-wrap gap-2 border-b border-navy-700 pb-2">
        {[
          { id: "rules", label: "Threshold Rules", icon: SlidersHorizontal },
          { id: "coverage", label: "Asset Coverage & Missing Rules", icon: AlertTriangle },
          { id: "audits", label: "Change Audit History", icon: History },
        ].map((tab) => {
          const Icon = tab.icon;
          const active = activeTab === tab.id;
          return (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              className={`inline-flex items-center gap-2 px-3.5 py-2 rounded-lg text-xs font-medium border transition-colors ${
                active
                  ? "bg-teal-500/15 text-teal-300 border-teal-500/35"
                  : "bg-navy-900 text-slate-300 border-navy-700 hover:bg-navy-800"
              }`}
            >
              <Icon className="w-3.5 h-3.5" />
              <span>{tab.label}</span>
            </button>
          );
        })}
      </div>

      {/* TAB 1: Configured Rules */}
      {activeTab === "rules" ? (
        <div className="space-y-4">
          <div className="bg-navy-900 border border-navy-700 rounded-xl p-4 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3 items-end">
            <div>
              <label className="block text-xs text-slate-400 mb-1">Scope</label>
              <select
                value={scopeFilter}
                onChange={(e) => setScopeFilter(e.target.value)}
                className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
              >
                <option value="">All Scopes</option>
                <option value="ASSET">Per-Asset Overrides</option>
                <option value="ASSET_TYPE">Asset-Type Defaults</option>
              </select>
            </div>

            <div>
              <label className="block text-xs text-slate-400 mb-1">Asset</label>
              <select
                value={assetFilter}
                onChange={(e) => setAssetFilter(e.target.value)}
                className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
              >
                <option value="">All Assets</option>
                {assets.map((a) => (
                  <option key={a.id} value={a.id}>
                    {a.asset_code}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-xs text-slate-400 mb-1">Asset Type</label>
              <select
                value={assetTypeFilter}
                onChange={(e) => setAssetTypeFilter(e.target.value)}
                className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
              >
                <option value="">All Types</option>
                {assetTypes.map((t) => (
                  <option key={t} value={t}>
                    {t}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-xs text-slate-400 mb-1">Sensor</label>
              <select
                value={sensorFilter}
                onChange={(e) => setSensorFilter(e.target.value)}
                className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
              >
                <option value="">All Sensors</option>
                {KNOWN_SENSORS.map((s) => (
                  <option key={s.code} value={s.code}>
                    {s.code} ({s.unit})
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-xs text-slate-400 mb-1">Status / Source</label>
              <div className="flex gap-2">
                <select
                  value={enabledFilter}
                  onChange={(e) => setEnabledFilter(e.target.value)}
                  className="w-1/2 px-2 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
                >
                  <option value="">All</option>
                  <option value="true">Enabled</option>
                  <option value="false">Disabled</option>
                </select>
                <select
                  value={sourceFilter}
                  onChange={(e) => setSourceFilter(e.target.value)}
                  className="w-1/2 px-2 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
                >
                  <option value="">Any Src</option>
                  <option value="ADMIN">Admin</option>
                  <option value="DEMO">Demo</option>
                </select>
              </div>
            </div>

            <div className="flex justify-end">
              {scopeFilter ||
              assetFilter ||
              assetTypeFilter ||
              sensorFilter ||
              enabledFilter ||
              sourceFilter ? (
                <button
                  type="button"
                  onClick={() => {
                    setScopeFilter("");
                    setAssetFilter("");
                    setAssetTypeFilter("");
                    setSensorFilter("");
                    setEnabledFilter("");
                    setSourceFilter("");
                  }}
                  className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-navy-800 hover:bg-navy-700 border border-navy-600 text-xs text-slate-300"
                >
                  <FilterX className="w-3.5 h-3.5" />
                  <span>Reset</span>
                </button>
              ) : (
                <span className="text-xs text-slate-500 py-2">
                  {thresholds.length} rule(s)
                </span>
              )}
            </div>
          </div>

          <DataTable
            columns={ruleColumns}
            rows={thresholds}
            loading={loading}
            error={error}
            onRetry={loadRules}
            emptyTitle="No threshold rules configured"
            emptyDescription="Create a per-asset or asset-type rule, or load the UCI Dataset 447 demonstration defaults to start enforcing limits."
          />
        </div>
      ) : null}

      {/* TAB 2: Effective Asset Coverage & Unconfigured Sensor Alerts */}
      {activeTab === "coverage" ? (
        <div className="space-y-4">
          <div className="bg-navy-900 border border-navy-700 rounded-xl p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="w-full sm:max-w-md">
              <label className="block text-xs text-slate-400 mb-1">
                Inspect Asset Threshold Resolution
              </label>
              <select
                value={coverageAssetId}
                onChange={(e) => setCoverageAssetId(e.target.value)}
                className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
              >
                {assets.length === 0 ? (
                  <option value="">No registered assets</option>
                ) : (
                  assets.map((a) => (
                    <option key={a.id} value={a.id}>
                      {a.asset_code} — {a.name} ({a.asset_type})
                    </option>
                  ))
                )}
              </select>
            </div>

            {effectiveData ? (
              <div className="flex flex-wrap items-center gap-3 text-xs">
                <span className="px-3 py-1.5 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-emerald-300 font-medium">
                  Configured: {effectiveData.configured_count}
                </span>
                <span
                  className={`px-3 py-1.5 rounded-lg border font-medium ${
                    effectiveData.unconfigured_count > 0
                      ? "bg-red-500/15 border-red-500/35 text-red-200"
                      : "bg-navy-800 border-navy-600 text-slate-400"
                  }`}
                >
                  Unconfigured: {effectiveData.unconfigured_count}
                </span>
              </div>
            ) : null}
          </div>

          {coverageLoading ? (
            <LoadingState message="Resolving asset threshold coverage..." />
          ) : error ? (
            <ErrorState message={error} onRetry={loadCoverage} />
          ) : !effectiveData ? (
            <EmptyState
              title="No asset selected"
              description="Register an asset to inspect sensor threshold coverage."
            />
          ) : (
            <div className="space-y-4">
              {effectiveData.unconfigured_count > 0 ? (
                <div className="p-4 rounded-xl bg-red-500/10 border border-red-500/35 flex items-start gap-3">
                  <AlertTriangle className="w-5 h-5 text-red-400 shrink-0 mt-0.5" />
                  <div className="text-xs text-red-100 space-y-1">
                    <p className="font-semibold">
                      {effectiveData.unconfigured_count} Sensor Channel(s) Have No Active Threshold
                    </p>
                    <p className="text-red-100/80">
                      Readings arriving on unconfigured or deactivated channels are never treated
                      as NORMAL; ingestion flags them as <code>UNCONFIGURED</code> and triggers
                      deduplicated <code>THRESHOLD_CONFIG_MISSING_*</code> alerts.
                    </p>
                  </div>
                </div>
              ) : null}

              <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-3">
                {effectiveData.effective_thresholds.map((item) => {
                  const t = item.threshold;
                  const meta = SENSOR_META_MAP[item.sensor_type];
                  return (
                    <div
                      key={item.sensor_type}
                      className={`p-4 rounded-xl border space-y-2.5 ${
                        item.configured
                          ? "bg-navy-900 border-navy-700"
                          : "bg-red-950/20 border-red-500/35"
                      }`}
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div>
                          <span className="text-sm font-semibold text-slate-100">
                            {item.sensor_type}
                          </span>
                          <span className="text-xs text-slate-400 ml-1.5">
                            ({t?.unit || meta?.unit || "custom unit"})
                          </span>
                        </div>
                        <StatusBadge
                          value={item.configured ? item.source : "MISSING_CONFIGURATION"}
                        />
                      </div>

                      {item.configured && t ? (
                        <div className="text-xs space-y-1 text-slate-300 tabular-nums">
                          <p>
                            Range:{" "}
                            <span className="text-slate-100 font-medium">
                              [{t.min_value}, {t.max_value}] {t.unit}
                            </span>
                          </p>
                          <p>
                            Warn {t.comparison_mode === "ABOVE" ? ">" : "<"}{" "}
                            <span className="text-amber-300 font-medium">
                              {t.warning_threshold} {t.unit}
                            </span>{" "}
                            · Crit {t.comparison_mode === "ABOVE" ? "≥" : "≤"}{" "}
                            <span className="text-red-300 font-medium">
                              {t.critical_threshold} {t.unit}
                            </span>
                          </p>
                          {t.is_demo_default ? (
                            <p className="text-[11px] text-amber-300/90">
                              Source: UCI Demo Default
                            </p>
                          ) : null}
                        </div>
                      ) : (
                        <div className="text-xs text-red-200/90 space-y-1">
                          <p className="font-medium">No Active Threshold</p>
                          <p className="text-[11px] text-red-200/75">{item.reason}</p>
                        </div>
                      )}

                      {isAdmin ? (
                        <div className="pt-1">
                          {item.configured && t ? (
                            <button
                              type="button"
                              onClick={() =>
                                item.source === "ASSET_OVERRIDE"
                                  ? openEditModal(t)
                                  : openCreateModal({
                                      scope_type: "ASSET",
                                      asset_id: effectiveData.asset_id,
                                      sensor_type: item.sensor_type,
                                    })
                              }
                              className="text-xs text-teal-300 hover:text-teal-200 font-medium"
                            >
                              {item.source === "ASSET_OVERRIDE"
                                ? "Edit Asset Override →"
                                : "Create Asset Override →"}
                            </button>
                          ) : (
                            <button
                              type="button"
                              onClick={() =>
                                openCreateModal({
                                  scope_type: "ASSET",
                                  asset_id: effectiveData.asset_id,
                                  sensor_type: item.sensor_type,
                                })
                              }
                              className="inline-flex items-center gap-1 px-2.5 py-1 rounded bg-red-500/20 hover:bg-red-500/30 border border-red-400/30 text-xs text-red-100 font-medium"
                            >
                              <Plus className="w-3 h-3" />
                              <span>Configure Threshold</span>
                            </button>
                          )}
                        </div>
                      ) : null}
                    </div>
                  );
                })}
              </div>
            </div>
          )}
        </div>
      ) : null}

      {/* TAB 3: Change Audit History */}
      {activeTab === "audits" ? (
        <div className="space-y-4">
          <div className="bg-navy-900 border border-navy-700 rounded-xl p-4 flex flex-col sm:flex-row sm:items-center justify-between gap-3">
            <div className="w-full sm:max-w-xs">
              <label className="block text-xs text-slate-400 mb-1">Filter by Sensor</label>
              <select
                value={auditSensorFilter}
                onChange={(e) => setAuditSensorFilter(e.target.value)}
                className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
              >
                <option value="">All Sensors</option>
                {KNOWN_SENSORS.map((s) => (
                  <option key={s.code} value={s.code}>
                    {s.code}
                  </option>
                ))}
              </select>
            </div>
            <span className="text-xs text-slate-400">{audits.length} audit entry(s)</span>
          </div>

          <DataTable
            columns={auditColumns}
            rows={audits}
            loading={auditsLoading}
            error={error}
            onRetry={loadAudits}
            emptyTitle="No threshold changes recorded"
            emptyDescription="Creating, updating, deactivating, or seeding thresholds logs an immutable audit entry here."
          />
        </div>
      ) : null}

      {/* Create / Edit Threshold Modal */}
      <Modal
        open={modalOpen}
        title={
          editingRule
            ? `Edit Threshold — ${editingRule.sensor_type} (${
                editingRule.scope_type === "ASSET"
                  ? editingRule.asset_code || `Asset #${editingRule.asset_id}`
                  : editingRule.asset_type
              })`
            : "Create Sensor Threshold"
        }
        onClose={() => {
          if (!saving) setModalOpen(false);
        }}
      >
        <form onSubmit={handleSaveThreshold} className="space-y-4">
          {formError ? (
            <div className="p-3 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-200">
              {formError}
            </div>
          ) : null}

          {!editingRule ? (
            <>
              <div>
                <label className="block text-xs text-slate-300 mb-1">Target Scope</label>
                <div className="grid grid-cols-2 gap-2">
                  {[
                    { id: "ASSET", label: "Per-Asset Override" },
                    { id: "ASSET_TYPE", label: "Asset-Type Default" },
                  ].map((opt) => (
                    <button
                      key={opt.id}
                      type="button"
                      onClick={() => setForm((p) => ({ ...p, scope_type: opt.id }))}
                      className={`px-3 py-2 rounded-lg text-xs font-medium border ${
                        form.scope_type === opt.id
                          ? "bg-teal-500/15 border-teal-500/40 text-teal-200"
                          : "bg-navy-800 border-navy-600 text-slate-300"
                      }`}
                    >
                      {opt.label}
                    </button>
                  ))}
                </div>
              </div>

              {form.scope_type === "ASSET" ? (
                <div>
                  <label className="block text-xs text-slate-300 mb-1">
                    Asset <span className="text-red-400">*</span>
                  </label>
                  <select
                    value={form.asset_id}
                    onChange={(e) => setForm((p) => ({ ...p, asset_id: e.target.value }))}
                    required
                    className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
                  >
                    <option value="">Select asset...</option>
                    {assets.map((a) => (
                      <option key={a.id} value={a.id}>
                        {a.asset_code} — {a.name} ({a.asset_type})
                      </option>
                    ))}
                  </select>
                </div>
              ) : (
                <div>
                  <label className="block text-xs text-slate-300 mb-1">
                    Asset Type <span className="text-red-400">*</span>
                  </label>
                  <input
                    type="text"
                    list="asset-type-options"
                    value={form.asset_type}
                    onChange={(e) => setForm((p) => ({ ...p, asset_type: e.target.value }))}
                    placeholder="e.g., HYDRAULIC_PUMP"
                    required
                    className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
                  />
                  <datalist id="asset-type-options">
                    {assetTypes.map((t) => (
                      <option key={t} value={t} />
                    ))}
                  </datalist>
                </div>
              )}

              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                <div className="sm:col-span-2">
                  <label className="block text-xs text-slate-300 mb-1">
                    Sensor Channel <span className="text-red-400">*</span>
                  </label>
                  <select
                    value={form.sensor_type}
                    onChange={(e) => handleSensorSelection(e.target.value)}
                    className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
                  >
                    {KNOWN_SENSORS.map((s) => (
                      <option key={s.code} value={s.code}>
                        {s.label}
                      </option>
                    ))}
                    <option value="__CUSTOM__">Custom Sensor Type...</option>
                  </select>
                </div>

                <div>
                  <label className="block text-xs text-slate-300 mb-1">
                    Unit <span className="text-red-400">*</span>
                  </label>
                  <input
                    type="text"
                    value={form.unit}
                    onChange={(e) => setForm((p) => ({ ...p, unit: e.target.value }))}
                    readOnly={form.sensor_type !== "__CUSTOM__"}
                    placeholder="bar, C, mm/s"
                    required
                    className={`w-full px-3 py-2 rounded-lg border text-xs text-slate-100 ${
                      form.sensor_type !== "__CUSTOM__"
                        ? "bg-navy-900 border-navy-700 text-slate-400"
                        : "bg-navy-800 border-navy-600"
                    }`}
                  />
                </div>
              </div>

              {form.sensor_type === "__CUSTOM__" ? (
                <div>
                  <label className="block text-xs text-slate-300 mb-1">
                    Custom Sensor Code <span className="text-red-400">*</span>
                  </label>
                  <input
                    type="text"
                    maxLength={32}
                    value={form.custom_sensor_type}
                    onChange={(e) =>
                      setForm((p) => ({ ...p, custom_sensor_type: e.target.value }))
                    }
                    placeholder="e.g., OIL_LEVEL"
                    required
                    className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
                  />
                </div>
              ) : null}
            </>
          ) : null}

          <div>
            <label className="block text-xs text-slate-300 mb-1">Alert Direction</label>
            <select
              value={form.comparison_mode}
              onChange={(e) => setForm((p) => ({ ...p, comparison_mode: e.target.value }))}
              className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
            >
              <option value="ABOVE">
                ABOVE — Alert when value rises above Warning &lt; Critical
              </option>
              <option value="BELOW">
                BELOW — Alert when value drops below Critical &lt; Warning
              </option>
            </select>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs text-slate-300 mb-1">
                Min Physical Limit ({form.unit || "unit"}) <span className="text-red-400">*</span>
              </label>
              <input
                type="number"
                step="any"
                required
                value={form.min_value}
                onChange={(e) => setForm((p) => ({ ...p, min_value: e.target.value }))}
                className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
              />
            </div>

            <div>
              <label className="block text-xs text-slate-300 mb-1">
                Max Physical Limit ({form.unit || "unit"}) <span className="text-red-400">*</span>
              </label>
              <input
                type="number"
                step="any"
                required
                value={form.max_value}
                onChange={(e) => setForm((p) => ({ ...p, max_value: e.target.value }))}
                className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
              />
            </div>

            <div>
              <label className="block text-xs text-amber-300 mb-1">
                Warning Threshold ({form.unit || "unit"}) <span className="text-red-400">*</span>
              </label>
              <input
                type="number"
                step="any"
                required
                value={form.warning_threshold}
                onChange={(e) =>
                  setForm((p) => ({ ...p, warning_threshold: e.target.value }))
                }
                className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
              />
            </div>

            <div>
              <label className="block text-xs text-red-300 mb-1">
                Critical Threshold ({form.unit || "unit"}) <span className="text-red-400">*</span>
              </label>
              <input
                type="number"
                step="any"
                required
                value={form.critical_threshold}
                onChange={(e) =>
                  setForm((p) => ({ ...p, critical_threshold: e.target.value }))
                }
                className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
              />
            </div>
          </div>

          <p className="text-[11px] text-slate-400">
            Required consistency:{" "}
            {form.comparison_mode === "ABOVE"
              ? "Min ≤ Warning < Critical ≤ Max"
              : "Min ≤ Critical < Warning ≤ Max"}
          </p>

          <label className="flex items-center gap-2 text-xs text-slate-200">
            <input
              type="checkbox"
              checked={form.enabled}
              onChange={(e) => setForm((p) => ({ ...p, enabled: e.target.checked }))}
              className="rounded border-navy-600 bg-navy-800 text-teal-500"
            />
            <span>Rule enabled for active ingestion validation and alerts</span>
          </label>

          <div>
            <label className="block text-xs text-slate-300 mb-1">Notes (Optional)</label>
            <input
              type="text"
              value={form.notes}
              onChange={(e) => setForm((p) => ({ ...p, notes: e.target.value }))}
              placeholder="Equipment spec or operating context..."
              className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
            />
          </div>

          <div>
            <label className="block text-xs text-slate-300 mb-1">
              Audit Change Reason (Optional)
            </label>
            <input
              type="text"
              value={form.reason}
              onChange={(e) => setForm((p) => ({ ...p, reason: e.target.value }))}
              placeholder="Reason recorded in threshold audit history..."
              className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
            />
          </div>

          <div className="flex justify-end gap-2 pt-2">
            <button
              type="button"
              disabled={saving}
              onClick={() => setModalOpen(false)}
              className="px-4 py-2 rounded-lg bg-navy-800 hover:bg-navy-700 text-xs text-slate-300 disabled:opacity-50"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="px-4 py-2 rounded-lg bg-teal-500 hover:bg-teal-400 text-navy-950 font-semibold text-xs disabled:opacity-50"
            >
              {saving ? "Saving..." : editingRule ? "Update Threshold" : "Create Threshold"}
            </button>
          </div>
        </form>
      </Modal>

      {/* Deactivate / Activate Confirmation Modal */}
      <Modal
        open={toggleModal.open}
        title={
          toggleModal.targetEnabled
            ? `Activate ${toggleModal.rule?.sensor_type} Threshold`
            : `Deactivate ${toggleModal.rule?.sensor_type} Threshold`
        }
        onClose={() => {
          if (!toggling) setToggleModal({ open: false, rule: null, targetEnabled: false, reason: "" });
        }}
      >
        <form onSubmit={handleConfirmToggle} className="space-y-4">
          <div
            className={`p-3 rounded-lg border text-xs ${
              toggleModal.targetEnabled
                ? "bg-emerald-500/10 border-emerald-500/30 text-emerald-200"
                : "bg-amber-500/10 border-amber-500/30 text-amber-200"
            }`}
          >
            {toggleModal.targetEnabled
              ? "Re-activating this rule resumes threshold validation and breach alerting. Historical alerts remain untouched."
              : "Deactivating this rule stops threshold classification for this scope. Incoming readings will be flagged UNCONFIGURED until re-enabled, and historical alerts are preserved."}
          </div>

          <div>
            <label className="block text-xs text-slate-300 mb-1">Audit Reason (Optional)</label>
            <input
              type="text"
              value={toggleModal.reason}
              onChange={(e) => setToggleModal((p) => ({ ...p, reason: e.target.value }))}
              placeholder="e.g., Sensor undergoing recalibration"
              className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
            />
          </div>

          <div className="flex justify-end gap-2">
            <button
              type="button"
              disabled={toggling}
              onClick={() =>
                setToggleModal({ open: false, rule: null, targetEnabled: false, reason: "" })
              }
              className="px-4 py-2 rounded-lg bg-navy-800 hover:bg-navy-700 text-xs text-slate-300"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={toggling}
              className={`px-4 py-2 rounded-lg font-semibold text-xs disabled:opacity-50 ${
                toggleModal.targetEnabled
                  ? "bg-emerald-500 hover:bg-emerald-400 text-navy-950"
                  : "bg-red-500 hover:bg-red-400 text-white"
              }`}
            >
              {toggling
                ? "Saving..."
                : toggleModal.targetEnabled
                ? "Confirm Activation"
                : "Confirm Deactivation"}
            </button>
          </div>
        </form>
      </Modal>

      {/* Per-Rule Audit Modal */}
      <Modal
        open={ruleAuditModal.open}
        title={`Change History — ${ruleAuditModal.rule?.sensor_type || ""}`}
        onClose={() =>
          setRuleAuditModal({ open: false, rule: null, audits: [], loading: false })
        }
      >
        {ruleAuditModal.loading ? (
          <LoadingState message="Loading audit history..." />
        ) : ruleAuditModal.audits.length === 0 ? (
          <EmptyState title="No audit history found" description="No changes recorded." />
        ) : (
          <div className="space-y-3">
            {ruleAuditModal.audits.map((a) => (
              <div
                key={a.id}
                className="p-3 rounded-lg bg-navy-800/70 border border-navy-700 text-xs space-y-1.5"
              >
                <div className="flex items-center justify-between gap-2">
                  <StatusBadge value={a.action} />
                  <span className="text-[11px] text-slate-400 tabular-nums">
                    {formatDateTime(a.created_at)}
                  </span>
                </div>
                <p className="text-slate-200">{summarizeAuditDiff(a)}</p>
                <p className="text-slate-400 text-[11px]">
                  By {a.changed_by_name || "System Seed"}
                  {a.reason ? ` — ${a.reason}` : ""}
                </p>
              </div>
            ))}
          </div>
        )}
      </Modal>

      {/* Seed UCI Demo Defaults Confirmation Modal */}
      <Modal
        open={seedModalOpen}
        title="Load UCI Dataset 447 Demonstration Defaults"
        onClose={() => {
          if (!seeding) setSeedModalOpen(false);
        }}
      >
        <form onSubmit={handleSeedDemo} className="space-y-4">
          <div className="p-3 rounded-lg bg-amber-500/10 border border-amber-500/30 text-xs text-amber-100 space-y-1">
            <p className="font-semibold">Demonstration Configuration Only</p>
            <p className="text-amber-100/85">
              Populates initial asset-type default thresholds grounded in observed min/max ranges
              from the UCI Hydraulic Systems Dataset (ID 447). Rules are clearly labelled{" "}
              <code>UCI Demo Default</code> and existing Admin-configured rules will not be
              overwritten.
            </p>
          </div>

          <div>
            <label className="block text-xs text-slate-300 mb-1">Target Asset Type</label>
            <input
              type="text"
              value={seedAssetType}
              onChange={(e) => setSeedAssetType(e.target.value)}
              required
              className="w-full px-3 py-2 rounded-lg bg-navy-800 border border-navy-600 text-xs text-slate-100"
            />
          </div>

          <div className="flex justify-end gap-2">
            <button
              type="button"
              disabled={seeding}
              onClick={() => setSeedModalOpen(false)}
              className="px-4 py-2 rounded-lg bg-navy-800 hover:bg-navy-700 text-xs text-slate-300"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={seeding}
              className="px-4 py-2 rounded-lg bg-teal-500 hover:bg-teal-400 text-navy-950 font-semibold text-xs disabled:opacity-50"
            >
              {seeding ? "Loading..." : "Load Demo Defaults"}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
