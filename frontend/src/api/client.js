import axios from "axios";
import { clearStoredToken, getStoredToken, TOKEN_STORAGE_KEY } from "../utils/auth";

export { TOKEN_STORAGE_KEY };

const apiClient = axios.create({
  baseURL: import.meta.env.VITE_API_BASE_URL || "http://localhost:5000/api",
  timeout: 10000,
  headers: {
    "Content-Type": "application/json",
  },
});

apiClient.interceptors.request.use((config) => {
  const token = getStoredToken();
  if (token) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

apiClient.interceptors.response.use(
  (response) => response,
  (error) => {
    const status = error?.response?.status;
    const reqUrl = error?.config?.url || "";
    const isAuthAttempt = reqUrl.includes("/auth/login") || reqUrl.includes("/auth/register");

    if (status === 401 && !isAuthAttempt) {
      clearStoredToken();
      if (typeof window !== "undefined") {
        window.dispatchEvent(
          new CustomEvent("aegis:auth-expired", {
            detail: { code: error?.response?.data?.error?.code || "UNAUTHORIZED" },
          })
        );
      }
    }

    const message =
      error?.response?.data?.error?.message ||
      error?.response?.data?.message ||
      error?.message ||
      "Unexpected network error";

    return Promise.reject({
      status: status || 0,
      code: error?.response?.data?.error?.code || "NETWORK_ERROR",
      message,
      details: error?.response?.data?.error?.details || null,
    });
  }
);

export default apiClient;
