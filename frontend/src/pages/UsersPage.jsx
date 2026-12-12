import { useCallback, useEffect, useState } from "react";
import { UserPlus } from "lucide-react";
import { authApi, usersApi } from "../api/services";
import DataTable from "../components/ui/DataTable";
import Modal from "../components/ui/Modal";
import StatusBadge from "../components/ui/StatusBadge";
import { useAuth } from "../context/AuthContext";

const INITIAL_USER_FORM = {
  name: "",
  email: "",
  password: "",
  role: "TECHNICIAN",
};

export default function UsersPage() {
  const { hasRole } = useAuth();
  const isAdmin = hasRole("ADMIN");

  const [users, setUsers] = useState([]);
  const [roleFilter, setRoleFilter] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  const [modalOpen, setModalOpen] = useState(false);
  const [form, setForm] = useState(INITIAL_USER_FORM);
  const [formError, setFormError] = useState("");
  const [saving, setSaving] = useState(false);

  const loadUsers = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const data = await usersApi.list(roleFilter || undefined);
      setUsers(data);
    } catch (err) {
      setError(err.message || "Failed to load users.");
    } finally {
      setLoading(false);
    }
  }, [roleFilter]);

  useEffect(() => {
    loadUsers();
  }, [loadUsers]);

  const handleCreateUser = async (e) => {
    e.preventDefault();
    setFormError("");
    setSaving(true);
    try {
      await authApi.register({
        name: form.name.trim(),
        email: form.email.trim(),
        password: form.password,
        role: form.role,
      });
      setModalOpen(false);
      setForm(INITIAL_USER_FORM);
      await loadUsers();
    } catch (err) {
      setFormError(err.message || "Failed to provision user.");
    } finally {
      setSaving(false);
    }
  };

  const columns = [
    { key: "id", label: "ID" },
    { key: "name", label: "Name" },
    { key: "email", label: "Email" },
    {
      key: "role",
      label: "Role",
      render: (r) => <StatusBadge value={r.role} />,
    },
    {
      key: "created_at",
      label: "Created At (UTC)",
      render: (r) => (r.created_at ? new Date(r.created_at).toLocaleString() : "—"),
    },
  ];

  return (
    <div className="space-y-5">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h2 className="text-lg font-semibold text-slate-100">User & Role Directory</h2>
          <p className="text-xs text-slate-400">
            Manage platform access across ADMIN, MAINTENANCE_MANAGER, and TECHNICIAN roles.
          </p>
        </div>

        <div className="flex items-center gap-3">
          <select
            value={roleFilter}
            onChange={(e) => setRoleFilter(e.target.value)}
            className="px-3 py-2 rounded-lg bg-navy-900 border border-navy-700 text-xs text-slate-100"
          >
            <option value="">All Roles</option>
            <option value="ADMIN">ADMIN</option>
            <option value="MAINTENANCE_MANAGER">MAINTENANCE_MANAGER</option>
            <option value="TECHNICIAN">TECHNICIAN</option>
          </select>

          {isAdmin ? (
            <button
              type="button"
              onClick={() => {
                setFormError("");
                setForm(INITIAL_USER_FORM);
                setModalOpen(true);
              }}
              className="inline-flex items-center gap-2 px-3.5 py-2 rounded-lg bg-teal-500 hover:bg-teal-400 text-navy-950 font-semibold text-xs"
            >
              <UserPlus className="w-4 h-4" />
              <span>Provision User</span>
            </button>
          ) : null}
        </div>
      </div>

      <DataTable
        columns={columns}
        rows={users}
        loading={loading}
        error={error}
        onRetry={loadUsers}
        emptyTitle="No users found"
      />

      <Modal open={modalOpen} title="Provision Platform User" onClose={() => setModalOpen(false)}>
        <form onSubmit={handleCreateUser} className="space-y-3.5">
          {formError ? (
            <div className="p-3 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-300">
              {formError}
            </div>
          ) : null}

          <div>
            <label className="block text-xs text-slate-300 mb-1">Full Name *</label>
            <input
              type="text"
              required
              value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
              className="w-full px-3 py-2 rounded-lg bg-navy-950 border border-navy-700 text-sm text-slate-100"
            />
          </div>

          <div>
            <label className="block text-xs text-slate-300 mb-1">Email *</label>
            <input
              type="email"
              required
              value={form.email}
              onChange={(e) => setForm({ ...form, email: e.target.value })}
              className="w-full px-3 py-2 rounded-lg bg-navy-950 border border-navy-700 text-sm text-slate-100"
            />
          </div>

          <div>
            <label className="block text-xs text-slate-300 mb-1">Initial Password *</label>
            <input
              type="password"
              required
              minLength={8}
              value={form.password}
              onChange={(e) => setForm({ ...form, password: e.target.value })}
              className="w-full px-3 py-2 rounded-lg bg-navy-950 border border-navy-700 text-sm text-slate-100"
            />
          </div>

          <div>
            <label className="block text-xs text-slate-300 mb-1">Role *</label>
            <select
              value={form.role}
              onChange={(e) => setForm({ ...form, role: e.target.value })}
              className="w-full px-3 py-2 rounded-lg bg-navy-950 border border-navy-700 text-sm text-slate-100"
            >
              <option value="TECHNICIAN">TECHNICIAN</option>
              <option value="MAINTENANCE_MANAGER">MAINTENANCE_MANAGER</option>
              <option value="ADMIN">ADMIN</option>
            </select>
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
              {saving ? "Creating..." : "Create User"}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
