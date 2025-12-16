import os
import asyncio
import json
from collections import deque, defaultdict
from datetime import datetime, timedelta
from dotenv import load_dotenv

import asyncpg
import numpy as np
from redis.asyncio import Redis
from sklearn.ensemble import IsolationForest

from collections import deque
from datetime import datetime, timedelta

FLAP_WINDOW_SECONDS = 120
FLAP_THRESHOLD = 2
FLAP_SUPPRESS_SECONDS = 600

# Track alert state changes per (server_id, metric)
alert_state_history = defaultdict(lambda: deque())
flap_suppression_until = {}


load_dotenv()

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgres://postgres:example@postgres:5432/metricsdb",
)
REDIS_URL = os.environ.get("REDIS_URL", "redis://redis:6379/0")

WINDOW_SIZE = int(os.environ.get("ANOMALY_WINDOW", 60))
Z_THRESHOLD = float(os.environ.get("Z_THRESHOLD", 3.0))
ISOFS_MIN_SAMPLES = int(os.environ.get("ISOFS_MIN_SAMPLES", 30))
ISOFS_CONTAMINATION = float(os.environ.get("ISOFS_CONTAMINATION", 0.05))
SUPPRESSION_SECONDS = int(os.environ.get("SUPPRESSION_SECONDS", 5))
ALERT_COOLDOWN_SECONDS = int(os.environ.get("ALERT_COOLDOWN_SECONDS", 5))


buffers = defaultdict(lambda: defaultdict(lambda: deque(maxlen=WINDOW_SIZE)))
last_alert_time = {}
last_alert_emitted = {}




# ------------------------------------------------------------
# DB WRITERS
# ------------------------------------------------------------

async def write_anomaly(pool, server_id, metric, score, window_start, window_end, details):
    async with pool.acquire() as conn:
        await conn.execute(
            """
            INSERT INTO anomalies (server_id, metric, score, window_start, window_end, details)
            VALUES ($1,$2,$3,$4,$5,$6)
            """,
            server_id,
            metric,
            score,
            window_start,
            window_end,
            json.dumps(details),
        )


async def write_alert(pool, server_id, metric, severity, message):
    """
    Creates alert.
    If severity == HIGH → create or attach to an OPEN incident.
    """
    async with pool.acquire() as conn:
        # 1️⃣ Insert alert
        row = await conn.fetchrow(
            """
            INSERT INTO alerts (server_id, metric, severity, message)
            VALUES ($1,$2,$3,$4)
            RETURNING id
            """,
            server_id,
            metric,
            severity,
            message,
        )
        alert_id = row["id"]

        # 2️⃣ Incident logic ONLY for HIGH
        if severity == "HIGH":
            incident = await conn.fetchrow(
                """
                SELECT id
                FROM incidents
                WHERE server_id = $1
                  AND primary_metric = $2
                  AND status = 'open'
                ORDER BY started_at DESC
                LIMIT 1
                """,
                server_id,
                metric,
            )

            if incident:
                incident_id = incident["id"]
            else:
                incident_id = (
                    await conn.fetchrow(
                        """
                        INSERT INTO incidents (
                            server_id,
                            primary_metric,
                            severity,
                            status,
                            started_at
                        )
                        VALUES ($1,$2,$3,'open', now())
                        RETURNING id
                        """,
                        server_id,
                        metric,
                        severity,
                    )
                )["id"]

            await conn.execute(
                "UPDATE alerts SET incident_id = $1 WHERE id = $2",
                incident_id,
                alert_id,
            )

        return alert_id


# ------------------------------------------------------------
# HELPERS
# ------------------------------------------------------------

def compute_z_score(arr: np.ndarray) -> float:
    if len(arr) < 2:
        return 0.0
    mu = arr.mean()
    sigma = arr.std()
    if sigma == 0:
        return 0.0
    return (arr[-1] - mu) / sigma


def classify_severity(method: str, score: float) -> str:
    if method == "z_score":
        if score >= 3:
            return "HIGH"
        elif score >= 2:
            return "MEDIUM"
        else:
            return "LOW"

    if method == "isolation_forest":
        if score >= 0.05:
            return "HIGH"
        elif score >= 0.02:
            return "MEDIUM"
        else:
            return "LOW"

    return "LOW"


# ------------------------------------------------------------
# CORE HANDLER
# ------------------------------------------------------------

async def handle_metric(pool, redis, payload):
    server_id = payload["server_id"]
    metric = payload["metric"]
    value = float(payload["value"])

    key = (server_id, metric)
    now = datetime.utcnow()

    # 🚫 Suppress if flapping cooldown active
    if key in flap_suppression_until and now < flap_suppression_until[key]:
        return

    # 🚫 Cooldown duplicate alerts
    last_time = last_alert_emitted.get(key)
    if last_time and (now - last_time).total_seconds() < ALERT_COOLDOWN_SECONDS:
        return

    buf = buffers[server_id][metric]
    buf.append(value)
    values = np.array(buf, dtype=float)

    # ---------------- Z-SCORE ----------------
    z = compute_z_score(values)
    if z >= Z_THRESHOLD:
        severity = classify_severity("z_score", z)
        details = {"method": "z_score", "z": z, "n": len(values)}

        await write_anomaly(
            pool,
            server_id,
            metric,
            z,
            now - timedelta(seconds=WINDOW_SIZE * 5),
            now,
            details,
        )

        await write_alert(
            pool,
            server_id,
            metric,
            severity,
            f"Z-score anomaly detected (z={z:.2f})",
        )

        # ✅ RECORD TRANSITION
        alert_state_history[key].append(now)

        # 🔥 CHECK FLAPPING
        if is_flapping(server_id, metric):
            async with pool.acquire() as conn:
                await conn.execute(
                    """
                    UPDATE incidents
                    SET status = 'flapping'
                    WHERE server_id = $1
                      AND primary_metric = $2
                      AND status = 'open'
                    """,
                    server_id,
                    metric,
                )
            return

        last_alert_emitted[key] = now

        await redis.publish(
            f"alerts:{server_id}",
            json.dumps({
                "type": "alert",
                "server_id": server_id,
                "metric": metric,
                "severity": severity,
                "details": details,
            }),
        )
        return

    # ---------------- ISOLATION FOREST ----------------
    if len(values) >= ISOFS_MIN_SAMPLES:
        X = values.reshape(-1, 1)
        clf = IsolationForest(
            contamination=ISOFS_CONTAMINATION,
            random_state=42,
        )
        clf.fit(X)

        if clf.predict(X)[-1] == -1:
            score = float(-clf.decision_function(X[-1].reshape(1, -1))[0])
            severity = classify_severity("isolation_forest", score)
            details = {"method": "isolation_forest", "score": score, "n": len(values)}

            await write_anomaly(
                pool,
                server_id,
                metric,
                score,
                now - timedelta(seconds=WINDOW_SIZE * 5),
                now,
                details,
            )

            await write_alert(
                pool,
                server_id,
                metric,
                severity,
                f"IsolationForest anomaly detected (score={score:.4f})",
            )

            # ✅ RECORD TRANSITION
            alert_state_history[key].append(now)

            # 🔥 CHECK FLAPPING
            if is_flapping(server_id, metric):
                async with pool.acquire() as conn:
                    await conn.execute(
                        """
                        UPDATE incidents
                        SET status = 'flapping'
                        WHERE server_id = $1
                          AND primary_metric = $2
                          AND status = 'open'
                        """,
                        server_id,
                        metric,
                    )
                return

            last_alert_emitted[key] = now

            await redis.publish(
                f"alerts:{server_id}",
                json.dumps({
                    "type": "alert",
                    "server_id": server_id,
                    "metric": metric,
                    "severity": severity,
                    "details": details,
                }),
            )

#--------------Flapping Detection helper---------
def is_flapping(server_id, metric):
    key = (server_id, metric)
    now = datetime.utcnow()

    history = alert_state_history[key]

    # Keep only recent transitions
    while history and (now - history[0]) > timedelta(seconds=FLAP_WINDOW_SECONDS):
        history.popleft()

    if len(history) >= FLAP_THRESHOLD:
        flap_suppression_until[key] = now + timedelta(seconds=FLAP_SUPPRESS_SECONDS)
        history.clear()
        return True

    return False


# ------------------------------------------------------------
# STARTUP
# ------------------------------------------------------------

async def main():
    pool = await asyncpg.create_pool(DATABASE_URL)
    redis = Redis.from_url(REDIS_URL, decode_responses=True)

    pubsub = redis.pubsub()
    await pubsub.psubscribe("metrics:*")
    print("Anomaly service listening on metrics:*")

    async for msg in pubsub.listen():
        if msg["type"] not in ("message", "pmessage"):
            continue

        payload = json.loads(msg["data"])
        if payload.get("type") == "metric_point":
            asyncio.create_task(handle_metric(pool, redis, payload))


if __name__ == "__main__":
    asyncio.run(main())
