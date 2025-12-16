import React, { useEffect, useState } from "react";

const API_BASE = "http://localhost:8000";

export default function IncidentDetailsPanel({ incidentId, onClose }) {
  const [incident, setIncident] = useState(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    if (!incidentId) return;

    setLoading(true);
    fetch(`${API_BASE}/api/v1/incidents/${incidentId}`)
      .then((r) => r.json())
      .then((data) => setIncident(data.incident))
      .finally(() => setLoading(false));
  }, [incidentId]);

  async function resolveIncident() {
    await fetch(
      `${API_BASE}/api/v1/incidents/${incidentId}/resolve`,
      { method: "POST" }
    );
    onClose();
  }

  if (!incidentId) return null;
  if (loading) return <div>Loading incident...</div>;
  if (!incident) return <div>Incident not found</div>;

  return (
    <div style={{
      marginTop: 24,
      padding: 16,
      border: "2px solid #333",
      borderRadius: 8,
      background: "#fafafa"
    }}>
      <div style={{ display: "flex", justifyContent: "space-between" }}>
        <h3>
          Incident — {incident.primary_metric} ({incident.severity})
        </h3>
        <button onClick={onClose}>Close</button>
      </div>

      <div style={{ fontSize: 13, color: "#555" }}>
        Status: <b>{incident.status}</b><br />
        Started: {new Date(incident.started_at).toLocaleString()}<br />
        {incident.resolved_at && (
          <>Resolved: {new Date(incident.resolved_at).toLocaleString()}</>
        )}
      </div>

      <h4 style={{ marginTop: 16 }}>Alert Timeline</h4>

      {incident.alerts.map((a) => (
        <div
          key={a.id}
          style={{
            padding: "8px 0",
            borderBottom: "1px solid #ddd"
          }}
        >
          <div style={{ fontWeight: 600 }}>
            {a.metric} — {a.severity}
          </div>
          <div style={{ fontSize: 12, color: "#666" }}>
            {new Date(a.created_at).toLocaleString()}
          </div>
          <div style={{ fontSize: 13 }}>{a.message}</div>
          <div style={{ fontSize: 12 }}>
            Status: <b>{a.status}</b>
          </div>
        </div>
      ))}

      {incident.status !== "resolved" && (
        <button
          onClick={resolveIncident}
          style={{
            marginTop: 16,
            background: "#d32f2f",
            color: "#fff",
            border: "none",
            padding: "8px 12px",
            borderRadius: 4
          }}
        >
          Resolve Incident
        </button>
      )}
    </div>
  );
}
