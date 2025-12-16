import os, json
from redis.asyncio import Redis

REDIS_URL = os.environ.get("REDIS_URL", "redis://localhost:6379/0")

_redis = None

async def init_redis():
    global _redis
    if _redis is None:
        _redis = Redis.from_url(REDIS_URL, decode_responses=True)
    return _redis

async def publish(channel: str, message: dict):
    r = await init_redis()
    await r.publish(channel, json.dumps(message))

async def subscribe_patterns(pattern_list):
    # Create a new client for pubsub
    r = Redis.from_url(REDIS_URL, decode_responses=True)
    ps = r.pubsub()

    # Ensure patterns exist before subscribing
    if len(pattern_list) > 0:
        await ps.psubscribe(*pattern_list)

    return ps
