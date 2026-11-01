import asyncio

import pytest
from redis.exceptions import RedisError

from app.services.rate_limit_service import RateLimitExceeded, RateLimiter, request_identity


class FakePipeline:
    def __init__(self, redis: "FakeRedis") -> None:
        self.redis = redis
        self.key = ""
        self.commands = []

    async def __aenter__(self) -> "FakePipeline":
        return self

    async def __aexit__(self, exc_type, exc, traceback) -> None:
        return None

    def incr(self, key: str) -> "FakePipeline":
        self.key = key
        self.commands.append("incr")
        return self

    def expire(self, key: str, seconds: int, nx: bool = False) -> "FakePipeline":
        self.commands.append(("expire", key, seconds, nx))
        return self

    async def execute(self) -> tuple[int, bool]:
        count = self.redis.counts.get(self.key, 0) + 1
        self.redis.counts[self.key] = count
        return count, True


class FakeRedis:
    def __init__(self) -> None:
        self.counts: dict[str, int] = {}

    def pipeline(self, transaction: bool = True) -> FakePipeline:
        assert transaction is True
        return FakePipeline(self)


def test_rate_limiter_allows_up_to_limit_then_blocks() -> None:
    limiter = RateLimiter(FakeRedis())

    async def scenario() -> None:
        await limiter.check("applications", "127.0.0.1", limit=2, window_seconds=3600)
        await limiter.check("applications", "127.0.0.1", limit=2, window_seconds=3600)
        with pytest.raises(RateLimitExceeded):
            await limiter.check("applications", "127.0.0.1", limit=2, window_seconds=3600)

    asyncio.run(scenario())


def test_rate_limiter_propagates_redis_failure() -> None:
    class FailedRedis:
        def pipeline(self, transaction: bool = True):
            raise RedisError("unavailable")

    async def scenario() -> None:
        with pytest.raises(RedisError):
            await RateLimiter(FailedRedis()).check(
                "applications", "127.0.0.1", limit=2, window_seconds=3600
            )

    asyncio.run(scenario())


def test_request_identity_normalizes_ip_and_does_not_parse_forwarded_chain() -> None:
    assert request_identity("127.0.0.1") == "127.0.0.1"
    assert request_identity("2001:0db8::1") == "2001:db8::1"
    forwarded = request_identity("203.0.113.1, 10.0.0.2")
    assert forwarded not in {"203.0.113.1", "10.0.0.2"}
