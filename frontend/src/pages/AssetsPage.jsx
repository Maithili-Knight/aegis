import { useCallback, useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { assetsApi } from "../api/services";
import DataTable from "../components/ui/DataTable";
import Modal from "../components/ui/Modal";
import StatusBadge from "../components/ui/StatusBadge";
import { useAuth } from "../context/AuthContext";

const INITIAL_FORM = {
  asset_code: "",
  name: "",
  asset_type: "HYDRAULIC_PUMP",
  location: "",
  manufacturer: "",
  model: "",
  installation_date: "",
  criticality: "MEDIUM",
  status: "OPERATIONAL",
};

export default function AssetsPage() {
  const { hasRole } = useAuth();
  const isAdmin = hasRole("ADMIN");
  const navigate = useNavigate();

  const [assets, setAssets] = useState([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [statusFilter, setStatusFilter] = useState("");
  const [criticalityFilter, setCriticalityFilter] = useState("");
  const [search, setSearch] = useState("");

  const [modalOpen, setModalOpen] = useState(false);
  const [editingAsset, setEditingAsset] = useState(null);
  const [form, setForm] = useState(INITIAL_FORM);
  const [formError, setFormError] = useState("");
  const [saving, setSaving] = useState(false);

  const loadAssets = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const params = {};
      if (statusFilter) params.status = statusFilter;
      if (criticalityFilter) params.criticality = criticalityFilter;
      const data = await assetsApi.list(params);
      setAssets(data);
    } catch (err) {
      setError(err.message || "Failed to load assets.");
    } finally {
      setLoading(false);
    }
  }, [statusFilter, criticalityFilter]);

  useEffect(() => {
    loadAssets();
  }, [loadAssets]);

  const openCreateModal = () => {
    setEditingAsset(null);
    setForm(INITIAL_FORM);
    setFormError("");
    setModalOpen(true);
  };

  const openEditModal = (e, asset) => {
    e.stopPropagation();
    setEditingAsset(asset);
    setForm({
      asset_code: asset.asset_code || "",
      name: asset.name || "",
      asset_type: asset.asset_type || "HYDRAULIC_PUMP",
      location: asset.location || "",
      manufacturer: asset.manufacturer || "",
      model: asset.model || "",
      installation_date: asset.installation_date || "",
      criticality: asset.criticality || "MEDIUM",
      status: asset.status || "OPERATIONAL",
    });
    setFormError("");
    setModalOpen(true);
  };

  const handleSave = async (e) => {
    e.preventDefault();
    setFormError("");
    setSaving(true);
    try {
      const payload = {
        ...form,
        installation_date: form.installation_date || null,
      };
      if (editingAsset) {
        await assetsApi.update(editingAsset.id, payload);
      } else {
        await assetsApi.create(payload);
      }
      setModalOpen(false);
      await loadAssets();
    } catch (err) {
      setFormError(err.message || "Could not save asset.");
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async (e, asset) => {
    e.stopPropagation();
    if (!window.confirm(`Delete asset ${asset.asset_code} (${asset.name})?`)) return;
    try {
      await assetsApi.remove(asset.id);
      await loadAssets();
    } catch (err) {
      setError(err.message || "Could not delete asset.");
    }
  };

  const filteredAssets = assets.filter((a) => {
    if (!search.trim()) return true;
    const q = search.toLowerCase();
    return (
      a.asset_code.toLowerCase().includes(q) ||
      a.name.toLowerCase().includes(q) ||
      a.location.toLowerCase().includes(q)
    );
  });

  const columns = [
    { key: "asset_code", label: "Asset Code" },
    { key: "name", label: "Name" },
    { key: "asset_type", label: "Type" },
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

  if (isAdmin) {
    columns.push({
      key: "actions",
      label: "Actions",
      render: (row) => (
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={(e) => openEditModal(e, row)}
            className="p-1.5 rounded-lg text-slate-300 hover:text-teal-300 hover:bg-navy-800"
            title="Edit asset"
          >
            <Pencil className="w-4 h-4" />
          </button>
          <button
            type="button"
            onClick={(e) => handleDelete(e, row)}
            className="p-1.5 rounded-lg text-slate-300 hover:text-red-400 hover:bg-navy-800"
            title="Delete asset"
          >
            <Trash2 className="w-4 h-4" />
          </button>
        </div>
      ),
    });
  }

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-100">Industrial Asset Registry</h2>
          <p className="text-xs text-slate-400">
            Click any asset row to inspect live sensor telemetry and specifications.
          </p>
        </div>
        {isAdmin ? (
          <button
            type="button"
            onClick={openCreateModal}
            className="inline-flex items-center gap-2 px-4 py-2 rounded-lg bg-teal-500 hover:bg-teal-400 text-navy-950 font-semibold text-xs self-start sm:self-auto"
          >
            <Plus className="w-4 h-4" />
            <span>Register Asset</span>
          </button>
        ) : null}
      </div>

      {/* Filters */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
        <input
          type="text"
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search code, name, or location..."
          className="px-3.5 py-2 rounded-lg bg-navy-900 border border-navy-700 text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:border-teal-500"
        />
        <select
          value={statusFilter}
          onChange={(e) => setStatusFilter(e.target.value)}
          className="px-3.5 py-2 rounded-lg bg-navy-900 border border-navy-700 text-sm text-slate-100 focus:outline-none focus:border-teal-500"
        >
          <option value="">All Statuses</option>
          <option value="OPERATIONAL">OPERATIONAL</option>
          <option value="WARNING">WARNING</option>
          <option value="CRITICAL">CRITICAL</option>
          <option value="UNDER_MAINTENANCE">UNDER_MAINTENANCE</option>
          <option value="DECOMMISSIONED">DECOMMISSIONED</option>
        </select>
        <select
          value={criticalityFilter}
          onChange={(e) => setCriticalityFilter(e.target.value)}
          className="px-3.5 py-2 rounded-lg bg-navy-900 border border-navy-700 text-sm text-slate-100 focus:outline-none focus:border-teal-500"
        >
          <option value="">All Criticalities</option>
          <option value="LOW">LOW</option>
          <option value="MEDIUM">MEDIUM</option>
          <option value="HIGH">HIGH</option>
          <option value="CRITICAL">CRITICAL</option>
        </select>
      </div>

      <DataTable
        columns={columns}
        rows={filteredAssets}
        loading={loading}
        error={error}
        onRetry={loadAssets}
        emptyTitle="No matching assets"
        emptyDescription="Adjust filters or register a new pump asset."
        onRowClick={(row) => navigate(`/assets/${row.id}`)}
      />

      <Modal
        open={modalOpen}
        title={editingAsset ? `Edit ${editingAsset.asset_code}` : "Register New Asset"}
        onClose={() => setModalOpen(false)}
      >
        <form onSubmit={handleSave} className="space-y-3.5">
          {formError ? (
            <div className="p-3 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-300">
              {formError}
            </div>
          ) : null}

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs text-slate-300 mb-1">Asset Code *</label>
              <input
                type="text"
                required
                value={form.asset_code}
                onChange={(e) => setForm({ ...form, asset_code: e.target.value })}
                placeholder="PUMP-HYD-004"
                className="w-full px-3 py-2 rounded-lg bg-navy-950 border border-navy-700 text-sm text-slate-100"
              />
            </div>
            <div>
              <label className="block text-xs text-slate-300 mb-1">Asset Type *</label>
              <input
                type="text"
                required
                value={form.asset_type}
                onChange={(e) => setForm({ ...form, asset_type: e.target.value })}
                className="w-full px-3 py-2 rounded-lg bg-navy-950 border border-navy-700 text-sm text-slate-100"
              />
            </div>
          </div>

          <div>
            <label className="block text-xs text-slate-300 mb-1">Asset Name *</label>
            <input
              type="text"
              required
              value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
              placeholder="Primary Axial Piston Pump"
              className="w-full px-3 py-2 rounded-lg bg-navy-950 border border-navy-700 text-sm text-slate-100"
            />
          </div>

          <div>
            <label className="block text-xs text-slate-300 mb-1">Location *</label>
            <input
              type="text"
              required
              value={form.location}
              onChange={(e) => setForm({ ...form, location: e.target.value })}
              placeholder="Plant 1 - Press Line C"
              className="w-full px-3 py-2 rounded-lg bg-navy-950 border border-navy-700 text-sm text-slate-100"
            />
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            <div>
              <label className="block text-xs text-slate-300 mb-1">Manufacturer</label>
              <input
                type="text"
                value={form.manufacturer}
                onChange={(e) => setForm({ ...form, manufacturer: e.target.value })}
                className="w-full px-3 py-2 rounded-lg bg-navy-950 border border-navy-700 text-sm text-slate-100"
              />
            </div>
            <div>
              <label className="block text-xs text-slate-300 mb-1">Model</label>
              <input
                type="text"
                value={form.model}
                onChange={(e) => setForm({ ...form, model: e.target.value })}
                className="w-full px-3 py-2 rounded-lg bg-navy-950 border border-navy-700 text-sm text-slate-100"
              />
            </div>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            <div>
              <label className="block text-xs text-slate-300 mb-1">Install Date</label>
              <input
                type="date"
                value={form.installation_date}
                onChange={(e) => setForm({ ...form, installation_date: e.target.value })}
                className="w-full px-3 py-2 rounded-lg bg-navy-950 border border-navy-700 text-sm text-slate-100"
              />
            </div>
            <div>
              <label className="block text-xs text-slate-300 mb-1">Criticality</label>
              <select
                value={form.criticality}
                onChange={(e) => setForm({ ...form, criticality: e.target.value })}
                className="w-full px-3 py-2 rounded-lg bg-navy-950 border border-navy-700 text-sm text-slate-100"
              >
                <option value="LOW">LOW</option>
                <option value="MEDIUM">MEDIUM</option>
                <option value="HIGH">HIGH</option>
                <option value="CRITICAL">CRITICAL</option>
              </select>
            </div>
            <div>
              <label className="block text-xs text-slate-300 mb-1">Status</label>
              <select
                value={form.status}
                onChange={(e) => setForm({ ...form, status: e.target.value })}
                className="w-full px-3 py-2 rounded-lg bg-navy-950 border border-navy-700 text-sm text-slate-100"
              >
                <option value="OPERATIONAL">OPERATIONAL</option>
                <option value="WARNING">WARNING</option>
                <option value="CRITICAL">CRITICAL</option>
                <option value="UNDER_MAINTENANCE">UNDER_MAINTENANCE</option>
                <option value="DECOMMISSIONED">DECOMMISSIONED</option>
              </select>
            </div>
          </div>

          <div className="flex justify-end gap-2 pt-3 border-t border-navy-700">
            <button
              type="button"
              onClick={() => setModalOpen(false)}
              className="px-4 py-2 rounded-lg bg-navy-800 text-xs text-slate-300 hover:bg-navy-700"
            >
              Cancel
            </button>
            <button
              type="submit"
              disabled={saving}
              className="px-4 py-2 rounded-lg bg-teal-500 hover:bg-teal-400 text-navy-950 font-semibold text-xs disabled:opacity-60"
            >
              {saving ? "Saving..." : editingAsset ? "Save Changes" : "Create Asset"}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
