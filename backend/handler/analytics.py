"""Business logic and HTTP responses for analytics (Issue #45)."""

import logging

from fastapi import HTTPException

from backend.dao.analytics import AnalyticsDAO


logger = logging.getLogger(__name__)


class AnalyticsHandler:
    """Handles vehicle tracking analytics requests."""

    def __init__(self):
        self.dao = AnalyticsDAO()

    def get_daily_ping_counts(self):
        """Return daily vehicle ping counts in chronological order."""

        try:
            items = self.dao.get_daily_ping_counts()

            return {
                "items": items,
                "count": len(items)
            }

        except Exception as error:
            logger.exception("Failed to retrieve daily ping counts")

            raise HTTPException(
                status_code=500,
                detail="Internal server error"
            ) from error