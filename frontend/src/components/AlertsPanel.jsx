import React, { useEffect, useState, useCallback } from "react";

const API_BASE = "http://localhost:8000";

export default function AlertsPanel({
  serverId = "00000000-0000-0000-0000-000000000001",
  limit = 20,
}) {
  const [alerts, setAlerts] = useState([]);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState(null);

  const fetchAlerts = useCallback(async () => {
    setLoading(true);
    setErr(null);
    try {
      const res = await fetch(
        `${API_BASE}/api/v1/alerts?server_id=${serverId}&limit=${limit}`
      );
      const data = await res.json();
      setAlerts(data.alerts || []);
    } catch (e) {
      setErr(e.message || "Failed to fetch alerts");
    } finally {
      setLoading(false);
    }
  }, [serverId, limit]);

  useEffect(() => {
    fetchAlerts();
  }, [fetchAlerts]);

  async function ackAlert(id) {
    await fetch(`${API_BASE}/api/v1/alerts/${id}/ack`, { method: "POST" });
    fetchAlerts();
  }

  async function resolveAlert(id) {
    await fetch(`${API_BASE}/api/v1/alerts/${id}/resolve`, { method: "POST" });
    fetchAlerts();
  }

  return (
    <div style={{ border: "1px solid #eee", padding: 16, borderRadius: 8 }}>
      <div style={{ display: "flex", justifyContent: "space-between" }}>
        <h3>Active Alerts</h3>
        <button onClick={fetchAlerts}>Refresh</button>
      </div>

      {loading && <div>Loading…</div>}
      {err && <div style={{ color: "red" }}>{err}</div>}

      {!loading && alerts.length === 0 && <div>No alerts</div>}

      {alerts.map((a) => (
        <div
          key={a.id}
          style={{
            padding: "12px 0",
            borderBottom: "1px solid #f2f2f2",
            display: "flex",
            justifyContent: "space-between",
          }}
        >
          <div>
            <div style={{ fontWeight: 700 }}>
              {a.metric} — {a.severity}
            </div>
            <div style={{ fontSize: 12, color: "#666" }}>
              {new Date(a.created_at).toLocaleString()}
            </div>
            <div style={{ fontSize: 13 }}>{a.message}</div>
          </div>

          <div style={{ display: "flex", gap: 8 }}>
            {a.status === "open" && (
              <>
                <button onClick={() => ackAlert(a.id)}>ACK</button>
                <button onClick={() => resolveAlert(a.id)}>RESOLVE</button>
              </>
            )}

            {a.status === "ACKED" && (
              <button onClick={() => resolveAlert(a.id)}>RESOLVE</button>
            )}

            {a.status === "RESOLVED" && (
              <span style={{ color: "green", fontWeight: 700 }}>
                RESOLVED
              </span>
            )}
          </div>
        </div>
      ))}
    </div>
  );
}

