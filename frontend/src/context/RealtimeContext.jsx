import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import apiClient from "../api/client";
import { useAuth } from "./AuthContext";

const RealtimeContext = createContext(null);

function resolveWebSocketBaseUrl() {
  const apiBase = apiClient.defaults.baseURL || "/api";
  if (apiBase.startsWith("http://") || apiBase.startsWith("https://")) {
    const normalized = apiBase.replace(/\/+$/, "");
    const wsProtocol = normalized.startsWith("https://") ? "wss://" : "ws://";
    return `${wsProtocol}${normalized.replace(/^https?:\/\//, "")}/ws`;
  }
  const wsProto = window.location.protocol === "https:" ? "wss:" : "ws:";
  const cleanPrefix = apiBase.replace(/\/+$/, "");
  return `${wsProto}//${window.location.host}${cleanPrefix}/ws`;
}

function buildToastMeta(event) {
  const { type, data = {}, timestamp } = event;
  switch (type) {
    case "alert.created":
      return {
        tone: data.severity === "CRITICAL" || data.severity === "HIGH" ? "critical" : "warning",
        title: `New ${data.severity || ""} Alert: ${data.alert_type || "Detection"}`.trim(),
        detail: data.asset_code
          ? `${data.asset_code} · Status ${data.status || "OPEN"}`
          : `Asset #${data.asset_id}`,
        timestamp,
      };
    case "prediction.generated":
      return {
        tone: data.predicted_condition === "SEVERE_LEAKAGE" ? "critical" : "info",
        title: `AI Prediction (${data.model_version || "ML"})`,
        detail: `${data.asset_code || `Asset #${data.asset_id}`} · ${String(
          data.predicted_condition || ""
        ).replace(/_/g, " ")} (Health ${Number(data.health_score ?? 0).toFixed(1)})`,
        timestamp,
      };
    case "work_order.created":
      return {
        tone: "info",
        title: `Work Order #${data.work_order_id} Created`,
        detail: `${data.asset_code || `Asset #${data.asset_id}`} · ${data.priority || "MEDIUM"} priority`,
        timestamp,
      };
    case "work_order.assigned":
      return {
        tone: "info",
        title: `Work Order #${data.work_order_id} Assigned`,
        detail: data.assigned_to_name
          ? `Assigned to ${data.assigned_to_name}`
          : "Technician assignment updated",
        timestamp,
      };
    case "work_order.status_changed":
      return {
        tone: data.status === "COMPLETED" ? "healthy" : "info",
        title: `Work Order #${data.work_order_id} → ${String(data.status || "").replace(/_/g, " ")}`,
        detail: data.asset_code || `Asset #${data.asset_id}`,
        timestamp,
      };
    case "model.retrained":
      return {
        tone: data.validation_passed ? "healthy" : "warning",
        title: `Retraining ${data.status || "Run"} (${data.run_code || ""})`,
        detail: data.candidate_model_version
          ? `Candidate ${data.candidate_model_version} ready for review`
          : "Insufficient verified candidates",
        timestamp,
      };
    case "model.promoted":
      return {
        tone: "healthy",
        title: `Model ${data.version} Promoted`,
        detail: `Activated by ${data.promoted_by || "Admin"}`,
        timestamp,
      };
    case "model.rolled_back":
      return {
        tone: "warning",
        title: `Model Rolled Back to ${data.active_version}`,
        detail: `Initiated by ${data.actor || "Admin"}`,
        timestamp,
      };
    default:
      return null;
  }
}

export function RealtimeProvider({ children }) {
  const { isAuthenticated, token, user } = useAuth();
  const [connectionState, setConnectionState] = useState("offline");
  const [toasts, setToasts] = useState([]);
  const [lastEvent, setLastEvent] = useState(null);

  const wsRef = useRef(null);
  const reconnectTimerRef = useRef(null);
  const pingTimerRef = useRef(null);
  const retryCountRef = useRef(0);
  const seenEventIdsRef = useRef(new Set());
  const listenersRef = useRef(new Set());

  const dismissToast = useCallback((toastId) => {
    setToasts((prev) => prev.filter((t) => t.id !== toastId));
  }, []);

  const pushToast = useCallback((toast) => {
    setToasts((prev) => [toast, ...prev].slice(0, 4));
    setTimeout(() => {
      setToasts((prev) => prev.filter((t) => t.id !== toast.id));
    }, 6000);
  }, []);

  const subscribe = useCallback((handler) => {
    listenersRef.current.add(handler);
    return () => {
      listenersRef.current.delete(handler);
    };
  }, []);

  useEffect(() => {
    let cancelled = false;

    const cleanupSocket = () => {
      if (reconnectTimerRef.current) {
        clearTimeout(reconnectTimerRef.current);
        reconnectTimerRef.current = null;
      }
      if (pingTimerRef.current) {
        clearInterval(pingTimerRef.current);
        pingTimerRef.current = null;
      }
      if (wsRef.current) {
        try {
          wsRef.current.onclose = null;
          wsRef.current.close();
        } catch {
          // Ignore close cleanup error
        }
        wsRef.current = null;
      }
    };

    if (!isAuthenticated || !token || !user) {
      cleanupSocket();
      setConnectionState("offline");
      return () => {
        cancelled = true;
      };
    }

    const allowedChannels =
      user.role === "TECHNICIAN"
        ? ["sensors", "predictions", "work_orders"]
        : ["sensors", "predictions", "alerts", "work_orders", "models"];

    const connectSocket = () => {
      if (cancelled) return;
      cleanupSocket();

      const wsUrl = `${resolveWebSocketBaseUrl()}?token=${encodeURIComponent(
        token
      )}&channels=${encodeURIComponent(allowedChannels.join(","))}`;

      let socket;
      try {
        socket = new WebSocket(wsUrl);
      } catch {
        setConnectionState("reconnecting");
        return;
      }
      wsRef.current = socket;

      socket.onopen = () => {
        if (cancelled) return;
        retryCountRef.current = 0;
        setConnectionState("connected");
        pingTimerRef.current = setInterval(() => {
          if (socket.readyState === WebSocket.OPEN) {
            socket.send(JSON.stringify({ action: "ping" }));
          }
        }, 20000);
      };

      socket.onmessage = (msgEvent) => {
        if (cancelled) return;
        let parsed;
        try {
          parsed = JSON.parse(msgEvent.data);
        } catch {
          return;
        }
        if (!parsed || typeof parsed !== "object") return;

        if (parsed.type === "error" && parsed.code === "UNAUTHORIZED") {
          retryCountRef.current = 999;
          setConnectionState("offline");
          cleanupSocket();
          return;
        }

        if (
          parsed.type === "connection.established" ||
          parsed.type === "heartbeat" ||
          parsed.type === "pong" ||
          parsed.type === "subscription.updated"
        ) {
          return;
        }

        // Deduplicate broadcast event IDs cleanly across reconnects
        if (parsed.event_id) {
          if (seenEventIdsRef.current.has(parsed.event_id)) {
            return;
          }
          seenEventIdsRef.current.add(parsed.event_id);
          if (seenEventIdsRef.current.size > 500) {
            const trimmed = Array.from(seenEventIdsRef.current).slice(-250);
            seenEventIdsRef.current = new Set(trimmed);
          }
        }

        setLastEvent(parsed);
        const toastMeta = buildToastMeta(parsed);
        if (toastMeta) {
          pushToast({
            id: parsed.event_id || `${Date.now()}-${Math.random()}`,
            ...toastMeta,
          });
        }

        listenersRef.current.forEach((fn) => {
          try {
            fn(parsed);
          } catch {
            // Never let a subscriber error break socket processing
          }
        });
      };

      socket.onclose = (closeEvent) => {
        if (cancelled) return;
        if (pingTimerRef.current) {
          clearInterval(pingTimerRef.current);
          pingTimerRef.current = null;
        }
        if (closeEvent.code === 4401 || closeEvent.code === 4403 || retryCountRef.current >= 999) {
          setConnectionState("offline");
          return;
        }
        setConnectionState("reconnecting");
        const delayMs = Math.min(15000, 1000 * 2 ** retryCountRef.current);
        retryCountRef.current += 1;
        reconnectTimerRef.current = setTimeout(connectSocket, delayMs);
      };

      socket.onerror = () => {
        // Let onclose handle backoff reconnection
      };
    };

    connectSocket();

    return () => {
      cancelled = true;
      cleanupSocket();
    };
  }, [isAuthenticated, token, user, pushToast]);

  const value = useMemo(
    () => ({
      connectionState,
      toasts,
      dismissToast,
      lastEvent,
      subscribe,
    }),
    [connectionState, toasts, dismissToast, lastEvent, subscribe]
  );

  return <RealtimeContext.Provider value={value}>{children}</RealtimeContext.Provider>;
}

export function useRealtime() {
  const ctx = useContext(RealtimeContext);
  if (!ctx) {
    throw new Error("useRealtime must be used inside RealtimeProvider");
  }
  return ctx;
}

export function useRealtimeRefresh(eventTypes, onRefresh) {
  const { subscribe } = useRealtime();
  const refreshRef = useRef(onRefresh);
  refreshRef.current = onRefresh;
  const typesKey = Array.isArray(eventTypes) ? eventTypes.join("|") : "";

  useEffect(() => {
    const allowed = new Set(typesKey ? typesKey.split("|") : []);
    let debounceTimer = null;

    const unsubscribe = subscribe((event) => {
      if (allowed.size > 0 && !allowed.has(event.type)) return;
      if (debounceTimer) clearTimeout(debounceTimer);
      debounceTimer = setTimeout(() => {
        refreshRef.current(event);
      }, 250);
    });

    return () => {
      if (debounceTimer) clearTimeout(debounceTimer);
      unsubscribe();
    };
  }, [subscribe, typesKey]);
}
