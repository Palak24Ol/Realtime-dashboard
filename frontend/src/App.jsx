import React, { useEffect, useState, useRef } from "react";
import {
  ResponsiveContainer,
  LineChart,
  Line,
  XAxis,
  YAxis,
  Tooltip,
} from "recharts";
import AnomaliesPanel from "./components/AnomaliesPanel";
import AlertsPanel from "./components/AlertsPanel";
import IncidentsPanel from "./components/IncidentsPanel";


/**
 * Frontend App.jsx
 * - Realtime CPU chart via WebSocket
 * - Auto reconnect
 * - Converts ALL timestamps to LOCAL TIME (IST-safe)
 */

export default function App() {
  const [data, setData] = useState([]);
  const [wsStatus, setWsStatus] = useState("disconnected");
  const [lastRaw, setLastRaw] = useState(null);

  const wsRef = useRef(null);
  const reconnectTimer = useRef(null);

  const SERVER_ID = "00000000-0000-0000-0000-000000000001";
  const WS_URL = "ws://127.0.0.1:8000/ws";

  function startWs() {
    if (wsRef.current) {
      try {
        wsRef.current.close();
      } catch {}
      wsRef.current = null;
    }

    const ws = new WebSocket(WS_URL);
    wsRef.current = ws;

    ws.onopen = () => {
      setWsStatus("connected");
      ws.send(JSON.stringify({ subscribe: [SERVER_ID] }));
    };

    ws.onclose = () => {
      setWsStatus("closed");
      if (!reconnectTimer.current) {
        reconnectTimer.current = setTimeout(() => {
          reconnectTimer.current = null;
          startWs();
        }, 1500);
      }
    };

    ws.onerror = () => {
      setWsStatus("error");
    };

    ws.onmessage = (ev) => {
      setLastRaw(ev.data);

      let msg;
      try {
        msg = JSON.parse(ev.data);
      } catch {
        return;
      }

      /* ---------------- METRIC POINT ---------------- */
      if (msg.type === "metric_point" && msg.metric === "cpu_percent") {
        const value = Number(msg.value);
        if (Number.isNaN(value)) return;

        const ts = msg.ts ?? new Date().toISOString();

        // ✅ UTC → LOCAL TIME (IST-safe)
        const localTime = new Date(ts).toLocaleTimeString("en-IN", {
          hour12: true,
        });

        setData((prev) =>
          prev.concat({ ts: localTime, value }).slice(-60)
        );
      }

      /* ---------------- ALERT / ANOMALY ---------------- */
      if (msg.type === "anomaly" || msg.type === "alert") {
        console.info("ALERT FRAME:", msg);
      }
    };
  }

  useEffect(() => {
    startWs();
    return () => {
      if (reconnectTimer.current) clearTimeout(reconnectTimer.current);
      if (wsRef.current) wsRef.current.close();
    };
  }, []);

  /* ---------- UI HELPERS ---------- */

  function injectTestPoint() {
    setData((prev) =>
      prev.concat({
        ts: new Date().toLocaleTimeString("en-IN", { hour12: true }),
        value: Math.round(Math.random() * 100),
      }).slice(-60)
    );
  }

  function showLastRawInConsole() {
    console.log("Last raw WS message:", lastRaw);
    alert("Check browser console");
  }

  return (
    <div style={{ padding: 20 }}>
      <div style={{ display: "flex", justifyContent: "space-between" }}>
        <h2>Realtime Dashboard — CPU (%)</h2>
        <div
          style={{
            color: wsStatus === "connected" ? "green" : "darkred",
            fontSize: 14,
          }}
        >
          WS: {wsStatus}
        </div>
      </div>

      <div style={{ width: "95%", height: 340 }}>
        <ResponsiveContainer>
          <LineChart data={data}>
            <XAxis
              dataKey="ts"
              interval={Math.max(0, Math.floor((data.length || 1) / 6))}
            />
            <YAxis domain={[0, 100]} />
            <Tooltip />
            <Line
              type="monotone"
              dataKey="value"
              stroke="#1976d2"
              strokeWidth={2}
              dot={{ r: 3 }}
              activeDot={{ r: 5 }}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>

      <div style={{ marginTop: 10 }}>
        <div>
          Points: {data.length} &nbsp; Last:{" "}
          {data.length ? JSON.stringify(data[data.length - 1]) : "none"}
        </div>

        <button onClick={injectTestPoint} style={{ marginRight: 8 }}>
          Inject test point
        </button>

        <button onClick={showLastRawInConsole}>
          Show last raw WS message
        </button>
      </div>

     <div style={{ marginTop: 40 }}>
  <AnomaliesPanel serverId={SERVER_ID} limit={10} />
</div>

<div style={{ marginTop: 40 }}>
  <AlertsPanel serverId={SERVER_ID} limit={20} />
</div>

<div style={{ marginTop: 40 }}>
  <IncidentsPanel serverId={SERVER_ID} />
</div>


    </div>
  );
}
