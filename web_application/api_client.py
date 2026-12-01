"""Reusable HTTP client for communication with the FastAPI REST API."""

import requests

from config import API_BASE_URL, API_TIMEOUT_SECONDS


class APIError(Exception):
    """Represents an error returned by the REST API."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class APIClient:
    """Centralized HTTP client used by the Streamlit application."""

    def __init__(self, token: str | None = None):
        self.base_url = API_BASE_URL
        self.timeout = API_TIMEOUT_SECONDS
        self.token = token

    def _request(
        self,
        method: str,
        endpoint: str,
        params: dict | None = None,
        json: dict | None = None,
    ):
        """Send an HTTP request and handle the API response."""

        url = f"{self.base_url}/{endpoint.lstrip('/')}"

        headers = {
            "Accept": "application/json",
        }

        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"

        try:
            response = requests.request(
                method=method,
                url=url,
                params=params,
                json=json,
                headers=headers,
                timeout=self.timeout,
            )

        except requests.exceptions.Timeout as error:
            raise APIError(
                "The API request timed out. Please try again."
            ) from error

        except requests.exceptions.ConnectionError as error:
            raise APIError(
                "Could not connect to the REST API."
            ) from error

        except requests.exceptions.RequestException as error:
            raise APIError(
                "An error occurred while communicating with the REST API."
            ) from error

        if not response.ok:
            try:
                detail = response.json().get(
                    "detail",
                    "The API request failed.",
                )
            except (ValueError, AttributeError):
                detail = "The API request failed."

            if isinstance(detail, list):
                detail = "; ".join(
                    item.get("msg", str(item))
                    if isinstance(item, dict)
                    else str(item)
                    for item in detail
                )

            if not isinstance(detail, str):
                detail = str(detail)

            raise APIError(detail, response.status_code)

        if response.status_code == 204 or not response.content:
            return None

        try:
            return response.json()

        except ValueError as error:
            raise APIError(
                "The REST API returned an invalid JSON response.",
                response.status_code,
            ) from error

    def get(self, endpoint: str, params: dict | None = None):
        """Retrieve data from the REST API."""

        return self._request(
            "GET",
            endpoint,
            params=params,
        )

    def post(self, endpoint: str, data: dict | None = None):
        """Create a resource through the REST API."""

        return self._request(
            "POST",
            endpoint,
            json=data,
        )

    def put(self, endpoint: str, data: dict | None = None):
        """Update a resource through the REST API."""

        return self._request(
            "PUT",
            endpoint,
            json=data,
        )

    def delete(self, endpoint: str):
        """Delete a resource through the REST API."""

        return self._request(
            "DELETE",
            endpoint,
        )

    def register(self, email: str, password: str):
        """Register a new application user."""

        return self.post(
            "/api/v1/auth/register",
            {
                "email": email,
                "password": password,
            },
        )

    def login(self, email: str, password: str):
        """Authenticate a user and retrieve an access token."""

        return self.post(
            "/api/v1/auth/login",
            {
                "email": email,
                "password": password,
            },
        )

    def get_current_user(self):
        """Retrieve information about the authenticated user."""

        return self.get("/api/v1/auth/me")

    def get_parking_areas_geojson(
        self,
        bbox: str | None = None,
        limit: int = 1000,
        offset: int = 0,
    ):
        """Retrieve parking areas as a GeoJSON FeatureCollection."""

        params = {
            "limit": limit,
            "offset": offset,
        }

        if bbox:
            params["bbox"] = bbox

        return self.get(
            "/api/v1/parking-areas/geojson",
            params=params,
        )

    def get_road_segments_geojson(
        self,
        bbox: str | None = None,
        limit: int = 15000,
        offset: int = 0,
    ):
        """Retrieve road segments as a GeoJSON FeatureCollection."""

        params = {
            "limit": limit,
            "offset": offset,
        }

        if bbox:
            params["bbox"] = bbox

        return self.get(
            "/api/v1/road-segments/geojson",
            params=params,
        )

    def get_latest_pings_geojson(
        self,
        bbox: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ):
        """Retrieve the latest ping of every vehicle as GeoJSON."""

        params = {
            "limit": limit,
            "offset": offset,
        }

        if bbox:
            params["bbox"] = bbox

        return self.get(
            "/api/v1/location-pings/latest",
            params=params,
        )

    def get_vehicles(self, limit: int = 100, offset: int = 0):
        """Retrieve a page of vehicles."""

        return self.get(
            "/api/v1/vehicles",
            params={
                "limit": limit,
                "offset": offset,
            },
        )

    def get_vehicle_trips(
        self,
        vehicle_id: int,
        limit: int = 100,
        offset: int = 0,
    ):
        """Retrieve a page of trips for a vehicle."""

        return self.get(
            f"/api/v1/vehicles/{vehicle_id}/trips",
            params={
                "limit": limit,
                "offset": offset,
            },
        )


    def get_vehicle_pings(
        self,
        vehicle_id: int,
        from_ts: str,
        to_ts: str,
        limit: int = 1000,
        offset: int = 0,
    ):
        """Retrieve a vehicle's GPS pings for a time interval."""

        return self.get(
            f"/api/v1/vehicles/{vehicle_id}/pings",
            params={
                "from_ts": from_ts,
                "to_ts": to_ts,
                "limit": limit,
                "offset": offset,
            },
        )


    def get_vehicle_breadcrumb(
        self,
        vehicle_id: int,
        from_ts: str,
        to_ts: str,
        limit: int = 1000,
        offset: int = 0,
    ):
        """Retrieve a vehicle's GPS history for a time interval."""

        return self.get(
            f"/api/v1/vehicles/{vehicle_id}/breadcrumb",
            params={
                "from_ts": from_ts,
                "to_ts": to_ts,
                "limit": limit,
                "offset": offset,
            },
        )

    def get_daily_ping_counts(self):
        """Retrieve aggregated daily location ping counts."""

        return self.get(
            "/api/v1/analytics/daily-ping-counts"
        )