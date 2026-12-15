import apiClient from "./client";

export const healthApi = {
  check: async () => {
    const res = await apiClient.get("/health");
    return res.data.data;
  },
};

export const authApi = {
  login: async (credentials) => {
    const res = await apiClient.post("/auth/login", credentials);
    return res.data.data;
  },
  register: async (payload) => {
    const res = await apiClient.post("/auth/register", payload);
    return res.data.data;
  },
  me: async () => {
    const res = await apiClient.get("/auth/me");
    return res.data.data;
  },
};

export const usersApi = {
  list: async (role) => {
    const params = role ? { role } : undefined;
    const res = await apiClient.get("/users", { params });
    return res.data.data.users;
  },
};

export const assetsApi = {
  list: async (params = {}) => {
    const res = await apiClient.get("/assets", { params });
    return res.data.data.assets;
  },
  prioritized: async () => {
    const res = await apiClient.get("/assets/prioritized");
    return res.data.data;
  },
  get: async (assetId) => {
    const res = await apiClient.get(`/assets/${assetId}`);
    return res.data.data.asset;
  },
  create: async (payload) => {
    const res = await apiClient.post("/assets", payload);
    return res.data.data.asset;
  },
  update: async (assetId, payload) => {
    const res = await apiClient.put(`/assets/${assetId}`, payload);
    return res.data.data.asset;
  },
  remove: async (assetId) => {
    const res = await apiClient.delete(`/assets/${assetId}`);
    return res.data.data;
  },
};

export const sensorsApi = {
  getHistory: async (assetId, params = {}) => {
    const res = await apiClient.get(`/sensors/${assetId}`, { params });
    return res.data.data.readings;
  },
  getLatest: async (assetId) => {
    const res = await apiClient.get(`/sensors/${assetId}/latest`);
    return res.data.data.readings;
  },
  ingest: async (payload) => {
    const res = await apiClient.post("/sensors/ingest", payload);
    return res.data.data;
  },
};

export const predictionsApi = {
  run: async (assetId, options = {}) => {
    const res = await apiClient.post(`/predictions/run/${assetId}`, options);
    return res.data.data;
  },
  getHistory: async (assetId, params = {}) => {
    const res = await apiClient.get(`/predictions/${assetId}`, { params });
    return res.data.data.predictions;
  },
  getLatest: async (assetId) => {
    const res = await apiClient.get(`/predictions/${assetId}/latest`);
    return res.data.data.prediction;
  },
  getExplanation: async (assetId) => {
    const res = await apiClient.get(`/predictions/${assetId}/explanation`);
    return res.data.data.explanation;
  },
};

export const alertsApi = {
  list: async (params = {}) => {
    const res = await apiClient.get("/alerts", { params });
    return res.data.data.alerts;
  },
  get: async (alertId) => {
    const res = await apiClient.get(`/alerts/${alertId}`);
    return res.data.data.alert;
  },
  updateStatus: async (alertId, status) => {
    const res = await apiClient.patch(`/alerts/${alertId}`, { status });
    return res.data.data.alert;
  },
};

export const workOrdersApi = {
  list: async (params = {}) => {
    const res = await apiClient.get("/work-orders", { params });
    return res.data.data.work_orders;
  },
  get: async (workOrderId) => {
    const res = await apiClient.get(`/work-orders/${workOrderId}`);
    return res.data.data.work_order;
  },
  create: async (payload) => {
    const res = await apiClient.post("/work-orders", payload);
    return res.data.data.work_order;
  },
  update: async (workOrderId, payload) => {
    const res = await apiClient.patch(`/work-orders/${workOrderId}`, payload);
    return res.data.data.work_order;
  },
  listLogs: async (workOrderId) => {
    const res = await apiClient.get(`/work-orders/${workOrderId}/logs`);
    return res.data.data.logs;
  },
  addLog: async (workOrderId, payload) => {
    const res = await apiClient.post(`/work-orders/${workOrderId}/logs`, payload);
    return res.data.data.log;
  },
};

export const thresholdsApi = {
  list: async (params = {}) => {
    const res = await apiClient.get("/thresholds", { params });
    return res.data.data.thresholds;
  },
  get: async (thresholdId) => {
    const res = await apiClient.get(`/thresholds/${thresholdId}`);
    return res.data.data.threshold;
  },
  create: async (payload) => {
    const res = await apiClient.post("/thresholds", payload);
    return res.data.data.threshold;
  },
  update: async (thresholdId, payload) => {
    const res = await apiClient.patch(`/thresholds/${thresholdId}`, payload);
    return res.data.data.threshold;
  },
  deactivate: async (thresholdId, reason) => {
    const res = await apiClient.post(`/thresholds/${thresholdId}/deactivate`, {
      ...(reason ? { reason } : {}),
    });
    return res.data.data;
  },
  activate: async (thresholdId, reason) => {
    const res = await apiClient.post(`/thresholds/${thresholdId}/activate`, {
      ...(reason ? { reason } : {}),
    });
    return res.data.data;
  },
  getEffective: async (assetId) => {
    const res = await apiClient.get(`/thresholds/effective/${assetId}`);
    return res.data.data;
  },
  listAudits: async (params = {}) => {
    const res = await apiClient.get("/thresholds/audits", { params });
    return res.data.data.audits;
  },
  getAuditsForThreshold: async (thresholdId, params = {}) => {
    const res = await apiClient.get(`/thresholds/${thresholdId}/audits`, { params });
    return res.data.data.audits;
  },
  seedDemoDefaults: async (assetType = "HYDRAULIC_PUMP") => {
    const res = await apiClient.post("/thresholds/demo-defaults", {
      asset_type: assetType,
    });
    return res.data.data;
  },
};

export const mlOpsApi = {
  overview: async () => {
    const res = await apiClient.get("/ml/overview");
    return res.data.data;
  },
  listOutcomes: async () => {
    const res = await apiClient.get("/ml/outcomes");
    return res.data.data;
  },
  verifyOutcome: async (payload) => {
    const res = await apiClient.post("/ml/outcomes", payload);
    return res.data.data.outcome;
  },
  retrain: async (payload = {}) => {
    const res = await apiClient.post("/ml/retrain", payload, { timeout: 90000 });
    return res.data.data;
  },
  approve: async (version, notes = "") => {
    const res = await apiClient.post(`/ml/models/${encodeURIComponent(version)}/approve`, {
      notes,
    });
    return res.data.data;
  },
  reject: async (version, notes = "") => {
    const res = await apiClient.post(`/ml/models/${encodeURIComponent(version)}/reject`, {
      notes,
    });
    return res.data.data;
  },
  rollback: async (version, notes = "") => {
    const res = await apiClient.post(`/ml/models/${encodeURIComponent(version)}/rollback`, {
      notes,
    });
    return res.data.data;
  },
};
