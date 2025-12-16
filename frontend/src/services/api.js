// frontend/src/services/api.js

export async function fetchAnomalies(serverId, limit = 50) {
  const url = `http://localhost:8000/api/v1/anomalies?server_id=${serverId}&limit=${limit}`;

  const res = await fetch(url);

  if (!res.ok) {
    throw new Error("Failed to fetch anomalies");
  }

  return await res.json();
}
