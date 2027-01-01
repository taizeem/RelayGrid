"""PostgreSQL-specific analytics aggregation regression tests."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import case, func, select

from app.db.models import DeliveryAttempt, Event
from app.receiver.console_api import _p95_duration

pytestmark = pytest.mark.postgres


def test_analytics_p95_uses_postgres_continuous_percentile(postgres):
    now = datetime.now(timezone.utc)
    durations = [100, 200, 300, 400]

    with postgres() as db:
        event = Event(
            event_type="analytics.p95",
            payload={},
            created_at=now,
        )
        db.add(event)
        db.flush()

        db.add_all(
            [
                DeliveryAttempt(
                    event_id=event.id,
                    attempt_number=number,
                    status="delivered",
                    started_at=now,
                    duration_ms=duration_ms,
                )
                for number, duration_ms in enumerate(durations, start=1)
            ]
        )
        db.commit()

        in_window = (
            DeliveryAttempt.started_at >= now - timedelta(seconds=1),
            DeliveryAttempt.started_at < now + timedelta(seconds=1),
        )
        duration = case(
            (DeliveryAttempt.duration_ms < 0, 0),
            else_=DeliveryAttempt.duration_ms,
        )
        total = db.scalar(select(func.count(duration)).where(*in_window))

        assert total == 4
        # percentile_cont uses rank 0.95 * (4 - 1) = 2.85:
        # interpolate 85% of the way from 300 ms to 400 ms.
        assert _p95_duration(db, duration, in_window, total) == pytest.approx(385.0)
