import secrets

from redis.asyncio import Redis
from redis.exceptions import RedisError


class RateLimitExceeded(Exception):
    """Raised when a caller exceeds a configured request limit."""


class RateLimiter:
    def __init__(self, redis: Redis) -> None:
        self._redis = redis

    async def check(self, bucket: str, identity: str, *, limit: int, window_seconds: int) -> None:
        key = f"rate:{bucket}:{identity}"
        try:
            async with self._redis.pipeline(transaction=True) as pipeline:
                pipeline.incr(key)
                pipeline.expire(key, window_seconds, nx=True)
                count, _ = await pipeline.execute()
        except RedisError:
            # Fail closed: requests are not accepted when spam protection is unavailable.
            raise
        if count > limit:
            raise RateLimitExceeded


def request_identity(client_host: str | None) -> str:
    # Do not trust forwarded headers unless a trusted proxy chain is configured.
    return client_host or secrets.token_hex(16)
