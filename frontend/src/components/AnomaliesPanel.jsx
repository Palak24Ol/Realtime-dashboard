import React, { useEffect, useState, useCallback } from "react";

const API_BASE = "http://localhost:8000";

/**
 * Convert UTC timestamp (from backend) → Local Time
 */
function formatLocalTime(utcString) {
  if (!utcString) return "-";
  const d = new Date(utcString);
  if (isNaN(d.getTime())) return utcString;
  return d.toLocaleString("en-IN", {
    hour12: true,
  });
}

export default function AnomaliesPanel({
  serverId = "00000000-0000-0000-0000-000000000001",
  limit = 10,
  fetchAnomalies: injectedFetch,
}) {
  const [anomalies, setAnomalies] = useState([]);
  const [loading, setLoading] = useState(false);
  const [err, setErr] = useState(null);

  const fetchFn = useCallback(
    async (s = serverId, l = limit) => {
      setErr(null);
      setLoading(true);
      try {
        if (injectedFetch) {
          const result = await injectedFetch(s, l);
          setAnomalies(result?.anomalies ?? []);
        } else {
          const url = `${API_BASE}/api/v1/anomalies?server_id=${encodeURIComponent(
            s
          )}&limit=${encodeURIComponent(l)}`;
          const r = await fetch(url, { credentials: "include" });
          if (!r.ok) {
            const text = await r.text();
            throw new Error(`${r.status} ${text}`);
          }
          const payload = await r.json();
          setAnomalies(payload.anomalies || []);
        }
      } catch (e) {
        console.error("Anomalies fetch error:", e);
        setErr(e.message || String(e));
      } finally {
        setLoading(false);
      }
    },
    [injectedFetch, serverId, limit]
  );

  useEffect(() => {
    fetchFn();
  }, [fetchFn]);

  return (
    <div
      style={{
        borderRadius: 8,
        border: "1px solid #eee",
        padding: 16,
        background: "#fff",
        boxShadow: "0 1px 2px rgba(0,0,0,0.03)",
      }}
    >
      <div
        style={{
          display: "flex",
          justifyContent: "space-between",
          alignItems: "center",
          marginBottom: 8,
        }}
      >
        <h3 style={{ margin: 0 }}>Recent Anomalies</h3>
        <button
          onClick={() => fetchFn()}
          style={{ padding: "6px 12px", borderRadius: 6 }}
        >
          Refresh
        </button>
      </div>

      {loading && <div style={{ padding: 10 }}>Loading...</div>}
      {err && (
        <div
          style={{
            background: "#fdecea",
            color: "#8a1f18",
            padding: 10,
            borderRadius: 6,
          }}
        >
          Error: {err}
        </div>
      )}

      {!loading && !err && anomalies.length === 0 && (
        <div style={{ padding: 10, color: "#666" }}>No anomalies</div>
      )}

      <div>
        {anomalies.map((a, idx) => {
          let details = a.details;
          try {
            if (typeof details === "string") {
              const parsed = JSON.parse(details);
              details = JSON.stringify(parsed, null, 0);
            }
          } catch {}

          return (
            <div
              key={idx}
              style={{
                padding: "12px 0",
                borderBottom: "1px solid #f2f2f2",
                display: "flex",
                justifyContent: "space-between",
                gap: 12,
              }}
            >
              <div style={{ flex: "0 0 220px" }}>
                <div
                  style={{
                    fontSize: 12,
                    fontWeight: 700,
                    textTransform: "uppercase",
                  }}
                >
                  {a.metric}
                </div>

                {/* ✅ FIXED: LOCAL TIME */}
                <div style={{ fontSize: 12, color: "#777" }}>
                  {formatLocalTime(a.created_at)}
                </div>
              </div>

              <div
                style={{
                  flex: 1,
                  color: "#444",
                  fontFamily: "monospace",
                  fontSize: 13,
                }}
              >
                {details}
              </div>

              <div
                style={{
                  flex: "0 0 120px",
                  textAlign: "right",
                  color: "#a33",
                  fontWeight: 700,
                }}
              >
                score: {Number(a.score).toFixed(3)}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
