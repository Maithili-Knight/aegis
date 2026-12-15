export const TOKEN_STORAGE_KEY = "aegis_access_token";

export const ROLE_OPTIONS = [
  {
    value: "ADMIN",
    label: "Admin",
    description: "Manage users, assets, system configuration and sensor thresholds.",
    scopeTag: "System Governance",
  },
  {
    value: "MAINTENANCE_MANAGER",
    label: "Manager",
    description: "Monitor asset health, review alerts, prioritize risks and manage work orders.",
    scopeTag: "Operations & Risk",
  },
  {
    value: "TECHNICIAN",
    label: "Technician",
    description: "View assigned work orders, update maintenance status and record repair activities.",
    scopeTag: "Field Execution",
  },
];

export const ROUTE_ALLOWED_ROLES = {
  "/dashboard": ["ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN"],
  "/assets": ["ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN"],
  "/sensors": ["ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN"],
  "/prioritization": ["ADMIN", "MAINTENANCE_MANAGER"],
  "/ai-insights": ["ADMIN", "MAINTENANCE_MANAGER"],
  "/model-ops": ["ADMIN", "MAINTENANCE_MANAGER"],
  "/alerts": ["ADMIN", "MAINTENANCE_MANAGER"],
  "/work-orders": ["ADMIN", "MAINTENANCE_MANAGER", "TECHNICIAN"],
  "/thresholds": ["ADMIN"],
  "/users": ["ADMIN"],
};

export function getDefaultRouteForRole(role) {
  if (role === "TECHNICIAN") {
    return "/work-orders";
  }
  return "/dashboard";
}

export function isPathAuthorizedForRole(pathname, role) {
  if (!pathname || !role) return false;
  const match = Object.keys(ROUTE_ALLOWED_ROLES).find(
    (prefix) => pathname === prefix || pathname.startsWith(`${prefix}/`)
  );
  if (!match) return false;
  return ROUTE_ALLOWED_ROLES[match].includes(role);
}

export function getStoredToken() {
  return sessionStorage.getItem(TOKEN_STORAGE_KEY) || localStorage.getItem(TOKEN_STORAGE_KEY);
}

export function setStoredToken(token, rememberMe = false) {
  sessionStorage.removeItem(TOKEN_STORAGE_KEY);
  localStorage.removeItem(TOKEN_STORAGE_KEY);
  if (rememberMe) {
    localStorage.setItem(TOKEN_STORAGE_KEY, token);
  } else {
    sessionStorage.setItem(TOKEN_STORAGE_KEY, token);
  }
}

export function clearStoredToken() {
  sessionStorage.removeItem(TOKEN_STORAGE_KEY);
  localStorage.removeItem(TOKEN_STORAGE_KEY);
}
