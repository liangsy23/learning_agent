from datetime import datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator
from sqlalchemy import func, select, update

from .advice_schema import deliveries, jobs, outbox, preferences
from .db import User


class Settings(BaseModel):
    preview: bool = True
    review: bool = True
    android: bool = True
    timezone: str = "Asia/Shanghai"
    quiet_from: int = Field(default=22, ge=0, le=23)
    quiet_to: int = Field(default=8, ge=0, le=23)
    daily_limit: int = Field(default=2, ge=1, le=10)
    rest_until: int = Field(default=0, ge=0)

    @field_validator("timezone")
    @classmethod
    def zone(cls, v):
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("未知时区") from exc
        return v


def settings(db, owner):
    data = db.scalar(select(preferences.c.settings).where(preferences.c.owner == owner))
    return Settings.model_validate(data or {})


def lock_owner(db, owner):
    db.execute(select(User.id).where(User.id == owner).with_for_update())


def quiet_until(p, now):
    now = max(now, p.rest_until)
    zone = ZoneInfo(p.timezone)
    local = datetime.fromtimestamp(now, zone)
    start, end = p.quiet_from, p.quiet_to
    quiet = (
        start <= local.hour < end
        if start <= end
        else local.hour >= start or local.hour < end
    )
    if not quiet:
        return now
    finish = local.replace(hour=end, minute=0, second=0, microsecond=0)
    if finish <= local:
        finish += timedelta(days=1)
    return int(finish.timestamp())


def invalidate(db, lesson_id):
    affected = select(jobs.c.id).where(jobs.c.lesson_id == lesson_id)
    db.execute(
        update(outbox)
        .where(
            (outbox.c.job_id.in_(affected)) | (outbox.c.source_lesson == lesson_id),
            outbox.c.state.in_(["scheduled", "published"]),
        )
        .values(state="cancelled")
    )
    db.execute(
        update(jobs)
        .where(
            jobs.c.lesson_id == lesson_id,
            jobs.c.state.in_(["waiting", "running", "skipped"]),
        )
        .values(state="cancelled", reason="课次已变更", lease=None)
    )


def recent_opportunities(db, owner, since):
    # Inline offers and scheduled advice share the student's budget.
    from .experiment_schema import opportunities
    return [stamp // 1000 for stamp in db.scalars(select(opportunities.c.offered_at).where(
        opportunities.c.owner == owner, opportunities.c.offered_at >= since * 1000))]


def delivery_time(db, owner, p, now):
    zone = ZoneInfo(p.timezone)
    midnight = datetime.fromtimestamp(now, zone).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    count = db.scalar(
        select(func.count())
        .select_from(deliveries)
        .where(
            deliveries.c.owner == owner,
            deliveries.c.published >= int(midnight.timestamp()),
        )
    )
    count += len(recent_opportunities(db, owner, int(midnight.timestamp())))
    next_day = int((midnight + timedelta(days=1)).timestamp())
    return quiet_until(p, next_day if count >= p.daily_limit else now)
