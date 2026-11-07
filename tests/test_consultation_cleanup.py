from datetime import datetime, timezone
from unittest.mock import AsyncMock

import pytest

from app.repositories.application_repository import ApplicationRepository
from app.services.application_service import ApplicationService


@pytest.mark.asyncio
async def test_cleanup_delegates_to_repository_with_fixed_now() -> None:
    now = datetime(2026, 11, 10, 12, tzinfo=timezone.utc)
    session = AsyncMock()
    repository = AsyncMock(spec=ApplicationRepository)
    repository.delete_expired_consultations.return_value = 3
    service = ApplicationService(repository)

    deleted = await service.cleanup_expired_consultations(session, now)

    assert deleted == 3
    repository.delete_expired_consultations.assert_awaited_once_with(session, now)


def test_repository_cleanup_uses_twenty_five_hour_cutoff_and_advisory_lock() -> None:
    from pathlib import Path

    source = (
        Path(__file__).resolve().parents[1] / "app" / "repositories" / "application_repository.py"
    ).read_text(encoding="utf-8")

    assert "pg_try_advisory_xact_lock(hashtext('rado-ai-consultation-cleanup'))" in source
    assert "interval '1 hour'" in source
    assert "interval '24 hours'" in source
    assert "Application.consultation_status == \"confirmed\"" in source
