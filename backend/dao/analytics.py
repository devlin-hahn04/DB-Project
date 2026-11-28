"""Pydantic schemas and SQL data access for analytics (Issue #45)."""

from datetime import date

from pydantic import BaseModel, Field
from psycopg2.extras import RealDictCursor

from backend.config.dbconfig import get_db_connection


# ---------------------------------------------------------
# Pydantic schemas
# ---------------------------------------------------------

class DailyPingCountResponse(BaseModel):
    date: date
    count: int = Field(ge=0)


class DailyPingCountListResponse(BaseModel):
    items: list[DailyPingCountResponse]
    count: int = Field(ge=0)


# ---------------------------------------------------------
# Analytics DAO
# ---------------------------------------------------------

class AnalyticsDAO:
    """Data Access Object for vehicle tracking analytics."""

    def get_daily_ping_counts(self) -> list[dict]:
        """Return the total number of location pings per UTC calendar day."""

        query = """
            SELECT
                ts::date AS date,
                COUNT(*) AS count
            FROM public.location_ping
            GROUP BY ts::date
            ORDER BY date ASC
        """

        with get_db_connection() as conn:
            with conn.cursor(cursor_factory=RealDictCursor) as cursor:
                cursor.execute(query)
                rows = cursor.fetchall()

        return [dict(row) for row in rows]