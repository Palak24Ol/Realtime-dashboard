import React, { useEffect, useState } from "react";
import IncidentDetailsPanel from "./IncidentDetailsPanel";

const API_BASE = "http://localhost:8000";

function formatDuration(start, end) {
  const s = new Date(start);
  const e = end ? new Date(end) : new Date();
  const sec = Math.floor((e - s) / 1000);

  const h = Math.floor(sec / 3600);
  const m = Math.floor((sec % 3600) / 60);
  const r = sec % 60;

  return `${h}h ${m}m ${r}s`;
}

export default function IncidentsPanel({
  serverId = "00000000-0000-0000-0000-000000000001",
}) {
  const [incidents, setIncidents] = useState([]);
  const [loading, setLoading] = useState(false);

  // ✅ MUST be inside component
  const [selectedIncident, setSelectedIncident] = useState(null);

  async function fetchIncidents() {
    setLoading(true);
    try {
      const res = await fetch(
        `${API_BASE}/api/v1/incidents?server_id=${serverId}`
      );
      const data = await res.json();
      setIncidents(data.incidents || []);
    } finally {
      setLoading(false);
    }
  }

  async function resolveIncident(id) {
    await fetch(`${API_BASE}/api/v1/incidents/${id}/resolve`, {
      method: "POST",
    });
    fetchIncidents();
  }

  useEffect(() => {
    fetchIncidents();
    const t = setInterval(fetchIncidents, 5000);
    return () => clearInterval(t);
  }, [serverId]);

  return (
    <div style={{ marginTop: 30 }}>
      <h3>Incidents</h3>

      {loading && <div>Loading…</div>}
      {!loading && incidents.length === 0 && <div>No incidents</div>}

      {incidents.map((i) => (
        <div
          key={i.id}
          onClick={() => setSelectedIncident(i.id)}
          style={{
            border: "1px solid #ddd",
            padding: 12,
            marginBottom: 10,
            borderRadius: 6,
            cursor: "pointer",
            background: i.status === "open" ? "#fff3e0" : "#e8f5e9",
          }}
        >
          <div style={{ fontWeight: 700 }}>
            {i.primary_metric} — {i.severity}
          </div>

          <div>Status: {i.status}</div>
          <div>Alerts: {i.alert_count}</div>
          <div>Open alerts: {i.open_alerts}</div>

          <div>
            Duration: {formatDuration(i.started_at, i.resolved_at)}
          </div>

          {i.status === "open" && (
            <button
              onClick={(e) => {
                e.stopPropagation(); // ⛔ prevent opening details
                resolveIncident(i.id);
              }}
              style={{
                marginTop: 8,
                background: "#d32f2f",
                color: "#fff",
                border: "none",
                padding: "6px 10px",
                borderRadius: 4,
                cursor: "pointer",
              }}
            >
              Resolve Incident
            </button>
          )}
        </div>
      ))}

      {/* ✅ INCIDENT TIMELINE / ROOT CAUSE VIEW */}
      <IncidentDetailsPanel
        incidentId={selectedIncident}
        onClose={() => setSelectedIncident(null)}
      />
    </div>
  );
}
