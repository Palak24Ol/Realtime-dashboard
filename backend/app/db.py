import asyncpg
import os
import asyncio

DATABASE_URL = os.environ["DATABASE_URL"]
_pool = None

async def init_db():
    global _pool

    retries = 10
    delay = 2

    for attempt in range(1, retries + 1):
        try:
            _pool = await asyncpg.create_pool(
                DATABASE_URL,
                min_size=1,
                max_size=5,
            )
            print("DB connected")
            return
        except Exception as e:
            print(f"DB not ready (attempt {attempt}/{retries}): {e}")
            await asyncio.sleep(delay)

    raise RuntimeError("Could not connect to database")

async def db_execute(query, *args):
    async with _pool.acquire() as conn:
        await conn.execute(query, *args)

async def db_fetch(query, *args):
    async with _pool.acquire() as conn:
        return await conn.fetch(query, *args)
from datetime import timedelta, datetime

SEVERITY_RANK = {
    "LOW": 1,
    "MEDIUM": 2,
    "HIGH": 3,
}

INCIDENT_WINDOW_MINUTES = 5


async def get_or_create_incident(conn, server_id, metric, severity):
    now = datetime.utcnow()
    window_start = now - timedelta(minutes=INCIDENT_WINDOW_MINUTES)

    # 1️⃣ Try to find an open incident in time window
    row = await conn.fetchrow(
        """
        SELECT id, severity
        FROM incidents
        WHERE server_id = $1
          AND status = 'open'
          AND started_at >= $2
        ORDER BY started_at DESC
        LIMIT 1
        """,
        server_id,
        window_start,
    )

    if row:
        incident_id = row["id"]

        # 2️⃣ Escalate severity if needed
        old_sev = row["severity"]
        if SEVERITY_RANK.get(severity, 0) > SEVERITY_RANK.get(old_sev, 0):
            await conn.execute(
                "UPDATE incidents SET severity=$1 WHERE id=$2",
                severity,
                incident_id,
            )

        return incident_id

    # 3️⃣ Create new incident
    new = await conn.fetchrow(
        """
        INSERT INTO incidents (server_id, primary_metric, severity, started_at)
        VALUES ($1,$2,$3,$4)
        RETURNING id
        """,
        server_id,
        metric,
        severity,
        now,
    )

    return new["id"]
async def get_or_create_incident(conn, server_id, metric, severity):
    row = await conn.fetchrow(
        """
        SELECT id, severity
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

    if row:
        if row["severity"] != severity:
            await conn.execute(
                "UPDATE incidents SET severity = $1 WHERE id = $2",
                severity,
                row["id"],
            )
        return row["id"]

    new_id = await conn.fetchval(
        """
        INSERT INTO incidents (server_id, primary_metric, severity, started_at)
        VALUES ($1,$2,$3,now())
        RETURNING id
        """,
        server_id,
        metric,
        severity,
    )

    return new_id


async def write_alert(pool, server_id, metric, severity, message):
    async with pool.acquire() as conn:
        async with conn.transaction():
            incident_id = await get_or_create_incident(
                conn,
                server_id=server_id,
                metric=metric,
                severity=severity,
            )

            await conn.execute(
                """
                INSERT INTO alerts (server_id, metric, severity, message, incident_id)
                VALUES ($1,$2,$3,$4,$5)
                """,
                server_id,
                metric,
                severity,
                message,
                incident_id,
            )

