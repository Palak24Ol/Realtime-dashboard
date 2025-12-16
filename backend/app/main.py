import json
import asyncio
import multiprocessing
from datetime import datetime
from typing import Dict, Set
from uuid import UUID

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from .db import init_db, db_execute, db_fetch
from .pubsub import init_redis, publish

app = FastAPI()

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

WS_CONNECTIONS: Dict[str, Set[WebSocket]] = {}
REDIS_FORWARDER_TASK: asyncio.Task | None = None


# -------------------- MODELS --------------------

class MetricIn(BaseModel):
    server_id: UUID
    ts: str
    metrics: dict


# -------------------- STARTUP / SHUTDOWN --------------------

@app.on_event("startup")
async def startup():
    global REDIS_FORWARDER_TASK

    await init_db()
    await init_redis()

    if multiprocessing.current_process().name != "MainProcess":
        return

    if REDIS_FORWARDER_TASK is None or REDIS_FORWARDER_TASK.done():
        REDIS_FORWARDER_TASK = asyncio.create_task(start_redis_forwarder())
        print("startup: created REDIS_FORWARDER_TASK")


@app.on_event("shutdown")
async def shutdown():
    global REDIS_FORWARDER_TASK
    if REDIS_FORWARDER_TASK:
        REDIS_FORWARDER_TASK.cancel()


# -------------------- METRICS INGESTION --------------------

@app.post("/api/v1/metrics")
async def ingest(payload: MetricIn):
    try:
        dt = datetime.fromisoformat(payload.ts.replace("Z", "+00:00"))
    except Exception:
        dt = datetime.utcnow()

    for metric, value in payload.metrics.items():
        try:
            value = float(value)
        except Exception:
            continue

        await db_execute(
            """
            INSERT INTO metrics (server_id, metric, value, ts)
            VALUES ($1, $2, $3, $4)
            ON CONFLICT (server_id, metric, ts) DO NOTHING
            """,
            payload.server_id,
            metric,
            value,
            dt,
        )

        await publish(
            f"metrics:{payload.server_id}",
            {
                "type": "metric_point",
                "server_id": str(payload.server_id),
                "metric": metric,
                "value": value,
                "ts": payload.ts,
            },
        )

    return {"ok": True}


# -------------------- ANOMALIES --------------------

@app.get("/api/v1/anomalies")
async def get_anomalies(
    server_id: str = Query(...),
    limit: int = Query(50),
):
    rows = await db_fetch(
        """
        SELECT created_at, server_id, metric, score, details
        FROM anomalies
        WHERE server_id = $1
        ORDER BY created_at DESC
        LIMIT $2
        """,
        server_id,
        limit,
    )

    return {
        "anomalies": [
            {
                "created_at": str(r["created_at"]),
                "server_id": r["server_id"],
                "metric": r["metric"],
                "score": float(r["score"]),
                "details": r["details"],
            }
            for r in rows
        ]
    }


# -------------------- ALERTS --------------------

@app.get("/api/v1/alerts")
async def list_alerts(
    server_id: str | None = None,
    status: str | None = None,
    limit: int = 50,
):
    q = """
    SELECT id, server_id, metric, severity, message, status, created_at
    FROM alerts
    WHERE 1=1
    """
    args = []

    if server_id:
        q += f" AND server_id = ${len(args)+1}"
        args.append(server_id)

    if status:
        q += f" AND status = ${len(args)+1}"
        args.append(status.upper())

    q += " ORDER BY created_at DESC LIMIT $%d" % (len(args) + 1)
    args.append(limit)

    rows = await db_fetch(q, *args)

    return {
        "alerts": [
            {
                "id": r["id"],
                "server_id": r["server_id"],
                "metric": r["metric"],
                "severity": r["severity"],
                "message": r["message"],
                "status": r["status"],
                "created_at": r["created_at"].isoformat(),
            }
            for r in rows
        ]
    }


@app.post("/api/v1/alerts/{alert_id}/ack")
async def ack_alert(alert_id: str):
    await db_execute(
        "UPDATE alerts SET status = 'ACKED' WHERE id = $1",
        alert_id,
    )
    return {"ok": True, "status": "ACKED"}


# -------------------- INCIDENT AUTO-RESOLUTION --------------------



@app.post("/api/v1/alerts/{alert_id}/resolve")
async def resolve_alert(alert_id: str):
    rows = await db_fetch(
        """
        SELECT incident_id
        FROM alerts
        WHERE id = $1
        """,
        alert_id,
    )

    if not rows:
        return {"ok": False, "error": "Alert not found"}

    incident_id = rows[0]["incident_id"]

    await db_execute(
        """
        UPDATE alerts
        SET status = 'RESOLVED'
        WHERE id = $1
        """,
        alert_id,
    )

    if incident_id:
        await maybe_resolve_incident(incident_id)

    return {"ok": True, "status": "RESOLVED"}


async def maybe_resolve_incident(incident_id: str):
    rows = await db_fetch(
        """
        SELECT 1
        FROM alerts
        WHERE incident_id = $1
          AND status <> 'RESOLVED'
        LIMIT 1
        """,
        incident_id,
    )

    if not rows:
        await db_execute(
            """
            UPDATE incidents
            SET status = 'resolved',
                resolved_at = now()
            WHERE id = $1
            """,
            incident_id,
        )
# -------------------- INCIDENTS --------------------

@app.get("/api/v1/incidents")
async def list_incidents(
    server_id: str | None = None,
    status: str | None = None,
):
    q = """
    SELECT
      i.id,
      i.server_id,
      i.primary_metric,
      i.severity,
      i.status,
      i.started_at,
      i.resolved_at,
      COUNT(a.id) AS alert_count,
      COUNT(*) FILTER (WHERE a.status <> 'RESOLVED') AS open_alerts
    FROM incidents i
    LEFT JOIN alerts a ON a.incident_id = i.id
    WHERE 1=1
    """
    args = []

    if server_id:
        q += f" AND i.server_id = ${len(args)+1}"
        args.append(server_id)

    if status:
        q += f" AND i.status = ${len(args)+1}"
        args.append(status)

    q += " GROUP BY i.id ORDER BY i.started_at DESC"

    rows = await db_fetch(q, *args)

    return {
        "incidents": [
            {
                "id": r["id"],
                "server_id": r["server_id"],
                "primary_metric": r["primary_metric"],
                "severity": r["severity"],
                "status": r["status"],
                "started_at": r["started_at"].isoformat(),
                "resolved_at": r["resolved_at"].isoformat() if r["resolved_at"] else None,
                "alert_count": r["alert_count"],
                "open_alerts": r["open_alerts"],
            }
            for r in rows
        ]
    }
@app.get("/api/v1/incidents/{incident_id}")
async def get_incident(incident_id: str):
    incident = await db_fetch(
        """
        SELECT
          id, server_id, primary_metric, severity,
          status, started_at, resolved_at
        FROM incidents
        WHERE id = $1
        """,
        incident_id,
    )

    if not incident:
        return {"error": "Incident not found"}

    alerts = await db_fetch(
        """
        SELECT id, metric, severity, message, status, created_at
        FROM alerts
        WHERE incident_id = $1
        ORDER BY created_at ASC
        """,
        incident_id,
    )

    i = incident[0]

    return {
        "incident": {
            "id": i["id"],
            "server_id": i["server_id"],
            "primary_metric": i["primary_metric"],
            "severity": i["severity"],
            "status": i["status"],
            "started_at": i["started_at"].isoformat(),
            "resolved_at": i["resolved_at"].isoformat() if i["resolved_at"] else None,
            "alerts": [
                {
                    "id": a["id"],
                    "metric": a["metric"],
                    "severity": a["severity"],
                    "message": a["message"],
                    "status": a["status"],
                    "created_at": a["created_at"].isoformat(),
                }
                for a in alerts
            ],
        }
    }
@app.post("/api/v1/incidents/{incident_id}/resolve")
async def resolve_incident(incident_id: str):
    # 1️⃣ Resolve all alerts
    await db_execute(
        """
        UPDATE alerts
        SET status = 'RESOLVED'
        WHERE incident_id = $1
        """,
        incident_id,
    )

    # 2️⃣ Resolve incident
    await db_execute(
        """
        UPDATE incidents
        SET status = 'resolved',
            resolved_at = now()
        WHERE id = $1
        """,
        incident_id,
    )

    return {"ok": True, "status": "resolved"}


 


# -------------------- WEBSOCKET --------------------

@app.websocket("/ws")
async def websocket_endpoint(ws: WebSocket):
    await ws.accept()
    server_ids = set()

    try:
        msg = await ws.receive_json()
        server_ids = set(msg.get("subscribe", []))

        for sid in server_ids:
            WS_CONNECTIONS.setdefault(sid, set()).add(ws)

        while True:
            await ws.receive_text()

    except WebSocketDisconnect:
        pass
    finally:
        for sid in server_ids:
            WS_CONNECTIONS.get(sid, set()).discard(ws)


# -------------------- REDIS → WS FORWARDER --------------------

async def start_redis_forwarder():
    redis = await init_redis()

    async with redis.pubsub() as ps:
        await ps.psubscribe("metrics:*", "alerts:*")
        print("redis forwarder subscribed")

        async for msg in ps.listen():
            if msg["type"] not in ("message", "pmessage"):
                continue

            try:
                payload = json.loads(msg["data"])
            except Exception:
                continue

            sid = payload.get("server_id")
            if not sid:
                continue

            for ws in list(WS_CONNECTIONS.get(sid, [])):
                try:
                    await ws.send_json(payload)
                except Exception:
                    WS_CONNECTIONS[sid].discard(ws)
