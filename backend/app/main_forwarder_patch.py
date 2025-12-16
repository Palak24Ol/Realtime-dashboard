# --- safe redis forwarder / startup/shutdown handlers added by assistant ---
import asyncio

# keep a reference to the forwarder task so reloads don't create duplicates
REDIS_FORWARDER_TASK = None

@app.on_event("startup")
async def startup():
    global REDIS_FORWARDER_TASK
    await init_db()
    await init_redis()

    # create forwarder task only if not already running or already finished
    if REDIS_FORWARDER_TASK is None or REDIS_FORWARDER_TASK.done():
        REDIS_FORWARDER_TASK = asyncio.create_task(start_redis_forwarder())

@app.on_event("shutdown")
async def shutdown():
    global REDIS_FORWARDER_TASK
    # cancel the forwarder task gracefully on shutdown
    if REDIS_FORWARDER_TASK and not REDIS_FORWARDER_TASK.done():
        REDIS_FORWARDER_TASK.cancel()
        try:
            await REDIS_FORWARDER_TASK
        except asyncio.CancelledError:
            pass

async def start_redis_forwarder():
    """
    Robust Redis pubsub forwarder:
    - creates a pubsub client with async context manager
    - subscribes to metrics:* and alerts:*
    - handles cancellation and exceptions cleanly
    """
    r = await init_redis()  # ensure client is ready
    try:
        async with r.pubsub() as ps:
            # subscribe to both metrics and alerts by pattern
            await ps.psubscribe("metrics:*", "alerts:*")
            print("redis forwarder subscribed to metrics:* and alerts:*")
            async for message in ps.listen():
                if not message:
                    await asyncio.sleep(0.001)
                    continue

                mtype = message.get("type")
                if mtype not in ("message", "pmessage"):
                    continue

                data = message.get("data")
                if isinstance(data, str):
                    try:
                        payload = json.loads(data)
                    except Exception:
                        continue
                else:
                    payload = data

                sid = payload.get("server_id")
                if not sid:
                    continue

                conns = WS_CONNECTIONS.get(sid, set())
                dead = []

                for ws in list(conns):
                    try:
                        await ws.send_json(payload)
                    except Exception:
                        dead.append(ws)

                for ws in dead:
                    conns.discard(ws)

    except asyncio.CancelledError:
        # task was cancelled — exit cleanly
        return
    except Exception as e:
        # log and retry after a short backoff so a transient error doesn't kill the service
        print("redis forwarder error:", e)
        await asyncio.sleep(1)
        # after backoff, restart the forwarder loop by re-calling itself
        await start_redis_forwarder()
# --- end safe forwarder code ---
