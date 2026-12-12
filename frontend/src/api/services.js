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
