from datetime import datetime, timezone
from typing import Annotated

from pydantic import AfterValidator


def _as_utc(d: datetime | None) -> datetime | None:
    """Zonasiz (naive) vaqt bazadan UTC deb olinadi; API har doim aniq zona bilan qaytaradi."""
    return d if d is None or d.tzinfo else d.replace(tzinfo=timezone.utc)


UtcDt = Annotated[datetime, AfterValidator(_as_utc)]
