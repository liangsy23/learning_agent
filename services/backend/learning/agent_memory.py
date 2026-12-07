"""Share the account's editable profile across both execution engines.

An explicitly cleared profile remains cleared; old native files or summaries
must not silently restore it. Native episodic memory has a separate scope.
"""
from sqlalchemy import select
from .advice_schema import preferences


def saved_profile(db,owner):
    settings=db.scalar(select(preferences.c.settings).where(preferences.c.owner==owner)) or {}
    if 'memory_mirror' not in settings:
        return None
    return str(settings.get('memory_mirror') or '')[:1200]
