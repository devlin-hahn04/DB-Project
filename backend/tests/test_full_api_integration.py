
"""Strict Car Tracking REST API integration tests.

Run from the project root:
    $env:CARTRACKING_E2E_ALLOW_WRITES = "cartracking_test"
    python -m unittest discover -s backend/tests -p test_full_api_integration.py -v

Uses only the isolated backend-test on 127.0.0.1:8001.
Creates temporary rows and cleans them up (including auth test users).
Includes Phase III analytics checks against independent PostgreSQL SQL.
Do not run alongside database backup/restore tests.
"""

import json
import os
import subprocess
import unittest
import uuid
from datetime import date
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from urllib.parse import urlencode

ROOT = "http://127.0.0.1:8001"
API = ROOT + "/api/v1"
D = API + "/drivers"
V = API + "/vehicles"
A = API + "/vehicle-assignments"
P = API + "/location-pings"
PA = API + "/parking-areas"
T = API + "/trips"
RS = API + "/road-segments"
AUTH = API + "/auth"
ANALYTICS = API + "/analytics"
DAILY_PING_COUNTS = ANALYTICS + "/daily-ping-counts"
MISSING = 999999999
START = "2032-05-20T12:00:00Z"
END = "2032-05-20T13:00:00Z"

EXPECTED = {
    ("/api/v1/drivers", "post"): {
        "201": "Driver was created successfully.",
        "400": "Malformed JSON or invalid payload shape.",
        "409": "license_number already exists.",
        "422": "A required field is null or invalid.",
    },
    ("/api/v1/drivers", "get"): {
        "200": "Driver collection returned successfully.",
        "400": "Invalid query parameter values.",
    },
    ("/api/v1/drivers/{driver_id}", "get"): {
        "200": "Driver returned successfully.",
        "404": "driver_id does not exist.",
    },
    ("/api/v1/drivers/{driver_id}", "put"): {
        "200": "Driver updated successfully.",
        "400": "Malformed JSON or empty update payload.",
        "404": "driver_id does not exist.",
        "409": "Updated license_number conflicts with another driver.",
        "422": "A supplied field is null or invalid.",
    },
    ("/api/v1/drivers/{driver_id}", "delete"): {
        "200": "Driver deleted successfully.",
        "404": "driver_id does not exist.",
        "409": "The driver is referenced by a vehicle assignment.",
    },
    ("/api/v1/vehicles", "post"): {
        "201": "Vehicle was created successfully.",
        "400": "Malformed JSON or invalid payload shape.",
        "404": "Referenced vehicle_type_id or vehicle_status_id does not exist.",
        "409": "plate_number already exists.",
    },
    ("/api/v1/vehicles", "get"): {
        "200": "Vehicle collection returned successfully.",
        "400": "Invalid query parameter values.",
    },
    ("/api/v1/vehicles/{vehicle_id}", "get"): {
        "200": "Vehicle returned successfully.",
        "404": "vehicle_id does not exist.",
    },
    ("/api/v1/vehicles/{vehicle_id}", "put"): {
        "200": "Vehicle updated successfully.",
        "400": "Malformed JSON or empty payload.",
        "404": "vehicle_id or referenced foreign key does not exist.",
        "409": "Updated plate_number conflicts with another vehicle.",
    },
    ("/api/v1/vehicles/{vehicle_id}", "delete"): {
        "200": "Vehicle deleted successfully.",
        "404": "vehicle_id does not exist.",
        
        "409": "Deletion is blocked by business rules /foreign key constraints.",
    },
    ("/api/v1/vehicles/{vehicle_id}/current-location", "get"): {
        "200": "Current location returned.",
        "204": "Vehicle exists but has no recorded pings yet.",
        "400": "vehicle_id is not a positive integer.",
        "404": "vehicle_id does not exist.",
    },
    ("/api/v1/vehicle-assignments", "post"): {
        "201": "Vehicle assignment was created successfully.",
        "400": "Malformed JSON or invalid payload shape.",
        "404": "Referenced vehicle_id or driver_id does not exist.",
        "422": "The assignment time interval is invalid.",
    },
    ("/api/v1/vehicle-assignments", "get"): {
        "200": "Vehicle assignment collection returned successfully.",
        "400": "Invalid query parameter values.",
    },
    ("/api/v1/vehicle-assignments/{assignment_id}", "get"): {
        "200": "Vehicle assignment returned successfully.",
        "404": "assignment_id does not exist.",
    },
    ("/api/v1/vehicle-assignments/{assignment_id}", "put"): {
        "200": "Vehicle assignment updated successfully.",
        "400": "Malformed JSON or empty update payload.",
        "404": "assignment_id or a referenced foreign key does not exist.",
        "422": "The resulting assignment interval is invalid.",
    },
    ("/api/v1/vehicle-assignments/{assignment_id}", "delete"): {
        "200": "Vehicle assignment deleted successfully.",
        "404": "assignment_id does not exist.",
    },
    ("/api/v1/location-pings", "post"): {
        "201": "Location ping created successfully.",
        "400": "Malformed geometry or invalid JSON.",
        "404": "vehicle_id does not exist.",
    },
    ("/api/v1/location-pings", "get"): {
        "200": "Ping collection returned.",
        "400": "Invalid query parameter values.",
    },
    ("/api/v1/location-pings/latest", "get"): {
        "200": "Fleet-wide latest vehicle locations returned successfully.",
        "400": "Invalid query parameter values.",
        "500": "Internal server error.",
    },
    ("/api/v1/location-pings/{ping_id}", "get"): {
        "200": "Ping returned successfully.",
        "404": "ping_id does not exist.",
    },
    ("/api/v1/location-pings/{ping_id}", "put"): {
        "200": "Ping updated successfully.",
        "400": "Malformed JSON or empty patch payload.",
        "404": "ping_id or referenced vehicle_id does not exist.",
    },
    ("/api/v1/location-pings/{ping_id}", "delete"): {
        "200": "Ping deleted.",
        "404": "ping_id does not exist.",
    },
    ("/api/v1/vehicles/{vehicle_id}/pings", "get"): {
        "200": "Vehicle pings returned.",
        "400": "Invalid query parameters.",
        "404": "vehicle_id does not exist.",
    },
    ("/api/v1/vehicles/{vehicle_id}/breadcrumb", "get"): {
        "200": "Vehicle breadcrumb returned successfully.",
        "400": "Invalid query parameters.",
        "404": "vehicle_id does not exist.",
        "409": "Selected GPS history matches multiple trips.",
        "500": "Internal server error.",
    },
    ("/api/v1/analytics/daily-ping-counts", "get"): {
        "200": "Daily vehicle ping counts returned successfully.",
        "500": "Internal server error.",
    },
}


# Trips REST resource: exact documented response contract.
EXPECTED.update({
    ("/api/v1/trips", "post"): {
        "201": "Trip created successfully.",
        "400": "Malformed geometry or invalid JSON.",
        "404": "vehicle_id does not exist.",
    },
    ("/api/v1/trips", "get"): {
        "200": "Trip collection returned.",
        "400": "Invalid query parameter values.",
    },
    ("/api/v1/trips/{trip_id}", "get"): {
        "200": "Trip returned successfully.",
        "404": "trip_id does not exist.",
    },
    ("/api/v1/trips/{trip_id}", "put"): {
        "200": "Trip updated successfully.",
        "400": "Malformed JSON or empty patch payload.",
        "404": "trip_id or referenced vehicle_id does not exist.",
        "422": "Validation failed.",
    },
    ("/api/v1/trips/{trip_id}", "delete"): {
        "200": "Trip deleted.",
        "404": "trip_id does not exist.",
    },
    ("/api/v1/vehicles/{vehicle_id}/trips", "get"): {
        "200": "Vehicle trips returned.",
        "400": "Invalid query parameters.",
        "404": "vehicle_id does not exist.",
    },
})


# Professor's Parking Area rubric (Section 5.3): 10 additional response codes.
EXPECTED.update({
    ("/api/v1/parking-areas", "post"): {
        "201": "Parking area created successfully.",
        "400": "Malformed geometry or invalid JSON.",
    },
    ("/api/v1/parking-areas", "get"): {
        "200": "Parking area collection returned.",
        "400": "Invalid query parameter values.",
    },
    ("/api/v1/parking-areas/geojson", "get"): {
        "200": "GeoJSON FeatureCollection returned successfully.",
        "400": "Invalid query parameter values.",
        "500": "Internal server error.",
    },
    ("/api/v1/parking-areas/{parking_area_id}", "get"): {
        "200": "Parking area returned.",
        "404": "parking_area_id does not exist.",
    },
    ("/api/v1/parking-areas/{parking_area_id}", "put"): {
        "200": "Parking area updated successfully.",
        "400": "Malformed JSON or empty patch payload.",
        "404": "parking_area_id does not exist.",
    },
    ("/api/v1/parking-areas/{parking_area_id}", "delete"): {
        "200": "Parking area deleted.",
        "404": "parking_area_id does not exist.",
    },
})


# Road Segment rubric (Section 5.2): 15 additional response codes.
EXPECTED.update({
    ("/api/v1/road-segments", "post"): {
        "201": "Road segment created successfully.",
        "400": "Malformed geometry or invalid JSON.",
    },
    ("/api/v1/road-segments", "get"): {
        "200": "Road segment collection returned.",
        "400": "Invalid query parameter values.",
    },
    ("/api/v1/road-segments/{road_id}", "get"): {
        "200": "Road segment returned.",
        "404": "road_id does not exist.",
    },
    ("/api/v1/road-segments/{road_id}", "put"): {
        "200": "Road segment updated successfully.",
        "400": "Malformed JSON or empty patch payload.",
        "404": "road_id does not exist.",
    },
    ("/api/v1/road-segments/{road_id}", "delete"): {
        "200": "Road segment deleted.",
        "404": "road_id does not exist.",
    },
    ("/api/v1/road-segments/geojson", "get"): {
        "200": "GeoJSON FeatureCollection returned successfully.",
        "400": "Invalid or inconsistent filter values.",
        "422": "A query parameter fails type or range validation.",
        "500": "The service could not complete the request.",
    },
})


PAGINATION_DEFAULTS = {
    ("/api/v1/drivers", "get"): {"limit": 20, "offset": 0},
    ("/api/v1/vehicles", "get"): {"limit": 20, "offset": 0},
    ("/api/v1/vehicle-assignments", "get"): {"limit": 20, "offset": 0},
    ("/api/v1/parking-areas", "get"): {"limit": 20, "offset": 0},
    ("/api/v1/parking-areas/geojson", "get"): {"limit": 100, "offset": 0},
    ("/api/v1/road-segments", "get"): {"limit": 20, "offset": 0},
    ("/api/v1/road-segments/geojson", "get"): {
        "limit": 15000,
        "offset": 0,
    },
    ("/api/v1/location-pings", "get"): {"limit": 20, "offset": 0},
    ("/api/v1/location-pings/latest", "get"): {"limit": 100, "offset": 0},
    ("/api/v1/vehicles/{vehicle_id}/pings", "get"): {
        "limit": 20,
        "offset": 0,
    },
    ("/api/v1/vehicles/{vehicle_id}/breadcrumb", "get"): {
        "limit": 100,
        "offset": 0,
    },
    ("/api/v1/trips", "get"): {"limit": 20, "offset": 0},
    ("/api/v1/vehicles/{vehicle_id}/trips", "get"): {
        "limit": 20,
        "offset": 0,
    },
}


def http(method, url, body=None, params=None, raw=None, headers=None):
    """Send an HTTP request and return status plus decoded JSON."""
    if params is not None:
        url += "?" + urlencode(params)

    if raw is not None:
        data = raw.encode("utf-8")
    elif body is not None:
        data = json.dumps(body).encode("utf-8")
    else:
        data = None

    request_headers = {"Content-Type": "application/json"} if data is not None else {}
    if headers:
        request_headers.update(headers)

    req = Request(url, data=data, method=method, headers=request_headers)

    try:
        with urlopen(req, timeout=15) as response:
            status = response.status
            payload = response.read()
    except HTTPError as error:
        status = error.code
        payload = error.read()

    return status, json.loads(payload) if payload else None


def point(lon=-65.5, lat=18.4):
    return {"type": "Point", "coordinates": [lon, lat]}


class ProfessorGrader(unittest.TestCase):
    """Strict E2E tests against the isolated cartracking_test database."""

    @classmethod
    def setUpClass(cls):
        if os.environ.get("CARTRACKING_E2E_ALLOW_WRITES") != "cartracking_test":
            raise RuntimeError(
                "Refusing writes: set "
                "CARTRACKING_E2E_ALLOW_WRITES=cartracking_test"
            )

        probe = subprocess.run(
            [
                "docker", "compose", "--profile", "test",
                "exec", "-T", "backend-test",
                "printenv", "DB_NAME",
            ],
            capture_output=True,
            text=True,
            timeout=20,
        )

        if probe.returncode != 0 or probe.stdout.strip() != "cartracking_test":
            raise RuntimeError(
                "Unsafe environment: backend-test is not configured "
                "for cartracking_test."
            )

        status, health = http("GET", API + "/health/database")

        if status != 200 or health.get("database") != "cartracking_test":
            raise RuntimeError(
                "Unsafe environment: test API does not report cartracking_test."
            )

        # Verify the database actually used by the connection pool.
        code = (
            "from backend.config.dbconfig import "
            "initialize_connection_pool,get_db_connection,"
            "close_connection_pool;"
            "initialize_connection_pool();"
            "ctx=get_db_connection();"
            "c=ctx.__enter__();"
            "cur=c.cursor();"
            "cur.execute('SELECT current_database()');"
            "print(cur.fetchone()[0]);"
            "cur.close();"
            "ctx.__exit__(None,None,None);"
            "close_connection_pool()"
        )

        actual = subprocess.run(
            [
                "docker", "compose", "--profile", "test",
                "exec", "-T", "backend-test",
                "python", "-c", code,
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )

        if (
            actual.returncode != 0
            or actual.stdout.strip() != "cartracking_test"
        ):
            raise RuntimeError(
                "Unsafe environment: actual database connection "
                "is not cartracking_test."
            )

        for url in (D, V, A, P, PA, T, RS):
            status, response = http("GET", url, params={"limit": 1})
            if status != 200 or not response.get("items"):
                raise RuntimeError("Populated test database required: " + url)

        cls.seed_vehicle = http(
            "GET", V, params={"limit": 1}
        )[1]["items"][0]

        cls.seed_driver = http(
            "GET", D, params={"limit": 1}
        )[1]["items"][0]

        cls.seed_trip = http(
            "GET", T, params={"limit": 1}
        )[1]["items"][0]

        cls.resources = []

        cls.initial_parking_count = http(
            "GET", PA, params={"limit": 0}
        )[1]["count"]

        cls.initial_trip_count = http(
            "GET", T, params={"limit": 0}
        )[1]["count"]

        cls.initial_road_count = http(
            "GET", RS, params={"limit": 0}
        )[1]["count"]

        # Baselines used by the final preservation test. The grader creates
        # temporary rows in these resources and must leave the ETL dataset intact.
        cls.initial_driver_count = http(
            "GET", D, params={"limit": 0}
        )[1]["count"]
        cls.initial_vehicle_count = http(
            "GET", V, params={"limit": 0}
        )[1]["count"]
        cls.initial_assignment_count = http(
            "GET", A, params={"limit": 0}
        )[1]["count"]
        cls.initial_ping_count = http(
            "GET", P, params={"limit": 0}
        )[1]["count"]

    @classmethod
    def tearDownClass(cls):
        cls.cleanup()

    @classmethod
    def cleanup(cls):
        """Remove temporary resources in reverse creation order."""
        for url in reversed(cls.resources):
            try:
                status, _ = http("DELETE", url)
                if status not in (200, 404):
                    print("CLEANUP WARNING:", status, url)
            except Exception as error:
                print("CLEANUP WARNING:", url, str(error))

        cls.resources.clear()

    def call(
        self, method, url, expected,
        body=None, params=None, detail=None, raw=None, headers=None
    ):
        status, payload = http(method, url, body, params, raw, headers)

        self.assertEqual(
            status, expected,
            f"{method} {url}: expected {expected}, "
            f"received {status}, body={payload}"
        )

        if detail is not None:
            self.assertEqual(payload, {"detail": detail})

        return payload

    def new_driver(self):
        license_no = "GRD-" + uuid.uuid4().hex[:14]

        record = self.call("POST", D, 201, {
            "first_name": "Professor",
            "last_name": "Grader",
            "license_number": license_no,
            "hired_at": "2032-05-20T08:00:00-04:00",
        })

        self.resources.append(f"{D}/{record['driver_id']}")
        return record

    def new_vehicle(self):
        plate = "GRD-" + uuid.uuid4().hex[:12]

        record = self.call("POST", V, 201, {
            "vehicle_type_id": self.seed_vehicle["vehicle_type_id"],
            "vehicle_status_id": self.seed_vehicle["vehicle_status_id"],
            "plate_number": plate,
            "make": "Grader",
            "model": "E2E",
            "year": 2024,
        })

        self.resources.append(f"{V}/{record['vehicle_id']}")
        return record

    def new_assignment(self, vehicle_id=None, driver_id=None):
        record = self.call("POST", A, 201, {
            "vehicle_id": vehicle_id or self.seed_vehicle["vehicle_id"],
            "driver_id": driver_id or self.seed_driver["driver_id"],
            "assigned_from": START,
            "assigned_to": None,
        })

        self.resources.append(f"{A}/{record['assignment_id']}")
        return record

    def new_ping(self, vehicle_id=None, ts=START, geom=None):
        record = self.call("POST", P, 201, {
            "vehicle_id": vehicle_id or self.seed_vehicle["vehicle_id"],
            "ts": ts,
            "geom": geom if geom is not None else point(),
            "speed_kph": 42.8,
            "heading_deg": 185.4,
        })

        self.resources.append(f"{P}/{record['ping_id']}")
        return record

    def new_trip(
        self, vehicle_id=None, start_ts=START, end_ts=END,
        start_geom=None, end_geom=None, distance_km=6.7
    ):
        """Create a temporary Trip and register it for reverse-order cleanup."""
        payload = {
            "vehicle_id": vehicle_id or self.seed_vehicle["vehicle_id"],
            "start_ts": start_ts,
            "end_ts": end_ts,
            "start_geom": start_geom if start_geom is not None else point(-65.51, 18.41),
            "end_geom": end_geom if end_geom is not None else point(-65.49, 18.42),
            "distance_km": distance_km,
        }
        record = self.call("POST", T, 201, payload)
        self.resources.append(f"{T}/{record['trip_id']}")
        return record

    @staticmethod
    def parking_polygon(lon=100.0, lat=20.0, size=0.01):
        """Small closed square; deliberately far from Puerto Rico seed data."""
        return {"type": "Polygon", "coordinates": [[
            [lon, lat], [lon + size, lat],
            [lon + size, lat + size], [lon, lat + size], [lon, lat],
        ]]}

    def new_parking(self, name=None, capacity=30, geom=None, omit_capacity=False):
        """Create an isolated record with guaranteed unittest cleanup."""
        payload = {
            "name": name or ("Professor Parking " + uuid.uuid4().hex),
            "geom": geom if geom is not None else self.parking_polygon(),
        }
        if not omit_capacity:
            payload["capacity"] = capacity
        created = self.call("POST", PA, 201, payload)
        url = f"{PA}/{created['parking_area_id']}"
        self.addCleanup(self.remove_parking, url)
        return created

    def remove_parking(self, url):
        """Fail the test if a temporary parking area cannot be removed."""
        status, payload = http("DELETE", url)
        self.assertIn(status, (200, 404), f"Cleanup failed {url}: {payload}")

    
    def assert_polygon_equal(self, actual, expected):
        """
        Compare GeoJSON Polygon coordinates numerically,
        allowing tiny floating-point representation differences.

        Still checks:
        - Geometry type
        - Number of rings
        - Number of positions
        - Longitude and latitude values
        """
        self.assertEqual(actual["type"], "Polygon")
        self.assertEqual(expected["type"], "Polygon")

        actual_rings = actual["coordinates"]
        expected_rings = expected["coordinates"]

        self.assertEqual(len(actual_rings), len(expected_rings))

        for actual_ring, expected_ring in zip(
            actual_rings, expected_rings
        ):
            self.assertEqual(len(actual_ring), len(expected_ring))

            for actual_point, expected_point in zip(
                actual_ring, expected_ring
            ):
                self.assertEqual(len(actual_point), 2)
                self.assertEqual(len(expected_point), 2)

                for actual_value, expected_value in zip(
                    actual_point, expected_point
                ):
                    self.assertAlmostEqual(
                        actual_value,
                        expected_value,
                        places=10,
                    )

    # -------------------------------------------------------
    # Rubric and response structures
    # -------------------------------------------------------

    def test_01_openapi_exact_rubric(self):
        spec = self.call("GET", ROOT + "/openapi.json", 200)

        self.assertEqual(sum(map(len, EXPECTED.values())), 119)

        for (path, method), expected in EXPECTED.items():
            with self.subTest(path=path, method=method):
                actual = {
                    code: item["description"]
                    for code, item in
                    spec["paths"][path][method]["responses"].items()
                }

                self.assertEqual(actual, expected)

        pagination_parameter_count = 0
        for (path, method), defaults in PAGINATION_DEFAULTS.items():
            with self.subTest(path=path, method=method, contract="pagination"):
                parameters = {
                    parameter["name"]: parameter
                    for parameter in spec["paths"][path][method]["parameters"]
                }

                for name, default in defaults.items():
                    parameter = parameters[name]
                    schema = parameter["schema"]

                    self.assertEqual(parameter["in"], "query")
                    self.assertFalse(parameter["required"])
                    self.assertEqual(schema["type"], "integer")
                    self.assertEqual(schema["minimum"], 0)
                    self.assertEqual(schema["default"], default)
                    self.assertIsInstance(schema["default"], int)
                    self.assertNotIn("maximum", schema)
                    pagination_parameter_count += 1

        self.assertEqual(pagination_parameter_count, 26)

    def test_02_all_list_shapes_and_zero_limit(self):
        for url in (D, V, A, P, PA, T, RS):
            with self.subTest(url=url):
                response = self.call(
                    "GET", url, 200,
                    params={"limit": 0, "offset": 0}
                )

                self.assertEqual(
                    set(response),
                    {"items", "limit", "offset", "count"}
                )

                self.assertEqual(response["items"], [])
                self.assertGreater(response["count"], 0)
                self.assertEqual(response["limit"], 0)
                self.assertEqual(response["offset"], 0)

                self.call(
                    "GET", url, 400,
                    params={"limit": -1},
                    detail="Invalid query parameter values."
                )

                self.call(
                    "GET", url, 400,
                    params={"offset": "bad"},
                    detail="Invalid query parameter values."
                )

    # -------------------------------------------------------
    # Driver tests
    # -------------------------------------------------------

    def test_03_driver_lifecycle_and_filters(self):
        driver = self.new_driver()
        driver_id = driver["driver_id"]

        self.assertEqual(
            set(driver),
            {
                "driver_id", "first_name", "last_name",
                "license_number", "hired_at"
            }
        )
        self.assertEqual(driver["hired_at"], "2032-05-20T12:00:00Z")

        self.assertEqual(
            self.call("GET", f"{D}/{driver_id}", 200),
            driver
        )

        filtered = self.call(
            "GET", D, 200,
            params={"license_number": driver["license_number"]}
        )

        self.assertIn(
            driver_id,
            [x["driver_id"] for x in filtered["items"]]
        )

        changed = self.call(
            "PUT", f"{D}/{driver_id}", 200,
            {"first_name": "Updated"}
        )

        self.assertEqual(changed["first_name"], "Updated")

        changed_time = self.call(
            "PUT", f"{D}/{driver_id}", 200,
            {"hired_at": "2032-05-21T08:00:00-04:00"}
        )
        self.assertEqual(changed_time["hired_at"], "2032-05-21T12:00:00Z")

        self.assertEqual(
            self.call("GET", f"{D}/{driver_id}", 200)["first_name"],
            "Updated"
        )

    def test_04_driver_conflicts_and_atomicity(self):
        first = self.new_driver()
        second = self.new_driver()

        self.call(
            "POST", D, 409,
            {
                "first_name": "Duplicate",
                "last_name": "License",
                "license_number": first["license_number"],
                "hired_at": START,
            },
            detail="license_number already exists."
        )

        url = f"{D}/{second['driver_id']}"
        before = self.call("GET", url, 200)

        self.call(
            "PUT", url, 409,
            {"license_number": first["license_number"]},
            detail="Updated license_number conflicts with another driver."
        )

        self.assertEqual(self.call("GET", url, 200), before)

        self.call(
            "PUT", url, 400, {},
            detail="Malformed JSON or empty update payload."
        )

        self.call(
            "PUT", url, 422,
            {"first_name": None},
            detail="A supplied field is null or invalid."
        )

        self.assertEqual(self.call("GET", url, 200), before)

        self.call(
            "PUT", url, 422,
            {"hired_at": "2032-05-20T12:00:00"},
            detail="A supplied field is null or invalid."
        )

        self.assertEqual(self.call("GET", url, 200), before)

    def test_05_driver_invalid_inputs(self):
        self.call(
            "GET", f"{D}/{MISSING}", 404,
            detail="driver_id does not exist."
        )

        self.call(
            "DELETE", f"{D}/{MISSING}", 404,
            detail="driver_id does not exist."
        )

        self.call(
            "POST", D, 400,
            raw="{broken",
            detail="Malformed JSON or invalid payload shape."
        )

        self.call(
            "POST", D, 422,
            {"first_name": "A", "last_name": "B"},
            detail="A required field is null or invalid."
        )

        self.call(
            "POST", D, 422,
            {
                "first_name": "A",
                "last_name": "B",
                "license_number": "NO-TZ-" + uuid.uuid4().hex[:12],
                "hired_at": "2032-05-20T12:00:00",
            },
            detail="A required field is null or invalid."
        )

    # -------------------------------------------------------
    # Vehicle tests
    # -------------------------------------------------------

    def test_06_vehicle_lifecycle_and_uniqueness(self):
        vehicle = self.new_vehicle()
        vehicle_id = vehicle["vehicle_id"]

        self.assertEqual(
            self.call("GET", f"{V}/{vehicle_id}", 200),
            vehicle
        )

        changed = self.call(
            "PUT", f"{V}/{vehicle_id}", 200,
            {"make": "UpdatedMake"}
        )

        self.assertEqual(changed["make"], "UpdatedMake")

        self.assertEqual(
            self.call("GET", f"{V}/{vehicle_id}", 200)["make"],
            "UpdatedMake"
        )

        self.call(
            "POST", V, 409,
            {
                "vehicle_type_id": vehicle["vehicle_type_id"],
                "vehicle_status_id": vehicle["vehicle_status_id"],
                "plate_number": vehicle["plate_number"],
                "make": "Duplicate",
                "model": "Test",
                "year": 2024,
            },
            detail="plate_number already exists."
        )

    def test_07_vehicle_invalid_updates_are_atomic(self):
        vehicle = self.new_vehicle()
        url = f"{V}/{vehicle['vehicle_id']}"
        before = self.call("GET", url, 200)

        self.call(
            "PUT", url, 400, {},
            detail="Malformed JSON or empty payload."
        )

        self.call(
            "PUT", url, 404,
            {"vehicle_type_id": MISSING},
            detail="vehicle_id or referenced foreign key does not exist."
        )

        self.assertEqual(self.call("GET", url, 200), before)

        self.call(
            "GET", f"{V}/{MISSING}", 404,
            detail="vehicle_id does not exist."
        )

    # -------------------------------------------------------
    # Vehicle Assignment tests
    # -------------------------------------------------------

    def test_08_assignment_lifecycle_and_interval(self):
        assignment = self.new_assignment()
        url = f"{A}/{assignment['assignment_id']}"

        self.assertIsNone(assignment["assigned_to"])
        self.assertEqual(self.call("GET", url, 200), assignment)

        closed = self.call(
            "PUT", url, 200,
            {"assigned_to": END}
        )

        self.assertEqual(closed["assigned_to"], END)

        self.call(
            "PUT", url, 422,
            {"assigned_to": START},
            detail="The resulting assignment interval is invalid."
        )

        self.assertEqual(self.call("GET", url, 200), closed)

        reopened = self.call(
            "PUT", url, 200,
            {"assigned_to": None}
        )

        self.assertIsNone(reopened["assigned_to"])

        matches = self.call(
            "GET", A, 200,
            params={"active": "true", "limit": 1000}
        )

        self.assertIn(
            assignment["assignment_id"],
            [x["assignment_id"] for x in matches["items"]]
        )

    def test_09_assignment_invalid_inputs(self):
        self.call(
            "POST", A, 404,
            {
                "vehicle_id": MISSING,
                "driver_id": self.seed_driver["driver_id"],
                "assigned_from": START,
                "assigned_to": None,
            },
            detail="Referenced vehicle_id or driver_id does not exist."
        )

        self.call(
            "POST", A, 422,
            {
                "vehicle_id": self.seed_vehicle["vehicle_id"],
                "driver_id": self.seed_driver["driver_id"],
                "assigned_from": START,
                "assigned_to": START,
            },
            detail="The assignment time interval is invalid."
        )

        self.call(
            "GET", A, 400,
            params={"active": "perhaps"},
            detail="Invalid query parameter values."
        )

        self.call(
            "GET", f"{A}/{MISSING}", 404,
            detail="assignment_id does not exist."
        )

    # -------------------------------------------------------
    # Location Ping tests
    # -------------------------------------------------------

    def test_10_ping_crud_geojson_and_persistence(self):
        ping = self.new_ping(ts="2032-05-20T08:00:00-04:00")
        url = f"{P}/{ping['ping_id']}"

        self.assertEqual(
            set(ping),
            {
                "ping_id", "vehicle_id", "ts",
                "geom", "speed_kph", "heading_deg"
            }
        )

        self.assertEqual(ping["geom"], point())
        self.assertEqual(ping["ts"], START)
        self.assertEqual(self.call("GET", url, 200), ping)

        updated = self.call(
            "PUT", url, 200,
            {
                "ts": "2032-05-20T09:00:00-04:00",
                "speed_kph": 0,
                "heading_deg": 0,
            }
        )

        self.assertEqual(updated["ts"], END)
        self.assertEqual(updated["speed_kph"], 0)
        self.assertEqual(updated["heading_deg"], 0)
        self.assertEqual(self.call("GET", url, 200), updated)

    def test_11_ping_invalid_payload_matrix(self):
        template = {
            "vehicle_id": self.seed_vehicle["vehicle_id"],
            "ts": START,
            "geom": point(),
            "speed_kph": 1,
            "heading_deg": 90,
        }

        invalid = [
            {**template, "geom": point(181, 18)},
            {**template, "geom": point(-65, 91)},
            {
                **template,
                "geom": {
                    "type": "LineString",
                    "coordinates": [-65, 18]
                }
            },
            {
                **template,
                "geom": {**point(), "altitude": 100}
            },
            {**template, "speeed_kph": 20},
            {**template, "speed_kph": -1},
            {**template, "heading_deg": 360},
            {**template, "heading_deg": -0.1},
            {**template, "ts": "not-a-date"},
            {**template, "ts": "2032-05-20T12:00:00"},
            {**template, "vehicle_id": 0},
        ]

        for payload in invalid:
            with self.subTest(payload=payload):
                self.call(
                    "POST", P, 400, payload,
                    detail="Malformed geometry or invalid JSON."
                )

        self.call(
            "POST", P, 404,
            {**template, "vehicle_id": MISSING},
            detail="vehicle_id does not exist."
        )

    def test_12_ping_invalid_put_no_mutation(self):
        ping = self.new_ping()
        url = f"{P}/{ping['ping_id']}"

        invalid_updates = [
            {},
            {"geom": None},
            {"heading_deg": 360},
            {"vehicle_id": None},
            {"ts": "2032-05-20T12:00:00"},
            {"unknown": 5},
        ]

        for changes in invalid_updates:
            with self.subTest(changes=changes):
                self.call(
                    "PUT", url, 400, changes,
                    detail="Malformed JSON or empty patch payload."
                )

                self.assertEqual(
                    self.call("GET", url, 200),
                    ping
                )

        self.call(
            "PUT", url, 404,
            {"vehicle_id": MISSING},
            detail="ping_id or referenced vehicle_id does not exist."
        )

        self.assertEqual(self.call("GET", url, 200), ping)

    def test_13_spatial_temporal_combined_filters(self):
        vehicle = self.new_vehicle()
        vehicle_id = vehicle["vehicle_id"]

        p1 = self.new_ping(
            vehicle_id, START, point(-65.50, 18.40)
        )

        p2 = self.new_ping(
            vehicle_id, END, point(-65.45, 18.42)
        )

        p3 = self.new_ping(
            vehicle_id, END, point(-65.0, 18.42)
        )

        params = {
            "vehicle_id": vehicle_id,
            "from_ts": START,
            "to_ts": END,
            "bbox": "-65.6,18.3,-65.4,18.5",
            "limit": 10,
        }

        result = self.call("GET", P, 200, params=params)

        self.assertEqual(result["count"], 2)

        self.assertEqual(
            {x["ping_id"] for x in result["items"]},
            {p1["ping_id"], p2["ping_id"]}
        )

        self.assertNotIn(
            p3["ping_id"],
            {x["ping_id"] for x in result["items"]}
        )

        offset_result = self.call(
            "GET", P, 200,
            params={
                **params,
                "from_ts": "2032-05-20T08:00:00-04:00",
                "to_ts": "2032-05-20T09:00:00-04:00",
            }
        )
        self.assertEqual(
            {x["ping_id"] for x in offset_result["items"]},
            {p1["ping_id"], p2["ping_id"]}
        )

        self.call(
            "GET", P, 400,
            params={"from_ts": "2032-05-20T12:00:00"},
            detail="Invalid query parameter values."
        )

        excluded = self.call(
            "GET", P, 200,
            params={
                **params,
                "bbox": "-66,17,-65.9,17.1"
            }
        )

        self.assertEqual(excluded["items"], [])
        self.assertEqual(excluded["count"], 0)

    def test_14_vehicle_ping_history_order(self):
        vehicle = self.new_vehicle()
        vehicle_id = vehicle["vehicle_id"]

        later = self.new_ping(vehicle_id, END)
        earlier = self.new_ping(vehicle_id, START)

        url = f"{V}/{vehicle_id}/pings"

        first_page = self.call(
            "GET", url, 200,
            params={"limit": 1, "offset": 0}
        )

        self.assertEqual(first_page["count"], 2)
        self.assertEqual(
            first_page["items"][0]["ping_id"],
            earlier["ping_id"]
        )

        self.assertNotIn("vehicle_id", first_page["items"][0])

        second_page = self.call(
            "GET", url, 200,
            params={"limit": 1, "offset": 1}
        )

        self.assertEqual(
            second_page["items"][0]["ping_id"],
            later["ping_id"]
        )

        self.call(
            "GET", url, 400,
            params={"limit": -1},
            detail="Invalid query parameters."
        )

        self.call(
            "GET", url, 400,
            params={"from_ts": "2032-05-20T12:00:00"},
            detail="Invalid query parameters."
        )

        self.call(
            "GET", f"{V}/{MISSING}/pings", 404,
            detail="vehicle_id does not exist."
        )

    def test_15_current_location_latest_timestamp(self):
        vehicle = self.new_vehicle()
        vehicle_id = vehicle["vehicle_id"]

        url = f"{V}/{vehicle_id}/current-location"

        self.assertIsNone(self.call("GET", url, 204))

        # Insert newer ping first.
        self.new_ping(
            vehicle_id, END, point(-65.45, 18.45)
        )

        # Insert older ping afterward.
        self.new_ping(
            vehicle_id, START, point(-65.50, 18.40)
        )

        result = self.call("GET", url, 200)

        self.assertEqual(result["vehicle_id"], vehicle_id)
        self.assertEqual(
            result["last_geom"],
            point(-65.45, 18.45)
        )
        self.assertEqual(result["last_ts"], END)

    # -------------------------------------------------------
    # Cross-resource database integrity
    # -------------------------------------------------------

    def test_16_foreign_key_deletion_protection(self):
        driver = self.new_driver()
        vehicle = self.new_vehicle()

        assignment = self.new_assignment(
            vehicle["vehicle_id"],
            driver["driver_id"]
        )

        self.call(
            "DELETE", f"{D}/{driver['driver_id']}", 409,
            detail="The driver is referenced by a vehicle assignment."
        )

        self.call(
            "DELETE", f"{V}/{vehicle['vehicle_id']}", 409,
            detail="Deletion is blocked by business rules /foreign key constraints."
        )

        self.call(
            "DELETE", f"{A}/{assignment['assignment_id']}", 200
        )

        self.call(
            "DELETE", f"{D}/{driver['driver_id']}", 200
        )

        self.call(
            "DELETE", f"{V}/{vehicle['vehicle_id']}", 200
        )

    def test_17_ping_foreign_key_protection(self):
        vehicle = self.new_vehicle()
        ping = self.new_ping(vehicle["vehicle_id"])

        self.call(
            "DELETE", f"{V}/{vehicle['vehicle_id']}", 409,
            detail="Deletion is blocked by business rules /foreign key constraints."
        )

        self.call(
            "DELETE", f"{P}/{ping['ping_id']}", 200
        )

        self.call(
            "DELETE", f"{V}/{vehicle['vehicle_id']}", 200
        )

    def test_18_exact_delete_response_bodies(self):
        driver = self.new_driver()
        vehicle = self.new_vehicle()
        assignment = self.new_assignment()
        ping = self.new_ping()

        cases = [
            (
                f"{D}/{driver['driver_id']}",
                "driver_id",
                driver["driver_id"],
                "Driver deleted successfully."
            ),
            (
                f"{V}/{vehicle['vehicle_id']}",
                "vehicle_id",
                vehicle["vehicle_id"],
                "Vehicle deleted successfully."
            ),
            (
                f"{A}/{assignment['assignment_id']}",
                "assignment_id",
                assignment["assignment_id"],
                "Vehicle assignment deleted successfully."
            ),
            (
                f"{P}/{ping['ping_id']}",
                "ping_id",
                ping["ping_id"],
                "Location ping deleted successfully."
            ),
        ]

        for url, id_field, id_value, message in cases:
            with self.subTest(url=url):
                body = self.call("DELETE", url, 200)

                self.assertEqual(
                    body,
                    {
                        "message": message,
                        id_field: id_value
                    }
                )

                status, _ = http("GET", url)
                self.assertEqual(status, 404)

    def test_19_invalid_query_and_path_boundaries(self):
        for url in (D, V, A, P, PA, T, RS):
            with self.subTest(url=url):
                self.call(
                    "GET", url, 400,
                    params={"limit": "-1"},
                    detail="Invalid query parameter values."
                )

        for url, message in [
            (P, "ping_id must be a positive integer."),
            (A, "assignment_id must be a positive integer."),
            (RS, "road_id must be a positive integer."),
        ]:
            with self.subTest(url=url):
                self.call(
                    "GET", url + "/0", 400,
                    detail=message
                )

                self.call(
                    "GET", url + "/abc", 400,
                    detail=message
                )

    def test_20_cleanup_and_preservation(self):
        self.cleanup()

        for url in (D, V, A, P, PA, T, RS):
            response = self.call(
                "GET", url, 200,
                params={"limit": 0}
            )

            self.assertGreater(response["count"], 0)


    # -------------------------------------------------------
    # Parking Area: professor-style, adversarial end-to-end cases
    # -------------------------------------------------------

    def test_21_parking_create_get_exact_contract(self):
        item = self.new_parking()
        url = f"{PA}/{item['parking_area_id']}"
        self.assertEqual(set(item), {
            "parking_area_id", "name", "capacity", "geom", "created_at"
        })
        self.assertIsInstance(item["parking_area_id"], int)
        self.assertGreater(item["parking_area_id"], 0)
        self.assertEqual(item["capacity"], 30)
        self.assertEqual(item["geom"], self.parking_polygon())
        self.assertTrue(item["created_at"].endswith("Z"))
        self.assertEqual(self.call("GET", url, 200), item)

    def test_22_parking_capacity_omitted_null_and_zero(self):
        for kind in ("omitted", "null", "zero"):
            with self.subTest(kind=kind):
                item = self.new_parking(
                    name="Capacity " + uuid.uuid4().hex,
                    omit_capacity=(kind == "omitted"),
                    capacity=None if kind == "null" else 0,
                )
                self.assertEqual(
                    item["capacity"], 0 if kind == "zero" else None
                )
                fetched = self.call("GET", f"{PA}/{item['parking_area_id']}", 200)
                self.assertEqual(fetched["capacity"], item["capacity"])

    def test_23_parking_create_invalid_payload_matrix(self):
        polygon = self.parking_polygon()
        base = {"name": "Rejected", "capacity": 10, "geom": polygon}
        cases = {
            "missing name": {"capacity": 10, "geom": polygon},
            "null name": {**base, "name": None},
            "empty name": {**base, "name": ""},
            "whitespace name": {**base, "name": "  "},
            "negative capacity": {**base, "capacity": -1},
            "fractional capacity": {**base, "capacity": 1.5},
            "missing geometry": {"name": "Rejected", "capacity": 10},
            "null geometry": {**base, "geom": None},
            "point instead polygon": {**base, "geom": point()},
            "empty coordinates": {**base, "geom": {"type": "Polygon", "coordinates": []}},
            "unclosed ring": {**base, "geom": {"type": "Polygon", "coordinates": [[
                [100, 20], [100.01, 20], [100.01, 20.01], [100, 20.01]
            ]]}},
            "too few ring positions": {**base, "geom": {"type": "Polygon", "coordinates": [[
                [100, 20], [100.01, 20], [100, 20],
            ]]}},
            "longitude out of range": {**base, "geom": self.parking_polygon(181, 20)},
            "latitude out of range": {**base, "geom": self.parking_polygon(100, 91)},
            "three dimensional coordinate": {**base, "geom": {"type": "Polygon", "coordinates": [[
                [100, 20, 2], [100.01, 20], [100.01, 20.01],
                [100, 20.01], [100, 20, 2]
            ]]}},
            "unexpected top-level field": {**base, "admin": True},
            "unexpected nested field": {**base, "geom": {**polygon, "crs": "wrong"}},
        }
        before = self.call("GET", PA, 200, params={"limit": 0})["count"]
        for label, body in cases.items():
            with self.subTest(label=label):
                self.call("POST", PA, 400, body,
                          detail="Malformed geometry or invalid JSON.")
        self.call("POST", PA, 400, raw="{bad JSON",
                  detail="Malformed geometry or invalid JSON.")
        after = self.call("GET", PA, 200, params={"limit": 0})["count"]
        self.assertEqual(after, before, "Invalid POST changed parking_area count")

    def test_24_parking_invalid_topology_rejected(self):
        # Closed rings may still be invalid (self intersections or holes outside shell).
        invalids = {
            "bow tie": {"type": "Polygon", "coordinates": [[
                [100, 20], [100.02, 20.02], [100, 20.02],
                [100.02, 20], [100, 20]
            ]]},
            "collinear ring": {"type": "Polygon", "coordinates": [[
                [100, 20], [100.01, 20], [100.02, 20],
                [100.03, 20], [100, 20]
            ]]},
            "hole outside shell": {"type": "Polygon", "coordinates": [
                self.parking_polygon()["coordinates"][0],
                self.parking_polygon(101, 21)["coordinates"][0],
            ]},
        }
        for label, geom in invalids.items():
            with self.subTest(topology=label):
                self.call("POST", PA, 400, {
                    "name": "Bad Topology", "capacity": 1, "geom": geom
                }, detail="Malformed geometry or invalid JSON.")

    def test_25_parking_partial_full_updates_and_timestamp(self):
        item = self.new_parking()
        url = f"{PA}/{item['parking_area_id']}"
        partial = self.call("PUT", url, 200, {"capacity": 0})
        self.assertEqual(partial["capacity"], 0)
        self.assertEqual(partial["name"], item["name"])
        self.assertEqual(partial["geom"], item["geom"])
        self.assertEqual(partial["created_at"], item["created_at"])
        new_geom = self.parking_polygon(102, 22)
        new_name = "Updated " + uuid.uuid4().hex
        full = self.call("PUT", url, 200, {
            "name": new_name, "capacity": 77, "geom": new_geom
        })
        self.assertEqual(full["name"], new_name)
        self.assertEqual(full["capacity"], 77)
        self.assertEqual(full["geom"], new_geom)
        self.assertEqual(full["created_at"], item["created_at"])
        self.assertEqual(self.call("GET", url, 200), full)
        cleared = self.call("PUT", url, 200, {"capacity": None})
        self.assertIsNone(cleared["capacity"])
        self.assertEqual(cleared["geom"], new_geom)

    def test_26_parking_update_invalid_atomicity(self):
        item = self.new_parking()
        url = f"{PA}/{item['parking_area_id']}"
        bowtie = {"type": "Polygon", "coordinates": [[
            [100, 20], [100.02, 20.02], [100, 20.02],
            [100.02, 20], [100, 20]
        ]]}
        invalids = [
            {}, {"name": None}, {"name": "  "},
            {"capacity": -1}, {"capacity": 2.3},
            {"geom": None}, {"geom": bowtie},
            {"name": "DO NOT SAVE", "capacity": 90, "geom": bowtie},
            {"invalid_field": 1},
        ]
        for change in invalids:
            with self.subTest(change=change):
                self.call("PUT", url, 400, change,
                          detail="Malformed JSON or empty patch payload.")
                self.assertEqual(self.call("GET", url, 200), item)
        self.call("PUT", url, 400, raw="{not JSON",
                  detail="Malformed JSON or empty patch payload.")
        self.assertEqual(self.call("GET", url, 200), item)

    def test_27_parking_name_filter_case_and_substring(self):
        marker = "ProfessorPark" + uuid.uuid4().hex[:12]
        created = self.new_parking(name="  " + marker + " Alpha  ")
        self.assertEqual(created["name"], marker + " Alpha")
        for substring in (marker, marker.lower(), "ALPHA"):
            with self.subTest(substring=substring):
                page = self.call("GET", PA, 200, params={
                    "name": substring, "limit": 20, "offset": 0
                })
                self.assertEqual(page["count"], 1)
                self.assertEqual(page["items"][0]["parking_area_id"],
                                 created["parking_area_id"])
                self.assertNotIn("geom", page["items"][0])

    def test_28_parking_combined_filters_are_intersection(self):
        token = "FilterTest" + uuid.uuid4().hex[:12]
        a = self.new_parking(name=token + " A", geom=self.parking_polygon(100, 20))
        b = self.new_parking(name=token + " B", geom=self.parking_polygon(102, 22))
        c = self.new_parking(name="Other " + uuid.uuid4().hex,
                             geom=self.parking_polygon(100, 20.03))
        match_bbox = "99.99,19.99,100.02,20.02"
        named = self.call("GET", PA, 200, params={"name": token, "limit": 20})
        self.assertEqual(named["count"], 2)
        self.assertEqual({x["parking_area_id"] for x in named["items"]},
                         {a["parking_area_id"], b["parking_area_id"]})
        boxed = self.call("GET", PA, 200, params={"bbox": match_bbox, "limit": 1000})
        self.assertIn(a["parking_area_id"], {x["parking_area_id"] for x in boxed["items"]})
        combined = self.call("GET", PA, 200, params={
            "name": token, "bbox": match_bbox, "limit": 20
        })
        self.assertEqual(combined["count"], 1)
        self.assertEqual(combined["items"][0]["parking_area_id"],
                         a["parking_area_id"])
        excluded = self.call("GET", PA, 200, params={
            "name": token, "bbox": "-100,1,-99,2", "limit": 20
        })
        self.assertEqual(excluded["count"], 0)
        self.assertEqual(excluded["items"], [])

    def test_29_parking_bbox_boundary_intersection(self):
        marker = "Edge" + uuid.uuid4().hex[:12]
        item = self.new_parking(name=marker, geom=self.parking_polygon(100, 20))
        touching = self.call("GET", PA, 200, params={
            "name": marker, "bbox": "100.01,20.001,100.02,20.009"
        })
        self.assertEqual(touching["count"], 1,
                         "ST_Intersects should include touching boundaries")
        self.assertEqual(touching["items"][0]["parking_area_id"],
                         item["parking_area_id"])
        not_touching = self.call("GET", PA, 200, params={
            "name": marker, "bbox": "100.011,20.001,100.02,20.009"
        })
        self.assertEqual(not_touching["count"], 0)

    def test_30_parking_invalid_query_matrix(self):
        params_cases = [
            {"limit": -1}, {"offset": -1},
            {"limit": "abc"}, {"offset": "2.5"},
            {"limit": "1e2"}, {"limit": "-0"},
            {"bbox": ""}, {"bbox": "100,20,101"},
            {"bbox": "x,20,101,21"}, {"bbox": "nan,20,101,21"},
            {"bbox": "100,20,inf,21"}, {"bbox": "101,20,100,21"},
            {"bbox": "100,21,101,20"},
            {"bbox": "100,20,100,21"},
            {"bbox": "180.1,20,180.5,21"},
            {"bbox": "100,-91,101,-90"},
        ]
        for params in params_cases:
            with self.subTest(params=params):
                self.call("GET", PA, 400, params=params,
                          detail="Invalid query parameter values.")

    def test_31_parking_pagination_consistency_and_zero_limit(self):
        marker = "Page" + uuid.uuid4().hex[:12]
        items = [self.new_parking(name=marker + f" {i}") for i in range(3)]
        expected = sorted(x["parking_area_id"] for x in items)
        pages = [self.call("GET", PA, 200, params={
            "name": marker, "limit": 1, "offset": i
        }) for i in range(4)]
        self.assertEqual([p["count"] for p in pages], [3] * 4)
        self.assertEqual([p["items"][0]["parking_area_id"] for p in pages[:3]], expected)
        self.assertEqual(pages[3]["items"], [])
        zero = self.call("GET", PA, 200, params={"name": marker, "limit": 0})
        self.assertEqual(zero["items"], [])
        self.assertEqual(zero["count"], 3)
        self.assertEqual(zero["limit"], 0)

    def test_32_parking_ids_nonexistent_and_delete_contract(self):
        for bad_id in ("0", "-1", "abc", "1.3"):
            for method in ("GET", "DELETE"):
                with self.subTest(method=method, id=bad_id):
                    self.call(method, f"{PA}/{bad_id}", 400,
                              detail="parking_area_id must be a positive integer.")
        for method, body in (("GET", None), ("PUT", {"capacity": 1}),
                             ("DELETE", None)):
            with self.subTest(method=method):
                self.call(method, f"{PA}/{MISSING}", 404, body,
                          detail="parking_area_id does not exist.")
        item = self.new_parking()
        url = f"{PA}/{item['parking_area_id']}"
        deleted = self.call("DELETE", url, 200)
        self.assertEqual(deleted, {
            "message": "Parking area deleted successfully.",
            "parking_area_id": item["parking_area_id"],
        })
        self.call("GET", url, 404, detail="parking_area_id does not exist.")
        self.call("DELETE", url, 404, detail="parking_area_id does not exist.")

    def test_33_parking_geometry_with_valid_hole_roundtrips(self):
        # A valid exterior and inner ring, both closed and strictly inside.
        exterior = self.parking_polygon(100, 20, 0.1)["coordinates"][0]
        hole = list(reversed(self.parking_polygon(100.02, 20.02, 0.02)["coordinates"][0]))
        geom = {"type": "Polygon", "coordinates": [exterior, hole]}
        item = self.new_parking(geom=geom)
        self.assert_polygon_equal(item["geom"], geom)
        self.assert_polygon_equal(
            self.call(
                "GET",
                f"{PA}/{item['parking_area_id']}",
                200,
            )["geom"],
            geom,
        )

    def test_34_parking_sql_injection_like_name_is_data(self):
        # This should be treated as a name substring, never as SQL syntax.
        suspicious = "' OR 1=1 -- " + uuid.uuid4().hex
        result = self.call("GET", PA, 200, params={"name": suspicious, "limit": 1})
        self.assertEqual(result["count"], 0)
        self.assertEqual(result["items"], [])
        self.assertGreater(self.call("GET", PA, 200, params={"limit": 0})["count"], 0)

    def test_35_parking_seed_records_unchanged_after_new_records(self):
        # Snapshot one of the ETL records, then exercise a separate record.
        baseline = self.call("GET", PA, 200, params={"limit": 1})["items"][0]
        url = f"{PA}/{baseline['parking_area_id']}"
        original = self.call("GET", url, 200)
        item = self.new_parking()
        self.call("PUT", f"{PA}/{item['parking_area_id']}", 200, {"capacity": 87})
        self.assertEqual(self.call("GET", url, 200), original)

    # -------------------------------------------------------
    # Trips: professor-style, adversarial end-to-end cases
    # -------------------------------------------------------

    def test_36_trip_create_get_exact_contract_and_geojson(self):
        vehicle = self.new_vehicle()
        start = point(-65.5123456789, 18.4123456789)
        end = point(-65.4987654321, 18.4234567891)
        payload = {
            "vehicle_id": vehicle["vehicle_id"],
            "start_ts": "2032-05-20T08:00:00-04:00",
            "end_ts": "2032-05-20T08:45:00-04:00",
            "start_geom": start,
            "end_geom": end,

            "distance_km": 6.7,
        }

        created = self.call("POST", T, 201, payload)
        self.resources.append(f"{T}/{created['trip_id']}")
        self.assertEqual(set(created), {
            "trip_id", "vehicle_id", "start_ts", "end_ts",
            "start_geom", "end_geom", "distance_km",
        })
        self.assertIsInstance(created["trip_id"], int)
        self.assertGreater(created["trip_id"], 0)
        self.assertEqual(created["vehicle_id"], vehicle["vehicle_id"])
        self.assertEqual(created["start_ts"], "2032-05-20T12:00:00Z")
        self.assertEqual(created["end_ts"], "2032-05-20T12:45:00Z")
        # Verify GeoJSON structure and coordinate precision.
        for actual, expected in (
            (created["start_geom"], start),
            (created["end_geom"], end),
        ):
            self.assertEqual(set(actual), {"type", "coordinates"})
            self.assertEqual(actual["type"], "Point")
            self.assertEqual(len(actual["coordinates"]), 2)

            for actual_coordinate, expected_coordinate in zip(
                actual["coordinates"], expected["coordinates"]
            ):
                self.assertAlmostEqual(
                    actual_coordinate,
                    expected_coordinate,
                    delta=5e-10,
                )
        self.assertEqual(created["distance_km"], 6.7)

        fetched = self.call("GET", f"{T}/{created['trip_id']}", 200)
        self.assertEqual(fetched, created)

    def test_37_trip_optional_values_zero_and_null_roundtrip(self):
        vehicle_id = self.seed_vehicle["vehicle_id"]

        zero = self.call("POST", T, 201, {
            "vehicle_id": vehicle_id,
            "start_ts": START,
            "end_ts": END,
            "start_geom": point(-67.15, 18.205),
            "end_geom": point(-67.14, 18.21),
            "distance_km": 0,
        })
        self.resources.append(f"{T}/{zero['trip_id']}")
        self.assertEqual(zero["distance_km"], 0)
        self.assertEqual(zero["start_geom"], point(-67.15, 18.205))
        self.assertEqual(zero["end_geom"], point(-67.14, 18.21))

        nulls = self.call("POST", T, 201, {
            "vehicle_id": vehicle_id,
            "start_ts": "2032-05-21T12:00:00Z",
            "end_ts": "2032-05-21T12:30:00Z",
            "start_geom": None,
            "end_geom": None,
            "distance_km": None,
        })
        self.resources.append(f"{T}/{nulls['trip_id']}")
        self.assertIsNone(nulls["start_geom"])
        self.assertIsNone(nulls["end_geom"])
        self.assertIsNone(nulls["distance_km"])
        self.assertEqual(
            self.call("GET", f"{T}/{nulls['trip_id']}", 200), nulls
        )

    def test_38_trip_create_invalid_payload_matrix_is_atomic(self):
        vehicle_id = self.seed_vehicle["vehicle_id"]
        valid = {
            "vehicle_id": vehicle_id,
            "start_ts": START,
            "end_ts": END,
            "start_geom": point(),
            "end_geom": point(-65.4, 18.5),
            "distance_km": 1.0,
        }
        invalid = {
            "missing vehicle_id": {k: v for k, v in valid.items() if k != "vehicle_id"},
            "missing start timestamp": {k: v for k, v in valid.items() if k != "start_ts"},
            "missing end timestamp": {k: v for k, v in valid.items() if k != "end_ts"},
            "null vehicle id": {**valid, "vehicle_id": None},
            "zero vehicle id": {**valid, "vehicle_id": 0},
            "invalid start timestamp": {**valid, "start_ts": "not-a-date"},
            "start timestamp without timezone": {
                **valid, "start_ts": "2032-05-20T12:00:00"
            },
            "end timestamp without timezone": {
                **valid, "end_ts": "2032-05-20T13:00:00"
            },
            "impossible calendar date": {**valid, "start_ts": "2032-02-30T12:00:00Z"},
            "end equals start": {**valid, "end_ts": START},
            "end before start": {**valid, "start_ts": END, "end_ts": START},
            "negative distance": {**valid, "distance_km": -0.01},
            "infinite distance": {**valid, "distance_km": float("inf")},
            "NaN distance": {**valid, "distance_km": float("nan")},
            "longitude above range": {**valid, "start_geom": point(180.000001, 18)},
            "longitude below range": {**valid, "start_geom": point(-180.000001, 18)},
            "latitude above range": {**valid, "start_geom": point(-65, 90.000001)},
            "latitude below range": {**valid, "start_geom": point(-65, -90.000001)},
            "wrong geometry type": {**valid, "start_geom": {"type": "LineString", "coordinates": [[-65, 18], [-64, 19]]}},
            "three-dimensional point": {**valid, "start_geom": {"type": "Point", "coordinates": [-65, 18, 5]}},
            "one coordinate only": {**valid, "start_geom": {"type": "Point", "coordinates": [-65]}},
            "boolean coordinate": {**valid, "start_geom": {"type": "Point", "coordinates": [True, 18]}},
            "unexpected nested geometry field": {**valid, "start_geom": {**point(), "crs": "EPSG:4326"}},
            "unexpected top-level field": {**valid, "admin": True},
        }

        before = self.call("GET", T, 200, params={"limit": 0})["count"]
        for label, payload in invalid.items():
            with self.subTest(case=label):
                self.call(
                    "POST", T, 400, payload,
                    detail="Malformed geometry or invalid JSON.",
                )

        self.call(
            "POST", T, 400, raw="{broken JSON",
            detail="Malformed geometry or invalid JSON.",
        )
        self.call(
            "POST", T, 404,
            {**valid, "vehicle_id": MISSING},
            detail="vehicle_id does not exist.",
        )
        after = self.call("GET", T, 200, params={"limit": 0})["count"]
        self.assertEqual(after, before, "Rejected Trip POST changed the Trip table")

    def test_39_trip_update_partial_full_and_persistence(self):
        vehicle = self.new_vehicle()
        trip = self.new_trip(vehicle_id=vehicle["vehicle_id"])
        url = f"{T}/{trip['trip_id']}"

        partial = self.call("PUT", url, 200, {"distance_km": 0})
        self.assertEqual(partial["distance_km"], 0)
        self.assertEqual(partial["vehicle_id"], trip["vehicle_id"])
        self.assertEqual(partial["start_ts"], trip["start_ts"])
        self.assertEqual(partial["end_ts"], trip["end_ts"])
        self.assertEqual(partial["start_geom"], trip["start_geom"])
        self.assertEqual(partial["end_geom"], trip["end_geom"])

        changed_start = point(-66.1, 19.1)
        changed_end = point(-66.0, 19.2)
        full = self.call("PUT", url, 200, {
            "start_ts": "2032-05-20T12:05:00Z",
            "end_ts": "2032-05-20T13:05:00Z",
            "start_geom": changed_start,
            "end_geom": changed_end,
            "distance_km": 12.25,
        })
        self.assertEqual(full["start_ts"], "2032-05-20T12:05:00Z")
        self.assertEqual(full["end_ts"], "2032-05-20T13:05:00Z")
        self.assertEqual(full["start_geom"], changed_start)
        self.assertEqual(full["end_geom"], changed_end)
        self.assertEqual(full["distance_km"], 12.25)
        self.assertEqual(self.call("GET", url, 200), full)

        cleared = self.call("PUT", url, 200, {
            "start_geom": None,
            "end_geom": None,
            "distance_km": None,
        })
        self.assertIsNone(cleared["start_geom"])
        self.assertIsNone(cleared["end_geom"])
        self.assertIsNone(cleared["distance_km"])
        self.assertEqual(self.call("GET", url, 200), cleared)

    def test_40_trip_invalid_updates_are_atomic(self):
        trip = self.new_trip()
        url = f"{T}/{trip['trip_id']}"
        before = self.call("GET", url, 200)

        invalid_updates = {
            "empty patch": ({}, 400, "Malformed JSON or empty patch payload."),
            "negative distance": ({"distance_km": -1}, 400, "Malformed JSON or empty patch payload."),
            "infinite distance": ({"distance_km": float("inf")}, 400, "Malformed JSON or empty patch payload."),
            "null vehicle id": ({"vehicle_id": None}, 400, "Malformed JSON or empty patch payload."),
            "null start timestamp": ({"start_ts": None}, 400, "Malformed JSON or empty patch payload."),
            "null end timestamp": ({"end_ts": None}, 400, "Malformed JSON or empty patch payload."),
            "invalid timestamp": ({"end_ts": "not-a-date"}, 400, "Malformed JSON or empty patch payload."),
            "timestamp without timezone": ({"end_ts": "2032-05-20T13:05:00"}, 400, "Malformed JSON or empty patch payload."),
            "invalid geometry": ({"start_geom": point(181, 18)}, 400, "Malformed JSON or empty patch payload."),
            "wrong geometry type": ({"end_geom": {"type": "LineString", "coordinates": []}}, 400, "Malformed JSON or empty patch payload."),
            "unknown field": ({"not_a_trip_column": 1}, 400, "Malformed JSON or empty patch payload."),
        }

        for label, (changes, expected, detail) in invalid_updates.items():
            with self.subTest(case=label):
                self.call("PUT", url, expected, changes, detail=detail)
                self.assertEqual(
                    self.call("GET", url, 200), before,
                    f"Invalid update mutated Trip: {label}",
                )

        self.call(
            "PUT", url, 422, {"end_ts": before["start_ts"]},
            detail="Validation failed.",
        )
        self.assertEqual(self.call("GET", url, 200), before)

        self.call(
            "PUT", url, 422, {"start_ts": before["end_ts"]},
            detail="Validation failed.",
        )
        self.assertEqual(self.call("GET", url, 200), before)

        self.call(
            "PUT", url, 404, {"vehicle_id": MISSING},
            detail="trip_id or referenced vehicle_id does not exist.",
        )
        self.assertEqual(self.call("GET", url, 200), before)

        self.call(
            "PUT", f"{T}/{MISSING}", 404, {"distance_km": 1},
            detail="trip_id or referenced vehicle_id does not exist.",
        )

    def test_41_trip_pagination_and_start_timestamp_filters(self):
        vehicle = self.new_vehicle()
        vehicle_id = vehicle["vehicle_id"]
        trips = [
            self.new_trip(vehicle_id, "2032-05-20T12:00:00Z", "2032-05-20T12:30:00Z"),
            self.new_trip(vehicle_id, "2032-05-20T13:00:00Z", "2032-05-20T13:30:00Z"),
            self.new_trip(vehicle_id, "2032-05-20T14:00:00Z", "2032-05-20T14:30:00Z"),
        ]
        ids = [item["trip_id"] for item in trips]

        first = self.call("GET", T, 200, params={
            "vehicle_id": vehicle_id, "limit": 2, "offset": 0,
        })
        second = self.call("GET", T, 200, params={
            "vehicle_id": vehicle_id, "limit": 2, "offset": 2,
        })
        beyond = self.call("GET", T, 200, params={
            "vehicle_id": vehicle_id, "limit": 2, "offset": 20,
        })
        self.assertEqual(first["count"], 3)
        self.assertEqual(second["count"], 3)
        self.assertEqual([x["trip_id"] for x in first["items"]], ids[:2])
        self.assertEqual([x["trip_id"] for x in second["items"]], ids[2:])
        self.assertEqual(beyond["items"], [])
        self.assertEqual(beyond["count"], 3)
        self.assertEqual(first["limit"], 2)
        self.assertEqual(first["offset"], 0)
        self.assertEqual(second["offset"], 2)
        self.assertTrue(all(set(item) == {
            "trip_id", "vehicle_id", "start_ts", "end_ts", "distance_km"
        } for item in first["items"] + second["items"]))

        zero = self.call("GET", T, 200, params={
            "vehicle_id": vehicle_id, "limit": 0, "offset": 0,
        })
        self.assertEqual(zero["items"], [])
        self.assertEqual(zero["count"], 3)

        # The current Trip API defines from_ts/to_ts against start_ts inclusively.
        lower = self.call("GET", T, 200, params={
            "vehicle_id": vehicle_id, "from_ts": "2032-05-20T13:00:00Z",
            "limit": 10,
        })
        upper = self.call("GET", T, 200, params={
            "vehicle_id": vehicle_id, "to_ts": "2032-05-20T13:00:00Z",
            "limit": 10,
        })
        exact = self.call("GET", T, 200, params={
            "vehicle_id": vehicle_id,
            "from_ts": "2032-05-20T13:00:00Z",
            "to_ts": "2032-05-20T13:00:00Z",
            "limit": 10,
        })
        self.assertEqual({x["trip_id"] for x in lower["items"]}, set(ids[1:]))
        self.assertEqual({x["trip_id"] for x in upper["items"]}, set(ids[:2]))
        self.assertEqual([x["trip_id"] for x in exact["items"]], [ids[1]])
        self.assertEqual(exact["count"], 1)

        offset_exact = self.call("GET", T, 200, params={
            "vehicle_id": vehicle_id,
            "from_ts": "2032-05-20T09:00:00-04:00",
            "to_ts": "2032-05-20T09:00:00-04:00",
            "limit": 10,
        })
        self.assertEqual(
            [x["trip_id"] for x in offset_exact["items"]],
            [ids[1]],
        )

        combined = self.call("GET", T, 200, params={
            "vehicle_id": vehicle_id,
            "from_ts": "2032-05-20T12:30:00Z",
            "to_ts": "2032-05-20T14:00:00Z",
            "limit": 10,
        })
        self.assertEqual({x["trip_id"] for x in combined["items"]}, set(ids[1:]))
        self.assertEqual(combined["count"], 2)

    def test_42_trip_vehicle_history_shape_order_and_filters(self):
        vehicle = self.new_vehicle()
        vehicle_id = vehicle["vehicle_id"]
        # Insert in deliberately non-chronological timestamp order. The endpoint
        # currently promises stable trip_id ordering, not timestamp ordering.
        later = self.new_trip(
            vehicle_id, "2032-05-20T14:00:00Z", "2032-05-20T14:30:00Z"
        )
        earlier = self.new_trip(
            vehicle_id, "2032-05-20T12:00:00Z", "2032-05-20T12:30:00Z"
        )
        middle = self.new_trip(
            vehicle_id, "2032-05-20T13:00:00Z", "2032-05-20T13:30:00Z"
        )
        url = f"{V}/{vehicle_id}/trips"

        history = self.call("GET", url, 200, params={"limit": 10, "offset": 0})
        self.assertEqual(set(history), {"vehicle_id", "items", "limit", "offset", "count"})
        self.assertEqual(history["vehicle_id"], vehicle_id)
        self.assertEqual(history["count"], 3)
        self.assertEqual(
            [x["trip_id"] for x in history["items"]],
            [later["trip_id"], earlier["trip_id"], middle["trip_id"]],
        )
        for item in history["items"]:
            self.assertEqual(set(item), {"trip_id", "start_ts", "end_ts", "distance_km"})
            self.assertNotIn("vehicle_id", item)
            self.assertNotIn("start_geom", item)
            self.assertNotIn("end_geom", item)

        page = self.call("GET", url, 200, params={"limit": 1, "offset": 1})
        self.assertEqual(page["count"], 3)
        self.assertEqual(len(page["items"]), 1)
        self.assertEqual(page["items"][0]["trip_id"], earlier["trip_id"])

        filtered = self.call("GET", url, 200, params={
            "from_ts": "2032-05-20T13:00:00Z",
            "to_ts": "2032-05-20T14:00:00Z",
            "limit": 10,
        })
        self.assertEqual(
            {x["trip_id"] for x in filtered["items"]},
            {later["trip_id"], middle["trip_id"]},
        )
        self.assertEqual(filtered["count"], 2)

        self.call(
            "GET", url, 400,
            params={"from_ts": "2032-05-20T13:00:00"},
            detail="Invalid query parameters.",
        )

        self.call(
            "GET", f"{V}/{MISSING}/trips", 404,
            detail="vehicle_id does not exist.",
        )
        self.call("GET", url, 400, params={"limit": -1})

    def test_43_trip_invalid_query_matrix_and_missing_ids(self):
        invalid_queries = [
            {"limit": -1},
            {"offset": -1},
            {"limit": "abc"},
            {"offset": "2.5"},
            {"limit": "1e2"},
            {"limit": "-0"},
            {"vehicle_id": 0},
            {"vehicle_id": "abc"},
            {"from_ts": "not-a-date"},
            {"from_ts": "2032-05-20T13:00:00"},
            {"from_ts": "2032-02-30T10:00:00Z"},
            {"from_ts": "2032-05-21T13:00:00Z", "to_ts": "2032-05-21T12:00:00Z"},
        ]
        for params in invalid_queries:
            with self.subTest(params=params):
                self.call(
                    "GET", T, 400, params=params,
                    detail="Invalid query parameter values.",
                )

        self.call(
            "GET", f"{T}/{MISSING}", 404,
            detail="trip_id does not exist.",
        )
        self.call(
            "DELETE", f"{T}/{MISSING}", 404,
            detail="trip_id does not exist.",
        )

    def test_44_trip_delete_exact_contract_and_foreign_key_protection(self):
        vehicle = self.new_vehicle()
        trip = self.new_trip(vehicle_id=vehicle["vehicle_id"])
        trip_url = f"{T}/{trip['trip_id']}"
        vehicle_url = f"{V}/{vehicle['vehicle_id']}"

        # A trip's FK must prevent deleting its vehicle.
        self.call(
            "DELETE", vehicle_url, 409,
            detail="Deletion is blocked by business rules /foreign key constraints.",
        )
        self.assertEqual(self.call("GET", trip_url, 200), trip)

        deleted = self.call("DELETE", trip_url, 200)
        self.assertEqual(deleted, {
            "message": "Trip deleted successfully.",
            "trip_id": trip["trip_id"],
        })
        self.call("GET", trip_url, 404, detail="trip_id does not exist.")
        self.call("DELETE", trip_url, 404, detail="trip_id does not exist.")
        self.call("DELETE", vehicle_url, 200)

    def test_45_trip_seed_record_is_unchanged_by_other_operations(self):
        seed_id = self.seed_trip["trip_id"]
        seed_url = f"{T}/{seed_id}"
        original = self.call("GET", seed_url, 200)
        temporary = self.new_trip()
        self.call(
            "PUT", f"{T}/{temporary['trip_id']}", 200,
            {"distance_km": 123.456},
        )
        self.assertEqual(
            self.call("GET", seed_url, 200), original,
            "Creating/updating a separate Trip changed a seeded ETL Trip",
        )

    def test_98_core_resource_counts_preserved_at_end(self):
        # All tests that create core resources sort before test_98. Clean them
        # before comparing counts so temporary E2E rows cannot pollute the dataset.
        self.cleanup()

        baselines = (
            (D, self.initial_driver_count, "Driver"),
            (V, self.initial_vehicle_count, "Vehicle"),
            (A, self.initial_assignment_count, "Vehicle Assignment"),
            (P, self.initial_ping_count, "Location Ping"),
            (T, self.initial_trip_count, "Trip"),
        )

        for url, expected_count, label in baselines:
            with self.subTest(resource=label):
                current = self.call("GET", url, 200, params={"limit": 0})
                self.assertEqual(
                    current["count"],
                    expected_count,
                    f"{label} rows leaked or seeded {label} records were unexpectedly deleted",
                )

    def test_99_parking_count_preserved_at_end(self):
        # All per-test addCleanup handlers should already have run.
        current = self.call("GET", PA, 200, params={"limit": 0})
        self.assertEqual(current["count"], self.initial_parking_count,
                         "Parking Area records leaked or were unexpectedly deleted")



    # -------------------------------------------------------
    # Road Segments: professor-style, adversarial E2E tests
    # -------------------------------------------------------

    @staticmethod
    def road_line(*coordinates):
        """Build a GeoJSON LineString using longitude/latitude pairs."""
        return {
            "type": "LineString",
            "coordinates": [list(point) for point in coordinates],
        }

    def new_road_segment(self, **overrides):
        """Create a temporary Road Segment and register it for cleanup."""
        payload = {
            "name": "Professor Road " + uuid.uuid4().hex,
            "speed_limit_kph": 60,
            "is_oneway": True,
            "direction": "forward",
            "geom": self.road_line(
                (-65.55, 18.38),
                (-65.50, 18.40),
                (-65.45, 18.42),
            ),
        }

        payload.update(overrides)

        created = self.call("POST", RS, 201, payload)

        self.resources.append(
            f"{RS}/{created['road_id']}"
        )

        return created

    # -------------------------------------------------------
    # 46. POST: Exact creation contract
    # -------------------------------------------------------

    def test_46_road_create_exact_contract_and_unique_ids(self):
        first = self.new_road_segment()

        second = self.new_road_segment()

        self.assertEqual(
            set(first),
            {
                "road_id",
                "name",
                "speed_limit_kph",
                "is_oneway",
                "direction",
                "geom",
                "created_at",
            },
        )

        self.assertIsInstance(first["road_id"], int)
        self.assertGreater(first["road_id"], 0)

        self.assertNotEqual(
            first["road_id"],
            second["road_id"],
        )

        self.assertEqual(first["speed_limit_kph"], 60)
        self.assertIs(first["is_oneway"], True)
        self.assertEqual(first["direction"], "forward")

        self.assertEqual(
            first["geom"],
            self.road_line(
                (-65.55, 18.38),
                (-65.50, 18.40),
                (-65.45, 18.42),
            ),
        )

        self.assertTrue(first["created_at"].endswith("Z"))

        fetched = self.call(
            "GET",
            f"{RS}/{first['road_id']}",
            200,
        )

        # GET by ID should omit is_oneway and direction (rubric example)
        self.assertEqual(
            set(fetched),
            {
                "road_id",
                "name",
                "speed_limit_kph",
                "geom",
                "created_at",
            },
        )
        self.assertEqual(fetched["road_id"], first["road_id"])
        self.assertEqual(fetched["name"], first["name"])
        self.assertEqual(fetched["speed_limit_kph"], first["speed_limit_kph"])
        self.assertEqual(fetched["geom"], first["geom"])
        self.assertEqual(fetched["created_at"], first["created_at"])

    # -------------------------------------------------------
    # 47. POST: Optional fields and name normalization
    # -------------------------------------------------------

    def test_47_road_create_optional_fields_and_name_trimming(self):
        token = "OptionalRoad" + uuid.uuid4().hex[:10]

        created = self.call(
            "POST",
            RS,
            201,
            {
                "name": f"  {token}  ",
                "geom": self.road_line(
                    (-65.55, 18.38),
                    (-65.50, 18.40),
                ),
            },
        )

        self.resources.append(
            f"{RS}/{created['road_id']}"
        )

        self.assertEqual(created["name"], token)

        self.assertIsNone(created["speed_limit_kph"])
        self.assertIsNone(created["is_oneway"])
        self.assertIsNone(created["direction"])

        fetched = self.call(
            "GET",
            f"{RS}/{created['road_id']}",
            200,
        )

        # GET by ID should omit is_oneway and direction (rubric example)
        self.assertEqual(
            set(fetched),
            {
                "road_id",
                "name",
                "speed_limit_kph",
                "geom",
                "created_at",
            },
        )
        self.assertEqual(fetched["road_id"], created["road_id"])
        self.assertEqual(fetched["name"], created["name"])
        self.assertEqual(fetched["speed_limit_kph"], created["speed_limit_kph"])
        self.assertEqual(fetched["geom"], created["geom"])
        self.assertEqual(fetched["created_at"], created["created_at"])

    # -------------------------------------------------------
    # 48. POST: Adversarial invalid payload matrix
    # -------------------------------------------------------

    def test_48_road_create_invalid_payload_matrix_is_atomic(self):
        valid = {
            "name": "Rejected Road " + uuid.uuid4().hex,
            "speed_limit_kph": 60,
            "is_oneway": True,
            "direction": "forward",
            "geom": self.road_line(
                (-65.55, 18.38),
                (-65.50, 18.40),
            ),
        }

        missing_name = valid.copy()
        del missing_name["name"]

        missing_geom = valid.copy()
        del missing_geom["geom"]

        invalid = {
            "missing name": missing_name,

            "null name": {
                **valid,
                "name": None,
            },

            "empty name": {
                **valid,
                "name": "",
            },

            "whitespace name": {
                **valid,
                "name": "   ",
            },

            "numeric name": {
                **valid,
                "name": 123,
            },

            "missing geometry": missing_geom,

            "null geometry": {
                **valid,
                "geom": None,
            },

            "Point instead of LineString": {
                **valid,
                "geom": point(),
            },

            "one coordinate": {
                **valid,
                "geom": self.road_line(
                    (-65.5, 18.4),
                ),
            },

            "duplicate coordinates": {
                **valid,
                "geom": self.road_line(
                    (-65.5, 18.4),
                    (-65.5, 18.4),
                ),
            },

            "three-dimensional coordinates": {
                **valid,
                "geom": {
                    "type": "LineString",
                    "coordinates": [
                        [-65.5, 18.4, 10],
                        [-65.4, 18.5, 10],
                    ],
                },
            },

            "string coordinate": {
                **valid,
                "geom": {
                    "type": "LineString",
                    "coordinates": [
                        ["invalid", 18.4],
                        [-65.4, 18.5],
                    ],
                },
            },

            "longitude above range": {
                **valid,
                "geom": self.road_line(
                    (181, 18.4),
                    (-65.4, 18.5),
                ),
            },

            "longitude below range": {
                **valid,
                "geom": self.road_line(
                    (-181, 18.4),
                    (-65.4, 18.5),
                ),
            },

            "latitude above range": {
                **valid,
                "geom": self.road_line(
                    (-65.5, 91),
                    (-65.4, 18.5),
                ),
            },

            "latitude below range": {
                **valid,
                "geom": self.road_line(
                    (-65.5, -91),
                    (-65.4, 18.5),
                ),
            },

            "negative speed": {
                **valid,
                "speed_limit_kph": -1,
            },

            "fractional speed": {
                **valid,
                "speed_limit_kph": 60.5,
            },

            "invalid direction": {
                **valid,
                "direction": "backward",
            },

            "unknown direction": {
                **valid,
                "direction": "north",
            },

            "unexpected field": {
                **valid,
                "lanes": 3,
            },

            "unexpected geometry field": {
                **valid,
                "geom": {
                    **valid["geom"],
                    "crs": "EPSG:4326",
                },
            },

            "array instead of object": [
                valid,
            ],
        }

        before = self.call(
            "GET",
            RS,
            200,
            params={"limit": 0},
        )["count"]

        for label, payload in invalid.items():
            with self.subTest(case=label):
                self.call(
                    "POST",
                    RS,
                    400,
                    payload,
                    detail="Malformed geometry or invalid JSON.",
                )

        self.call(
            "POST",
            RS,
            400,
            raw="{broken JSON",
            detail="Malformed geometry or invalid JSON.",
        )

        after = self.call(
            "GET",
            RS,
            200,
            params={"limit": 0},
        )["count"]

        self.assertEqual(
            after,
            before,
            "Rejected Road Segment POST changed the database.",
        )

    # -------------------------------------------------------
    # 49. GET: Collection structure and pagination
    # -------------------------------------------------------

    def test_49_road_collection_pagination_and_zero_limit(self):
        token = "PaginationRoad" + uuid.uuid4().hex[:10]

        roads = [
            self.new_road_segment(name=f"{token} {i}")
            for i in range(3)
        ]

        expected_ids = sorted(
            road["road_id"] for road in roads
        )

        pages = []

        for offset in range(4):
            page = self.call(
                "GET",
                RS,
                200,
                params={
                    "name": token,
                    "limit": 1,
                    "offset": offset,
                },
            )

            pages.append(page)

            self.assertEqual(page["count"], 3)
            self.assertEqual(page["limit"], 1)
            self.assertEqual(page["offset"], offset)

        self.assertEqual(
            [
                page["items"][0]["road_id"]
                for page in pages[:3]
            ],
            expected_ids,
        )

        self.assertEqual(pages[3]["items"], [])

        self.assertEqual(
            set(pages[0]["items"][0]),
            {
                "road_id",
                "name",
                "speed_limit_kph",
                "created_at",
            },
        )

        self.assertNotIn(
            "geom",
            pages[0]["items"][0],
        )

        zero = self.call(
            "GET",
            RS,
            200,
            params={
                "name": token,
                "limit": 0,
                "offset": 0,
            },
        )

        self.assertEqual(zero["items"], [])
        self.assertEqual(zero["count"], 3)
        self.assertEqual(zero["limit"], 0)

    # -------------------------------------------------------
    # 50. GET: Combined filters and AND semantics
    # -------------------------------------------------------

    def test_50_road_combined_filters_are_intersection(self):
        token = "FilterRoad" + uuid.uuid4().hex[:10]

        inside = self.new_road_segment(
            name=f"{token} Inside",
            speed_limit_kph=40,
            geom=self.road_line(
                (-65.55, 18.38),
                (-65.50, 18.40),
            ),
        )

        crossing = self.new_road_segment(
            name=f"{token} Crossing",
            speed_limit_kph=60,
            geom=self.road_line(
                (-65.70, 18.40),
                (-65.50, 18.40),
            ),
        )

        outside = self.new_road_segment(
            name=f"{token} Outside",
            speed_limit_kph=80,
            geom=self.road_line(
                (-65.10, 18.40),
                (-65.00, 18.45),
            ),
        )

        ids = lambda response: [
            item["road_id"]
            for item in response["items"]
        ]

        result = self.call(
            "GET",
            RS,
            200,
            params={
                "name": token.lower(),
                "limit": 20,
            },
        )

        self.assertEqual(
            ids(result),
            [
                inside["road_id"],
                crossing["road_id"],
                outside["road_id"],
            ],
        )

        speed_filtered = self.call(
            "GET",
            RS,
            200,
            params={
                "name": token,
                "min_speed_kph": 50,
                "max_speed_kph": 80,
            },
        )

        self.assertEqual(
            ids(speed_filtered),
            [
                crossing["road_id"],
                outside["road_id"],
            ],
        )

        bbox = "-65.6,18.3,-65.4,18.5"

        spatial = self.call(
            "GET",
            RS,
            200,
            params={
                "bbox": bbox,
                "name": token,
            },
        )

        self.assertEqual(
            ids(spatial),
            [
                inside["road_id"],
                crossing["road_id"],
            ],
        )

        combined = self.call(
            "GET",
            RS,
            200,
            params={
                "bbox": bbox,
                "name": token,
                "min_speed_kph": 50,
                "max_speed_kph": 70,
            },
        )

        self.assertEqual(combined["count"], 1)

        self.assertEqual(
            ids(combined),
            [crossing["road_id"]],
        )

        excluded = self.call(
            "GET",
            RS,
            200,
            params={
                "name": token,
                "bbox": "-100,1,-99,2",
            },
        )

        self.assertEqual(excluded["items"], [])
        self.assertEqual(excluded["count"], 0)

    # -------------------------------------------------------
    # 51. GET: Bounding box boundary intersection
    # -------------------------------------------------------

    def test_51_road_bbox_includes_boundary_intersections(self):
        token = "BoundaryRoad" + uuid.uuid4().hex[:10]

        road = self.new_road_segment(
            name=token,
            geom=self.road_line(
                (-65.70, 18.40),
                (-65.60, 18.40),
            ),
        )

        # The endpoint touches the minimum longitude boundary.
        touching = self.call(
            "GET",
            RS,
            200,
            params={
                "name": token,
                "bbox": "-65.6,18.3,-65.4,18.5",
            },
        )

        self.assertEqual(touching["count"], 1)

        self.assertEqual(
            touching["items"][0]["road_id"],
            road["road_id"],
        )

        # Moving the box slightly away must exclude the road.
        separated = self.call(
            "GET",
            RS,
            200,
            params={
                "name": token,
                "bbox": "-65.59,18.3,-65.4,18.5",
            },
        )

        self.assertEqual(separated["count"], 0)
        self.assertEqual(separated["items"], [])

    # -------------------------------------------------------
    # 52. GET: Invalid collection query parameters
    # -------------------------------------------------------

    def test_52_road_invalid_query_parameter_matrix(self):
        invalid_queries = [
            {"limit": -1},
            {"offset": -1},
            {"limit": "abc"},
            {"offset": "2.5"},
            {"limit": "1e2"},
            {"limit": "-0"},
            {"min_speed_kph": -1},
            {"max_speed_kph": -1},
            {"min_speed_kph": "fast"},
            {"max_speed_kph": "slow"},
            {"min_speed_kph": 100, "max_speed_kph": 50},
            {"bbox": ""},
            {"bbox": "invalid"},
            {"bbox": "-67,18,-65"},
            {"bbox": "x,18,-65,19"},
            {"bbox": "nan,18,-65,19"},
            {"bbox": "-67,18,inf,19"},
            {"bbox": "-65,18,-67,19"},
            {"bbox": "-65,20,-64,19"},
            {"bbox": "-200,18,-65,19"},
            {"bbox": "-67,18,-65,91"},
        ]

        for params in invalid_queries:
            with self.subTest(params=params):
                self.call(
                    "GET",
                    RS,
                    400,
                    params=params,
                    detail="Invalid query parameter values.",
                )

    # -------------------------------------------------------
    # 53. GET / PUT / DELETE: Invalid and missing road IDs
    # -------------------------------------------------------

    def test_53_road_invalid_ids_exact_error_across_methods(self):
        expected_detail = (
            "road_id must be a positive integer."
        )

        methods = [
            ("GET", None),
            ("PUT", {"speed_limit_kph": 50}),
            ("DELETE", None),
        ]

        for method, body in methods:
            for road_id in ("0", "-1", "abc"):
                with self.subTest(
                    method=method,
                    road_id=road_id,
                ):
                    self.call(
                        method,
                        f"{RS}/{road_id}",
                        400,
                        body,
                        detail=expected_detail,
                    )

        missing_detail = "road_id does not exist."

        for method, body in methods:
            with self.subTest(
                method=method,
                road_id=MISSING,
            ):
                self.call(
                    method,
                    f"{RS}/{MISSING}",
                    404,
                    body,
                    detail=missing_detail,
                )

    # -------------------------------------------------------
    # 54. PUT: Partial, full and nullable updates
    # -------------------------------------------------------

    def test_54_road_partial_full_updates_and_persistence(self):
        road = self.new_road_segment()

        url = f"{RS}/{road['road_id']}"

        # Partial update: only speed should change.
        partial = self.call(
            "PUT",
            url,
            200,
            {
                "speed_limit_kph": 80,
            },
        )

        self.assertEqual(
            partial["speed_limit_kph"],
            80,
        )

        # PUT response should omit is_oneway and direction (rubric example)
        self.assertEqual(
            set(partial),
            {
                "road_id",
                "name",
                "speed_limit_kph",
                "geom",
                "created_at",
            },
        )
        self.assertEqual(partial["road_id"], road["road_id"])
        self.assertEqual(partial["name"], road["name"])
        self.assertEqual(partial["geom"], road["geom"])
        self.assertEqual(partial["created_at"], road["created_at"])

        # Full update.
        new_geom = self.road_line(
            (-65.58, 18.35),
            (-65.52, 18.40),
            (-65.42, 18.45),
        )

        changes = {
            "name": "Updated Road " + uuid.uuid4().hex,
            "speed_limit_kph": 0,
            "is_oneway": False,
            "direction": "both",
            "geom": new_geom,
        }

        updated = self.call(
            "PUT",
            url,
            200,
            changes,
        )

        # PUT response should omit is_oneway and direction (rubric example)
        self.assertEqual(
            set(updated),
            {
                "road_id",
                "name",
                "speed_limit_kph",
                "geom",
                "created_at",
            },
        )
        self.assertEqual(updated["name"], changes["name"])
        self.assertEqual(updated["speed_limit_kph"], changes["speed_limit_kph"])
        self.assertEqual(updated["geom"], changes["geom"])
        self.assertEqual(
            updated["created_at"],
            road["created_at"],
        )

        self.assertEqual(
            self.call("GET", url, 200),
            updated,
        )

        # Optional database fields can be explicitly cleared.
        cleared = self.call(
            "PUT",
            url,
            200,
            {
                "speed_limit_kph": None,
            },
        )

        # PUT response should omit is_oneway and direction (rubric example)
        self.assertEqual(
            set(cleared),
            {
                "road_id",
                "name",
                "speed_limit_kph",
                "geom",
                "created_at",
            },
        )
        self.assertIsNone(cleared["speed_limit_kph"])
        self.assertEqual(
            cleared["geom"],
            new_geom,
        )

        self.assertEqual(
            self.call("GET", url, 200),
            cleared,
        )

    # -------------------------------------------------------
    # 55. PUT: Invalid updates and atomicity
    # -------------------------------------------------------

    def test_55_road_invalid_updates_are_atomic(self):
        road = self.new_road_segment()

        url = f"{RS}/{road['road_id']}"

        before = self.call(
            "GET",
            url,
            200,
        )

        invalid_updates = {
            "empty patch": {},

            "null name": {
                "name": None,
            },

            "empty name": {
                "name": "",
            },

            "whitespace name": {
                "name": "  ",
            },

            "null geometry": {
                "geom": None,
            },

            "negative speed": {
                "speed_limit_kph": -1,
            },

            "fractional speed": {
                "speed_limit_kph": 60.5,
            },

            "invalid direction": {
                "direction": "backward",
            },

            "invalid direction value": {
                "direction": "north",
            },

            "wrong geometry type": {
                "geom": point(),
            },

            "one coordinate": {
                "geom": self.road_line(
                    (-65.5, 18.4),
                ),
            },

            "unknown field": {
                "lanes": 3,
            },

            "valid fields mixed with invalid geometry": {
                "name": "MUST NOT BE SAVED",
                "speed_limit_kph": 0,
                "geom": {
                    "type": "LineString",
                    "coordinates": [],
                },
            },
        }

        for label, changes in invalid_updates.items():
            with self.subTest(case=label):
                self.call(
                    "PUT",
                    url,
                    400,
                    changes,
                    detail="Malformed JSON or empty patch payload.",
                )

                self.assertEqual(
                    self.call("GET", url, 200),
                    before,
                    f"Invalid update mutated Road Segment: {label}",
                )

        self.call(
            "PUT",
            url,
            400,
            raw="{bad JSON",
            detail="Malformed JSON or empty patch payload.",
        )

        self.assertEqual(
            self.call("GET", url, 200),
            before,
            "Malformed JSON modified the original record.",
        )

        # A nonexistent road must not be created by an update.
        self.call(
            "PUT",
            f"{RS}/{MISSING}",
            404,
            {
                "speed_limit_kph": 50,
            },
            detail="road_id does not exist.",
        )

    # -------------------------------------------------------
    # 56. GeoJSON: Exact FeatureCollection contract
    # -------------------------------------------------------

    def test_56_road_geojson_exact_feature_collection_contract(self):
        token = "GeoJSONRoad" + uuid.uuid4().hex[:10]

        road = self.new_road_segment(
            name=token,
        )

        url = (
            f"{RS}/geojson?"
            + urlencode({"name": token})
        )

        request = Request(url, method="GET")

        with urlopen(request, timeout=15) as response:
            self.assertEqual(response.status, 200)

            self.assertTrue(
                response.headers.get("Content-Type", "").startswith(
                    "application/geo+json"
                )
            )

            data = json.loads(
                response.read()
            )

        self.assertEqual(
            set(data),
            {
                "type",
                "count",
                "limit",
                "offset",
                "features",
            },
        )

        self.assertEqual(
            data["type"],
            "FeatureCollection",
        )

        self.assertEqual(data["count"], 1)
        self.assertEqual(data["limit"], 15000)
        self.assertEqual(data["offset"], 0)

        self.assertEqual(len(data["features"]), 1)

        feature = data["features"][0]

        self.assertEqual(
            set(feature),
            {
                "type",
                "geometry",
                "properties",
            },
        )

        self.assertEqual(
            feature["type"],
            "Feature",
        )

        self.assertEqual(
            feature["geometry"],
            road["geom"],
        )

        expected_properties = {
            key: road[key]
            for key in (
                "road_id",
                "name",
                "speed_limit_kph",
                "is_oneway",
                "direction",
                "created_at",
            )
        }

        self.assertEqual(
            feature["properties"],
            expected_properties,
        )

    # -------------------------------------------------------
    # 57. GeoJSON: Filters and pagination
    # -------------------------------------------------------

    def test_57_road_geojson_filters_and_count_before_pagination(self):
        token = "GeoFilter" + uuid.uuid4().hex[:10]

        slow = self.new_road_segment(
            name=f"{token} Slow",
            speed_limit_kph=30,
        )

        fast = self.new_road_segment(
            name=f"{token} Fast",
            speed_limit_kph=70,
        )

        filtered = self.call(
            "GET",
            f"{RS}/geojson",
            200,
            params={
                "name": token.lower(),
                "min_speed_kph": 40,
                "max_speed_kph": 80,
            },
        )

        self.assertEqual(filtered["count"], 1)

        self.assertEqual(
            [
                feature["properties"]["road_id"]
                for feature in filtered["features"]
            ],
            [fast["road_id"]],
        )

        paginated = self.call(
            "GET",
            f"{RS}/geojson",
            200,
            params={
                "name": token,
                "limit": 1,
                "offset": 1,
            },
        )

        self.assertEqual(paginated["count"], 2)
        self.assertEqual(paginated["limit"], 1)
        self.assertEqual(paginated["offset"], 1)

        self.assertEqual(
            len(paginated["features"]),
            1,
        )

        self.assertEqual(
            paginated["features"][0]["properties"]["road_id"],
            fast["road_id"],
        )

        zero = self.call(
            "GET",
            f"{RS}/geojson",
            200,
            params={
                "name": token,
                "limit": 0,
            },
        )

        self.assertEqual(zero["features"], [])
        self.assertEqual(zero["count"], 2)

    # -------------------------------------------------------
    # 58. GeoJSON: Exact filter and validation errors
    # -------------------------------------------------------

    def test_58_road_geojson_invalid_filter_matrix(self):
        invalid_filters = [
            {
                "params": {"bbox": "invalid,bbox"},
                "status": 422,
                "detail": "A query parameter fails type or range validation.",
            },
            {
                "params": {"bbox": "-65.4,18.3,-65.6,18.5"},
                "status": 422,
                "detail": "A query parameter fails type or range validation.",
            },
            {
                "params": {
                    "min_speed_kph": 80,
                    "max_speed_kph": 40,
                },
                "status": 400,
                "detail": "Invalid or inconsistent filter values.",
            },
            {
                "params": {
                    "limit": -1,
                },
                "status": 422,
                "detail": "A query parameter fails type or range validation.",
            },
            {
                "params": {
                    "limit": "many",
                },
                "status": 422,
                "detail": "A query parameter fails type or range validation.",
            },
            {
                "params": {
                    "offset": "x",
                },
                "status": 422,
                "detail": "A query parameter fails type or range validation.",
            },
            {
                "params": {
                    "min_speed_kph": "slow",
                },
                "status": 422,
                "detail": "A query parameter fails type or range validation.",
            },
            {
                "params": {
                    "max_speed_kph": -10,
                },
                "status": 422,
                "detail": "A query parameter fails type or range validation.",
            },
        ]

        for case in invalid_filters:
            with self.subTest(params=case["params"]):
                self.call(
                    "GET",
                    f"{RS}/geojson",
                    case["status"],
                    params=case["params"],
                    detail=case["detail"],
                )

    # -------------------------------------------------------
    # 59. DELETE: Exact response and repeated deletion
    # -------------------------------------------------------

    def test_59_road_delete_exact_contract_and_repeated_delete(self):
        road = self.new_road_segment()

        url = f"{RS}/{road['road_id']}"

        deleted = self.call(
            "DELETE",
            url,
            200,
        )

        self.assertEqual(
            deleted,
            {
                "message": "Road segment deleted successfully.",
                "road_id": road["road_id"],
            },
        )

        self.call(
            "GET",
            url,
            404,
            detail="road_id does not exist.",
        )

        self.call(
            "DELETE",
            url,
            404,
            detail="road_id does not exist.",
        )

    # -------------------------------------------------------
    # 60. Database integrity: Seed record preservation
    # -------------------------------------------------------

    def test_60_road_seed_record_unchanged_by_other_operations(self):
        baseline_list = self.call(
            "GET",
            RS,
            200,
            params={
                "limit": 1,
                "offset": 0,
            },
        )

        self.assertTrue(baseline_list["items"])

        seed_id = baseline_list["items"][0]["road_id"]

        seed_url = f"{RS}/{seed_id}"

        original = self.call(
            "GET",
            seed_url,
            200,
        )

        temporary = self.new_road_segment()

        self.call(
            "PUT",
            f"{RS}/{temporary['road_id']}",
            200,
            {
                "name": "Temporary Updated Road",
                "speed_limit_kph": 100,
                "direction": "both",
                "is_oneway": False,
            },
        )

        self.assertEqual(
            self.call("GET", seed_url, 200),
            original,
            "Creating/updating a different road modified a seeded Road Segment.",
        )

    # -------------------------------------------------------
    # 61. Security: SQL injection-like filter values
    # -------------------------------------------------------

    def test_61_road_sql_injection_like_name_is_treated_as_data(self):
        suspicious = (
            "' OR 1=1 -- "
            + uuid.uuid4().hex
        )

        result = self.call(
            "GET",
            RS,
            200,
            params={
                "name": suspicious,
                "limit": 20,
            },
        )

        self.assertEqual(result["count"], 0)
        self.assertEqual(result["items"], [])

        # The collection must still contain its original records.
        total = self.call(
            "GET",
            RS,
            200,
            params={
                "limit": 0,
            },
        )

        self.assertGreater(total["count"], 0)

    # -------------------------------------------------------
    # 62-69. Identity sequences: generated IDs are never reused
    # -------------------------------------------------------

    def _sequence_vehicle_body(self):
        return {
            "vehicle_type_id": self.seed_vehicle["vehicle_type_id"],
            "vehicle_status_id": self.seed_vehicle["vehicle_status_id"],
            "plate_number": "IDSEQ-" + uuid.uuid4().hex[:12],
            "make": "Sequence",
            "model": "Test",
            "year": 2024,
        }

    def test_62_driver_ids_are_not_reused_after_delete(self):
        first = self.call("POST", D, 201, {
            "first_name": "Sequence",
            "last_name": "Driver",
            "license_number": "IDSEQ-" + uuid.uuid4().hex[:14],
            "hired_at": START,
        })

        first_url = f"{D}/{first['driver_id']}"
        self.resources.append(first_url)
        self.call("DELETE", first_url, 200)
        self.assertEqual(http("GET", first_url)[0], 404)

        second = self.call("POST", D, 201, {
            "first_name": "Sequence",
            "last_name": "Driver",
            "license_number": "IDSEQ-" + uuid.uuid4().hex[:14],
            "hired_at": START,
        })

        second_url = f"{D}/{second['driver_id']}"
        self.resources.append(second_url)

        self.assertEqual(second["driver_id"], first["driver_id"] + 1)
        self.call("DELETE", second_url, 200)

    def test_63_vehicle_ids_are_not_reused_after_delete(self):
        first = self.call("POST", V, 201, self._sequence_vehicle_body())

        first_url = f"{V}/{first['vehicle_id']}"
        self.resources.append(first_url)
        self.call("DELETE", first_url, 200)
        self.assertEqual(http("GET", first_url)[0], 404)

        second = self.call("POST", V, 201, self._sequence_vehicle_body())

        second_url = f"{V}/{second['vehicle_id']}"
        self.resources.append(second_url)

        self.assertEqual(second["vehicle_id"], first["vehicle_id"] + 1)
        self.call("DELETE", second_url, 200)

    def test_64_assignment_ids_are_not_reused_after_delete(self):
        vehicle = self.new_vehicle()
        driver = self.new_driver()

        body = {
            "vehicle_id": vehicle["vehicle_id"],
            "driver_id": driver["driver_id"],
            "assigned_from": START,
            "assigned_to": None,
        }

        first = self.call("POST", A, 201, dict(body))

        first_url = f"{A}/{first['assignment_id']}"
        self.resources.append(first_url)
        self.call("DELETE", first_url, 200)
        self.assertEqual(http("GET", first_url)[0], 404)

        second = self.call("POST", A, 201, dict(body))

        second_url = f"{A}/{second['assignment_id']}"
        self.resources.append(second_url)

        self.assertEqual(
            second["assignment_id"], first["assignment_id"] + 1
        )
        self.call("DELETE", second_url, 200)

    def test_65_ping_ids_are_not_reused_after_delete(self):
        vehicle = self.new_vehicle()

        body = {
            "vehicle_id": vehicle["vehicle_id"],
            "ts": START,
            "geom": point(),
            "speed_kph": 42.8,
            "heading_deg": 185.4,
        }

        first = self.call("POST", P, 201, dict(body))

        first_url = f"{P}/{first['ping_id']}"
        self.resources.append(first_url)
        self.call("DELETE", first_url, 200)
        self.assertEqual(http("GET", first_url)[0], 404)

        body["ts"] = END
        second = self.call("POST", P, 201, dict(body))

        second_url = f"{P}/{second['ping_id']}"
        self.resources.append(second_url)

        self.assertEqual(second["ping_id"], first["ping_id"] + 1)
        self.call("DELETE", second_url, 200)

    def test_66_trip_ids_are_not_reused_after_delete(self):
        vehicle = self.new_vehicle()

        body = {
            "vehicle_id": vehicle["vehicle_id"],
            "start_ts": START,
            "end_ts": END,
            "start_geom": point(-65.51, 18.41),
            "end_geom": point(-65.49, 18.42),
            "distance_km": 6.7,
        }

        first = self.call("POST", T, 201, dict(body))

        first_url = f"{T}/{first['trip_id']}"
        self.resources.append(first_url)
        self.call("DELETE", first_url, 200)
        self.assertEqual(http("GET", first_url)[0], 404)

        second = self.call("POST", T, 201, dict(body))

        second_url = f"{T}/{second['trip_id']}"
        self.resources.append(second_url)

        self.assertEqual(second["trip_id"], first["trip_id"] + 1)
        self.call("DELETE", second_url, 200)

    def test_67_parking_ids_are_not_reused_after_delete(self):
        first = self.call("POST", PA, 201, {
            "name": "Sequence Parking " + uuid.uuid4().hex,
            "capacity": 30,
            "geom": self.parking_polygon(),
        })

        first_url = f"{PA}/{first['parking_area_id']}"
        self.resources.append(first_url)
        self.call("DELETE", first_url, 200)
        self.assertEqual(http("GET", first_url)[0], 404)

        second = self.call("POST", PA, 201, {
            "name": "Sequence Parking " + uuid.uuid4().hex,
            "capacity": 30,
            "geom": self.parking_polygon(),
        })

        second_url = f"{PA}/{second['parking_area_id']}"
        self.resources.append(second_url)

        self.assertEqual(
            second["parking_area_id"], first["parking_area_id"] + 1
        )
        self.call("DELETE", second_url, 200)

    def test_68_road_ids_are_not_reused_after_delete(self):
        def body():
            return {
                "name": "Sequence Road " + uuid.uuid4().hex,
                "speed_limit_kph": 60,
                "is_oneway": True,
                "direction": "forward",
                "geom": self.road_line(
                    (-65.55, 18.38),
                    (-65.50, 18.40),
                    (-65.45, 18.42),
                ),
            }

        first = self.call("POST", RS, 201, body())

        first_url = f"{RS}/{first['road_id']}"
        self.resources.append(first_url)
        self.call("DELETE", first_url, 200)
        self.assertEqual(http("GET", first_url)[0], 404)

        second = self.call("POST", RS, 201, body())

        second_url = f"{RS}/{second['road_id']}"
        self.resources.append(second_url)

        self.assertEqual(second["road_id"], first["road_id"] + 1)
        self.call("DELETE", second_url, 200)

    def test_69_failed_insert_consumes_sequence_value(self):
        first = self.call("POST", V, 201, self._sequence_vehicle_body())

        first_url = f"{V}/{first['vehicle_id']}"
        self.resources.append(first_url)
        self.call("DELETE", first_url, 200)

        self.call("POST", V, 409, {
            "vehicle_type_id": self.seed_vehicle["vehicle_type_id"],
            "vehicle_status_id": self.seed_vehicle["vehicle_status_id"],
            "plate_number": self.seed_vehicle["plate_number"],
            "make": "Sequence",
            "model": "Test",
            "year": 2024,
        }, detail="plate_number already exists.")

        second = self.call("POST", V, 201, self._sequence_vehicle_body())

        second_url = f"{V}/{second['vehicle_id']}"
        self.resources.append(second_url)

        self.assertEqual(second["vehicle_id"], first["vehicle_id"] + 2)
        self.call("DELETE", second_url, 200)

    # -------------------------------------------------------
    # Phase III - Authentication integration tests
    # -------------------------------------------------------

    @staticmethod
    def auth_database(action, email=None, user_id=None, token_case=None):
        """Access ONLY the isolated test database for verification/cleanup.

        Authentication accounts do not have a public DELETE endpoint, so
        tests use the backend-test container to remove only their own users.
        The database identity and the test-email namespace are rechecked.
        """
        script = r"""
import json
import os
import sys
from backend.config.dbconfig import (
    initialize_connection_pool, get_db_connection, close_connection_pool
)

args = json.load(sys.stdin)
action = args['action']
email = args.get('email')
user_id = args.get('user_id')

if os.environ.get('APP_ENV') != 'test' or os.environ.get('DB_NAME') != 'cartracking_test':
    raise RuntimeError('Refusing authentication database operation outside test env')

if action != 'token':
    if not isinstance(email, str) or not email.startswith('e2e-auth-') or not email.endswith('@example.com'):
        raise RuntimeError('Refusing authentication database operation for non-test email')

initialize_connection_pool()
try:
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute('SELECT current_database()')
            if cur.fetchone()[0] != 'cartracking_test':
                raise RuntimeError('Refusing authentication operation on non-test database')
            if action == 'lookup':
                cur.execute(
                    'SELECT user_id, email, password_hash, is_active '
                    'FROM public.app_user WHERE email = %s', (email,)
                )
                row = cur.fetchone()
                print(json.dumps({
                    'user_id': row[0], 'email': row[1],
                    'password_hash': row[2], 'is_active': row[3]
                } if row else None))
            elif action == 'deactivate':
                if not isinstance(user_id, int) or user_id < 1:
                    raise RuntimeError('Invalid test user ID')
                cur.execute(
                    'UPDATE public.app_user SET is_active = FALSE '
                    'WHERE user_id = %s AND email = %s RETURNING user_id',
                    (user_id, email)
                )
                print(json.dumps({'changed': cur.rowcount}))
            elif action == 'delete':
                if not isinstance(user_id, int) or user_id < 1:
                    raise RuntimeError('Invalid test user ID')
                cur.execute(
                    'DELETE FROM public.app_user '
                    'WHERE user_id = %s AND email = %s RETURNING user_id',
                    (user_id, email)
                )
                print(json.dumps({'deleted': cur.rowcount}))
            elif action == 'token':
                import jwt
                from datetime import datetime, timedelta, timezone
                from backend.security.tokens import get_secret, ISSUER, AUDIENCE
                now = datetime.now(timezone.utc)
                payload = {
                    'sub': str(user_id), 'iss': ISSUER,
                    'aud': AUDIENCE if args['token_case'] == 'expired' else 'wrong-audience',
                    'iat': now - timedelta(hours=2),
                    'exp': now - timedelta(hours=1) if args['token_case'] == 'expired' else now + timedelta(minutes=5),
                    'type': 'access'
                }
                print(json.dumps({'token': jwt.encode(payload, get_secret(), algorithm='HS256')}))
            else:
                raise RuntimeError('Unknown authentication test database action')
finally:
    close_connection_pool()
"""
        result = subprocess.run(
            [
                "docker", "compose", "--profile", "test", "exec", "-T",
                "backend-test", "python", "-c", script,
            ],
            input=json.dumps({
                "action": action,
                "email": email,
                "user_id": user_id,
                "token_case": token_case,
            }),
            capture_output=True,
            text=True,
            timeout=35,
        )
        if result.returncode != 0:
            raise RuntimeError(
                "Authentication database test helper failed: " + result.stderr[-1200:]
            )
        return json.loads(result.stdout.strip())

    def register_auth_user(self, password="Strong authentication test password 123!"):
        """Register a unique account and arrange guaranteed per-test cleanup."""
        email = "e2e-auth-" + uuid.uuid4().hex + "@example.com"
        registered = self.call(
            "POST", AUTH + "/register", 201,
            {"email": email, "password": password},
        )
        user_id = registered["user_id"]
        # Register cleanup before assertions, so failures still delete the user.
        self.addCleanup(self.remove_auth_user, email, user_id)
        return registered, password

    def remove_auth_user(self, email, user_id):
        result = self.auth_database("delete", email, user_id)
        self.assertEqual(result["deleted"], 1, "Authentication test account cleanup failed")

    def test_70_auth_register_persistence_and_hash(self):
        user, password = self.register_auth_user()
        self.assertEqual(set(user), {"user_id", "email", "created_at", "is_active"})
        self.assertTrue(user["is_active"])
        self.assertGreater(user["user_id"], 0)
        self.assertTrue(user["created_at"])

        stored = self.auth_database("lookup", user["email"])
        self.assertEqual(stored["user_id"], user["user_id"])
        self.assertEqual(stored["email"], user["email"])
        self.assertTrue(stored["is_active"])
        self.assertTrue(stored["password_hash"].startswith("$argon2id$"))
        self.assertNotEqual(stored["password_hash"], password)
        self.assertNotIn("password_hash", user)

    def test_71_auth_duplicate_and_email_normalization(self):
        user, password = self.register_auth_user()
        duplicate = self.call(
            "POST", AUTH + "/register", 409,
            {"email": "  " + user["email"].upper() + "  ", "password": password},
            detail="Email is already registered.",
        )
        self.assertEqual(duplicate, {"detail": "Email is already registered."})
        stored = self.auth_database("lookup", user["email"])
        self.assertEqual(stored["user_id"], user["user_id"])

    def test_72_auth_login_me_and_inactive_account(self):
        user, password = self.register_auth_user()
        login = self.call("POST", AUTH + "/login", 200, {
            "email": user["email"].upper(), "password": password,
        })
        self.assertEqual(login["token_type"], "bearer")
        self.assertEqual(login["expires_in"], 1800)
        token = login["access_token"]
        self.assertIsInstance(token, str)
        self.assertEqual(len(token.split(".")), 3)

        headers = {"Authorization": "Bearer " + token}
        me = self.call("GET", AUTH + "/me", 200, headers=headers)
        self.assertEqual(me, user)

        changed = self.auth_database("deactivate", user["email"], user["user_id"])
        self.assertEqual(changed["changed"], 1)
        self.call(
            "GET", AUTH + "/me", 401, headers=headers,
            detail="Invalid or expired authentication token.",
        )
        self.call(
            "POST", AUTH + "/login", 401,
            {"email": user["email"], "password": password},
            detail="Invalid email or password.",
        )

    def test_73_auth_invalid_inputs_and_credentials(self):
        user, password = self.register_auth_user()
        for body in (
            {"email": "not-an-email", "password": password},
            {"email": user["email"], "password": "short"},
            {"email": user["email"], "password": password, "is_active": True},
            {"email": None, "password": password},
        ):
            with self.subTest(body=body):
                self.call("POST", AUTH + "/register", 422, body)

        for credentials in (
            {"email": user["email"], "password": "incorrect"},
            {"email": "unknown-" + uuid.uuid4().hex + "@example.com", "password": password},
        ):
            with self.subTest(credentials=credentials):
                self.call(
                    "POST", AUTH + "/login", 401, credentials,
                    detail="Invalid email or password.",
                )
        self.call("GET", AUTH + "/me", 401, detail="Not authenticated.")
        self.call(
            "GET", AUTH + "/me", 401,
            headers={"Authorization": "Bearer invalid.token.value"},
            detail="Invalid or expired authentication token.",
        )
        self.assertEqual(self.auth_database("lookup", user["email"])["user_id"], user["user_id"])

    def test_74_auth_expired_and_wrong_audience_tokens(self):
        user, _ = self.register_auth_user()
        for token_case in ("expired", "wrong-audience"):
            with self.subTest(token_case=token_case):
                token = self.auth_database(
                    "token", user_id=user["user_id"], token_case=token_case
                )["token"]
                self.call(
                    "GET", AUTH + "/me", 401,
                    headers={"Authorization": "Bearer " + token},
                    detail="Invalid or expired authentication token.",
                )

    def test_75_auth_openapi_and_request_contracts(self):
        spec = self.call("GET", ROOT + "/openapi.json", 200)
        required = {
            "/api/v1/auth/register": ("post", "201"),
            "/api/v1/auth/login": ("post", "200"),
            "/api/v1/auth/me": ("get", "200"),
        }
        for path, (method, expected_status) in required.items():
            with self.subTest(path=path):
                operation = spec["paths"][path][method]
                self.assertIn(expected_status, operation["responses"])
                self.assertIn("Authentication", operation["tags"])

        self.call("POST", AUTH + "/register", 400, raw="{broken")
        self.call("POST", AUTH + "/login", 400, raw="{broken")

    # -------------------------------------------------------
    # Phase III - Issue #42: Parking and Road GeoJSON extensions
    # -------------------------------------------------------

    def test_76_parking_geojson_contract_and_polygon_properties(self):
        token = "GeoParking" + uuid.uuid4().hex[:12]
        created = self.new_parking(name=token, capacity=37)
        url = PA + "/geojson"

        data = self.call("GET", url, 200, params={"name": token})
        self.assertEqual(
            set(data), {"type", "count", "limit", "offset", "features"}
        )
        self.assertEqual(data["type"], "FeatureCollection")
        self.assertEqual((data["count"], data["limit"], data["offset"]), (1, 100, 0))
        self.assertEqual(len(data["features"]), 1)
        feature = data["features"][0]
        self.assertEqual(set(feature), {"type", "geometry", "properties"})
        self.assertEqual(feature["type"], "Feature")
        self.assert_polygon_equal(feature["geometry"], created["geom"])
        self.assertEqual(
            feature["properties"],
            {key: created[key] for key in (
                "parking_area_id", "name", "capacity", "created_at"
            )},
        )
        self.assertNotIn("geom", feature["properties"])

        # Existing Phase II list response must remain geometry-free.
        old_list = self.call("GET", PA, 200, params={"name": token})
        self.assertEqual(old_list["count"], 1)
        self.assertNotIn("geom", old_list["items"][0])
        self.assertEqual(
            self.call("GET", f"{PA}/{created['parking_area_id']}", 200),
            created,
        )

    def test_77_parking_geojson_pagination_and_empty_pages(self):
        token = "GeoPage" + uuid.uuid4().hex[:12]
        created = [self.new_parking(name=f"{token} {i}") for i in range(3)]
        expected_ids = sorted(item["parking_area_id"] for item in created)
        url = PA + "/geojson"
        pages = [
            self.call("GET", url, 200, params={
                "name": token, "limit": 1, "offset": i,
            })
            for i in range(4)
        ]
        self.assertEqual([page["count"] for page in pages], [3] * 4)
        self.assertEqual(
            [page["features"][0]["properties"]["parking_area_id"] for page in pages[:3]],
            expected_ids,
        )
        self.assertEqual(pages[3]["features"], [])
        zero = self.call("GET", url, 200, params={"name": token, "limit": 0})
        self.assertEqual(zero["features"], [])
        self.assertEqual(zero["count"], 3)
        self.assertEqual(zero["limit"], 0)

    def test_78_parking_geojson_bbox_intersection_and_combined_name(self):
        token = "GeoSpatialPark" + uuid.uuid4().hex[:10]
        inside = self.new_parking(
            name=token + " Inside", geom=self.parking_polygon(100, 20)
        )
        outside = self.new_parking(
            name=token + " Outside", geom=self.parking_polygon(102, 22)
        )
        self.new_parking(name="Unrelated " + uuid.uuid4().hex,
                         geom=self.parking_polygon(100.002, 20.002))
        url = PA + "/geojson"
        touching = self.call("GET", url, 200, params={
            "name": token.lower(),
            "bbox": "100.01,20.001,100.02,20.009",
        })
        self.assertEqual(touching["count"], 1)
        self.assertEqual(
            [f["properties"]["parking_area_id"] for f in touching["features"]],
            [inside["parking_area_id"]],
        )
        self.assertNotEqual(inside["parking_area_id"], outside["parking_area_id"])
        no_match = self.call("GET", url, 200, params={
            "name": token, "bbox": "100.011,20.001,100.02,20.009"
        })
        self.assertEqual(no_match["count"], 0)
        self.assertEqual(no_match["features"], [])

    def test_79_parking_geojson_null_capacity_and_polygon_hole(self):
        token = "GeoHole" + uuid.uuid4().hex[:12]
        polygon = self.parking_polygon(100, 20, 0.04)
        hole = [
            [100.01, 20.01], [100.01, 20.02], [100.02, 20.02],
            [100.02, 20.01], [100.01, 20.01],
        ]
        polygon["coordinates"].append(hole)
        created = self.new_parking(name=token, capacity=None, geom=polygon)
        result = self.call("GET", PA + "/geojson", 200, params={"name": token})
        self.assertEqual(result["count"], 1)
        feature = result["features"][0]
        self.assertIsNone(feature["properties"]["capacity"])
        self.assert_polygon_equal(feature["geometry"], created["geom"])
        self.assertEqual(len(feature["geometry"]["coordinates"]), 2)

    def test_80_parking_geojson_invalid_parameters(self):
        cases = [
            {"limit": -1}, {"offset": -1}, {"limit": "x"},
            {"offset": "1.5"}, {"bbox": ""}, {"bbox": "bad"},
            {"bbox": "nan,20,101,21"},
            {"bbox": "100,20,100,21"},
            {"bbox": "101,20,100,21"},
            {"bbox": "100,-91,101,-90"},
        ]
        for params in cases:
            with self.subTest(params=params):
                self.call("GET", PA + "/geojson", 400, params=params,
                          detail="Invalid query parameter values.")

    def test_81_road_geojson_bbox_includes_crossing_lines(self):
        token = "GeoCrossing" + uuid.uuid4().hex[:12]
        crossing = self.new_road_segment(
            name=token + " Crosses",
            geom=self.road_line((100, 20), (100.04, 20.04)),
        )
        outside = self.new_road_segment(
            name=token + " Outside",
            geom=self.road_line((102, 22), (102.04, 22.04)),
        )
        bbox = "100.015,20.015,100.025,20.025"
        result = self.call("GET", RS + "/geojson", 200,
                           params={"name": token, "bbox": bbox})
        self.assertEqual(result["count"], 1)
        feature = result["features"][0]
        self.assertEqual(feature["geometry"], crossing["geom"])
        self.assertEqual(feature["geometry"]["type"], "LineString")
        self.assertEqual(feature["properties"]["road_id"], crossing["road_id"])
        self.assertNotEqual(feature["properties"]["road_id"], outside["road_id"])
        self.assertIn("speed_limit_kph", feature["properties"])
        self.assertIn("name", feature["properties"])

        none = self.call("GET", RS + "/geojson", 200, params={
            "name": token, "bbox": "101,20,101.1,20.1"
        })
        self.assertEqual(none["count"], 0)
        self.assertEqual(none["features"], [])

    def test_82_road_geojson_all_filters_and_pagination(self):
        token = "GeoAllFilters" + uuid.uuid4().hex[:10]
        slow = self.new_road_segment(
            name=token + " Slow", speed_limit_kph=30,
            geom=self.road_line((100, 20), (100.01, 20.01)),
        )
        fast = self.new_road_segment(
            name=token + " Fast", speed_limit_kph=70,
            geom=self.road_line((100, 20), (100.01, 20.01)),
        )
        far = self.new_road_segment(
            name=token + " Far", speed_limit_kph=70,
            geom=self.road_line((102, 22), (102.01, 22.01)),
        )
        url = RS + "/geojson"
        result = self.call("GET", url, 200, params={
            "name": token.lower(), "min_speed_kph": 40,
            "max_speed_kph": 80, "bbox": "99.99,19.99,100.02,20.02",
            "limit": 1, "offset": 0,
        })
        self.assertEqual(result["count"], 1)
        self.assertEqual((result["limit"], result["offset"]), (1, 0))
        self.assertEqual(
            [f["properties"]["road_id"] for f in result["features"]],
            [fast["road_id"]],
        )
        self.assertNotIn(slow["road_id"], [f["properties"]["road_id"] for f in result["features"]])
        self.assertNotIn(far["road_id"], [f["properties"]["road_id"] for f in result["features"]])
        zero = self.call("GET", url, 200, params={
            "name": token, "bbox": "99.99,19.99,100.02,20.02",
            "limit": 0,
        })
        self.assertEqual(zero["count"], 2)
        self.assertEqual(zero["features"], [])
        beyond = self.call("GET", url, 200, params={
            "name": token, "bbox": "99.99,19.99,100.02,20.02",
            "limit": 2, "offset": 2,
        })
        self.assertEqual(beyond["count"], 2)
        self.assertEqual(beyond["features"], [])

    @staticmethod
    def issue42_postgis_matching_ids(resource, bbox):
        """Independently query PostGIS via the isolated test backend container.

        This helper is read-only and explicitly refuses non-test environments.
        """
        script = r"""
import json
import os
import sys
from backend.config.dbconfig import (
    initialize_connection_pool, get_db_connection, close_connection_pool,
)
args = json.load(sys.stdin)
if os.environ.get("APP_ENV") != "test" or os.environ.get("DB_NAME") != "cartracking_test":
    raise RuntimeError("Refusing spatial verification outside test database")
resource = args["resource"]
tables = {
    "parking": ("public.parking_area", "parking_area_id"),
    "road": ("public.road_segment", "road_id"),
}
if resource not in tables:
    raise RuntimeError("Unsupported table")
table, key = tables[resource]
bbox = args["bbox"]
if len(bbox) != 4 or not all(isinstance(x, (float, int)) for x in bbox):
    raise RuntimeError("Invalid bbox")
initialize_connection_pool()
try:
    with get_db_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT current_database()")
            if cur.fetchone()[0] != "cartracking_test":
                raise RuntimeError("Unexpected database")
            query = (
                f"SELECT {key} FROM {table} WHERE ST_Intersects("
                "geom, ST_MakeEnvelope(%s,%s,%s,%s,4326)) "
                f"ORDER BY {key}"
            )
            cur.execute(query, bbox)
            print(json.dumps([row[0] for row in cur.fetchall()]))
finally:
    close_connection_pool()
"""
        result = subprocess.run(
            ["docker", "compose", "--profile", "test", "exec", "-T",
             "backend-test", "python", "-c", script],
            input=json.dumps({"resource": resource, "bbox": bbox}),
            capture_output=True, text=True, timeout=35,
        )
        if result.returncode != 0:
            raise RuntimeError(
                "Issue #42 PostGIS verification failed: " + result.stderr[-1200:]
            )
        return json.loads(result.stdout.strip())

    def test_83_postgis_independent_bbox_counts_and_feature_ids(self):
        bbox = [-67.20, 18.15, -67.10, 18.25]
        bbox_text = ",".join(map(str, bbox))
        for resource, url, id_field in (
            ("parking", PA + "/geojson", "parking_area_id"),
            ("road", RS + "/geojson", "road_id"),
        ):
            with self.subTest(resource=resource):
                expected_ids = self.issue42_postgis_matching_ids(resource, bbox)
                page = self.call("GET", url, 200, params={
                    "bbox": bbox_text, "limit": 10, "offset": 0,
                })
                self.assertEqual(page["type"], "FeatureCollection")
                self.assertEqual(page["count"], len(expected_ids))
                self.assertEqual(
                    [feature["properties"][id_field] for feature in page["features"]],
                    expected_ids[:10],
                )

    # -------------------------------------------------------
    # Phase III - Issue #43: Fleet-wide latest vehicle pings
    # -------------------------------------------------------

    @staticmethod
    def issue43_bbox():
        """Isolated test region, away from the Puerto Rico seed records."""
        return "129.9,-40.1,130.1,-39.9"

    def issue43_new_vehicle(self):
        """Create a vehicle with per-test cleanup, even if an assertion fails."""
        vehicle = self.new_vehicle()
        self.addCleanup(self.issue43_delete, f"{V}/{vehicle['vehicle_id']}")
        return vehicle

    def issue43_new_ping(self, vehicle_id, ts=START, geom=None, speed=42.8):
        """Create a ping with per-test cleanup, preserving FK deletion order."""
        payload = {
            "vehicle_id": vehicle_id,
            "ts": ts,
            "geom": geom if geom is not None else point(130.0, -40.0),
            "speed_kph": speed,
            "heading_deg": 0,
        }
        ping = self.call("POST", P, 201, payload)
        self.resources.append(f"{P}/{ping['ping_id']}")
        self.addCleanup(self.issue43_delete, f"{P}/{ping['ping_id']}")
        return ping

    def issue43_delete(self, url):
        status, payload = http("DELETE", url)
        self.assertIn(status, (200, 404), f"Issue #43 cleanup failed: {url} {payload}")

    @staticmethod
    def issue43_feature_by_vehicle(response, vehicle_id):
        matches = [
            feature for feature in response["features"]
            if feature["properties"]["vehicle_id"] == vehicle_id
        ]
        if len(matches) > 1:
            raise AssertionError("Multiple latest-ping features for one vehicle")
        return matches[0] if matches else None

    def test_84_latest_ping_one_per_vehicle_and_count(self):
        url = P + "/latest"
        baseline = self.call("GET", url, 200)
        before = baseline["count"]
        first = self.issue43_new_vehicle()
        second = self.issue43_new_vehicle()
        self.issue43_new_ping(first["vehicle_id"], START)
        self.issue43_new_ping(first["vehicle_id"], END)
        self.issue43_new_ping(second["vehicle_id"], START)
        result = self.call("GET", url, 200, params={"limit": 1000})
        self.assertEqual(result["count"], before + 2)
        ids = [f["properties"]["vehicle_id"] for f in result["features"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertIn(first["vehicle_id"], ids)
        self.assertIn(second["vehicle_id"], ids)
        self.assertEqual(result["count"], len(ids))

    def test_85_latest_ping_timestamp_beats_insertion_order(self):
        vehicle = self.issue43_new_vehicle()
        newest = self.issue43_new_ping(vehicle["vehicle_id"], END)
        old = self.issue43_new_ping(vehicle["vehicle_id"], START)
        response = self.call("GET", P + "/latest", 200, params={"limit": 1000})
        selected = self.issue43_feature_by_vehicle(response, vehicle["vehicle_id"])
        self.assertIsNotNone(selected)
        self.assertEqual(selected["properties"]["ping_id"], newest["ping_id"])
        self.assertEqual(selected["properties"]["ts"], END)
        self.assertNotEqual(selected["properties"]["ping_id"], old["ping_id"])

    def test_86_latest_ping_identical_timestamp_tie_breaker(self):
        vehicle = self.issue43_new_vehicle()
        first = self.issue43_new_ping(vehicle["vehicle_id"], END, point(130, -40))
        second = self.issue43_new_ping(vehicle["vehicle_id"], END, point(132, -42))
        response = self.call("GET", P + "/latest", 200, params={"limit": 1000})
        selected = self.issue43_feature_by_vehicle(response, vehicle["vehicle_id"])
        self.assertIsNotNone(selected)
        self.assertEqual(selected["properties"]["ping_id"], max(
            first["ping_id"], second["ping_id"]
        ))
        self.assertEqual(selected["geometry"], point(132, -42))

    def test_87_latest_outside_bbox_older_inside_is_excluded(self):
        vehicle = self.issue43_new_vehicle()
        older = self.issue43_new_ping(vehicle["vehicle_id"], START, point(130, -40))
        latest = self.issue43_new_ping(vehicle["vehicle_id"], END, point(132, -42))
        boxed = self.call("GET", P + "/latest", 200, params={
            "bbox": self.issue43_bbox(), "limit": 1000,
        })
        self.assertIsNone(self.issue43_feature_by_vehicle(boxed, vehicle["vehicle_id"]))
        self.assertNotIn(older["ping_id"], [
            f["properties"]["ping_id"] for f in boxed["features"]
        ])
        unfiltered = self.call("GET", P + "/latest", 200, params={"limit": 1000})
        self.assertEqual(
            self.issue43_feature_by_vehicle(unfiltered, vehicle["vehicle_id"])
            ["properties"]["ping_id"], latest["ping_id"]
        )

    def test_88_latest_inside_bbox_older_outside_is_included(self):
        vehicle = self.issue43_new_vehicle()
        self.issue43_new_ping(vehicle["vehicle_id"], START, point(132, -42))
        latest = self.issue43_new_ping(vehicle["vehicle_id"], END, point(130, -40))
        boxed = self.call("GET", P + "/latest", 200, params={
            "bbox": self.issue43_bbox(), "limit": 1000,
        })
        selected = self.issue43_feature_by_vehicle(boxed, vehicle["vehicle_id"])
        self.assertIsNotNone(selected)
        self.assertEqual(selected["properties"]["ping_id"], latest["ping_id"])
        self.assertEqual(selected["geometry"], point(130, -40))

    def test_89_latest_bbox_boundary_and_empty_region(self):
        vehicle = self.issue43_new_vehicle()
        latest = self.issue43_new_ping(vehicle["vehicle_id"], END, point(130, -40))
        included = self.call("GET", P + "/latest", 200, params={
            "bbox": "130,-40,130.1,-39.9", "limit": 1000,
        })
        self.assertEqual(
            self.issue43_feature_by_vehicle(included, vehicle["vehicle_id"])
            ["properties"]["ping_id"], latest["ping_id"]
        )
        excluded = self.call("GET", P + "/latest", 200, params={
            "bbox": "130.00001,-40,130.1,-39.9", "limit": 1000,
        })
        self.assertIsNone(self.issue43_feature_by_vehicle(excluded, vehicle["vehicle_id"]))
        empty = self.call("GET", P + "/latest", 200, params={
            "bbox": "-170,-80,-169,-79", "limit": 5,
        })
        self.assertEqual(empty["count"], 0)
        self.assertEqual(empty["features"], [])

    def test_90_latest_geojson_contract_required_fields_nullable_speed(self):
        vehicle = self.issue43_new_vehicle()
        ping = self.issue43_new_ping(vehicle["vehicle_id"], END, point(130, -40), None)
        result = self.call("GET", P + "/latest", 200, params={
            "bbox": self.issue43_bbox(),
        })
        self.assertEqual(set(result), {"type", "count", "limit", "offset", "features"})
        self.assertEqual(result["type"], "FeatureCollection")
        self.assertEqual((result["limit"], result["offset"]), (100, 0))
        selected = self.issue43_feature_by_vehicle(result, vehicle["vehicle_id"])
        self.assertIsNotNone(selected)
        self.assertEqual(set(selected), {"type", "geometry", "properties"})
        self.assertEqual(selected["type"], "Feature")
        self.assertEqual(selected["geometry"], point(130, -40))
        props = selected["properties"]
        self.assertEqual(set(props), {
            "vehicle_id", "plate_number", "ping_id", "ts", "speed_kph",
        })
        self.assertEqual(props["vehicle_id"], vehicle["vehicle_id"])
        self.assertEqual(props["plate_number"], vehicle["plate_number"])
        self.assertEqual(props["ping_id"], ping["ping_id"])
        self.assertEqual(props["ts"], END)
        self.assertIsNone(props["speed_kph"])

    def test_91_latest_pagination_order_count_and_zero_limit(self):
        first = self.issue43_new_vehicle()
        second = self.issue43_new_vehicle()
        self.issue43_new_ping(first["vehicle_id"], END)
        self.issue43_new_ping(second["vehicle_id"], END)
        url = P + "/latest"
        entire = self.call("GET", url, 200, params={"limit": 1000})
        ids = [f["properties"]["vehicle_id"] for f in entire["features"]]
        self.assertEqual(ids, sorted(ids))
        self.assertEqual(entire["count"], len(ids))
        for offset in (0, 1, len(ids) - 1):
            with self.subTest(offset=offset):
                page = self.call("GET", url, 200, params={"limit": 1, "offset": offset})
                self.assertEqual(page["count"], len(ids))
                self.assertEqual(
                    [f["properties"]["vehicle_id"] for f in page["features"]],
                    ids[offset:offset + 1],
                )
        zero = self.call("GET", url, 200, params={"limit": 0})
        self.assertEqual(zero["count"], len(ids))
        self.assertEqual(zero["features"], [])
        beyond = self.call("GET", url, 200, params={
            "limit": 5, "offset": len(ids) + 5,
        })
        self.assertEqual(beyond["count"], len(ids))
        self.assertEqual(beyond["features"], [])

    def test_92_latest_invalid_query_parameter_matrix(self):
        cases = (
            {"limit": -1}, {"offset": -1},
            {"limit": "abc"}, {"offset": "2.5"},
            {"limit": "-0"}, {"limit": "1e2"},
            {"bbox": ""}, {"bbox": "130,-40,131"},
            {"bbox": "x,-40,131,-39"},
            {"bbox": "nan,-40,131,-39"},
            {"bbox": "130,-40,inf,-39"},
            {"bbox": "131,-40,130,-39"},
            {"bbox": "130,-39,131,-40"},
            {"bbox": "130,-40,130,-39"},
            {"bbox": "180.1,-40,181,-39"},
            {"bbox": "130,-91,131,-90"},
        )
        for params in cases:
            with self.subTest(params=params):
                self.call("GET", P + "/latest", 400, params=params,
                          detail="Invalid query parameter values.")

    @staticmethod
    def issue43_postgis_latest_ids(bbox=None):
        """Read-only independent SQL verification against isolated PostGIS."""
        script = r'''
import json
import os
import sys
from backend.config.dbconfig import (
    initialize_connection_pool, get_db_connection, close_connection_pool,
)
bbox = json.load(sys.stdin)
if os.environ.get("APP_ENV") != "test" or os.environ.get("DB_NAME") != "cartracking_test":
    raise RuntimeError("Refusing non-test database")
initialize_connection_pool()
try:
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute("SELECT current_database()")
            if cursor.fetchone()[0] != "cartracking_test":
                raise RuntimeError("Unexpected database")
            query = """
                WITH latest AS (
                    SELECT DISTINCT ON (lp.vehicle_id)
                        lp.vehicle_id, lp.ping_id, lp.geom
                    FROM public.location_ping lp
                    ORDER BY lp.vehicle_id, lp.ts DESC, lp.ping_id DESC
                )
                SELECT latest.vehicle_id, latest.ping_id
                FROM latest JOIN public.vehicle v USING (vehicle_id)
            """
            args = []
            if bbox is not None:
                query += " WHERE ST_Intersects(latest.geom, ST_MakeEnvelope(%s,%s,%s,%s,4326))"
                args.extend(bbox)
            query += " ORDER BY latest.vehicle_id"
            cursor.execute(query, args)
            print(json.dumps(cursor.fetchall()))
finally:
    close_connection_pool()
'''
        result = subprocess.run(
            ["docker", "compose", "--profile", "test", "exec", "-T",
             "backend-test", "python", "-c", script],
            input=json.dumps(bbox), capture_output=True, text=True, timeout=40,
        )
        if result.returncode != 0:
            raise RuntimeError("Independent latest-ping SQL verification failed: "
                               + result.stderr[-1600:])
        return json.loads(result.stdout.strip())

    def test_93_latest_independent_postgis_selection_and_bbox(self):
        vehicle = self.issue43_new_vehicle()
        older = self.issue43_new_ping(vehicle["vehicle_id"], START, point(130, -40))
        newest = self.issue43_new_ping(vehicle["vehicle_id"], END, point(132, -42))
        for bbox_text, bbox_array in (
            (None, None),
            (self.issue43_bbox(), [129.9, -40.1, 130.1, -39.9]),
        ):
            with self.subTest(bbox=bbox_text):
                expected = self.issue43_postgis_latest_ids(bbox_array)
                params = {"limit": 1000}
                if bbox_text is not None:
                    params["bbox"] = bbox_text
                result = self.call("GET", P + "/latest", 200, params=params)
                actual = [[f["properties"]["vehicle_id"],
                           f["properties"]["ping_id"]] for f in result["features"]]
                self.assertEqual(result["count"], len(expected))
                self.assertEqual(actual, expected)
                if bbox_text is not None:
                    self.assertNotIn([vehicle["vehicle_id"], older["ping_id"]], actual)
                else:
                    self.assertIn([vehicle["vehicle_id"], newest["ping_id"]], actual)

    def test_94_latest_no_ping_vehicle_and_legacy_endpoints_unchanged(self):
        no_ping_vehicle = self.issue43_new_vehicle()
        vehicle = self.issue43_new_vehicle()
        first = self.issue43_new_ping(vehicle["vehicle_id"], START, point(130, -40))
        latest = self.issue43_new_ping(vehicle["vehicle_id"], END, point(132, -42))
        result = self.call("GET", P + "/latest", 200, params={"limit": 1000})
        self.assertIsNone(self.issue43_feature_by_vehicle(
            result, no_ping_vehicle["vehicle_id"]
        ))
        self.assertEqual(
            self.issue43_feature_by_vehicle(result, vehicle["vehicle_id"])
            ["properties"]["ping_id"], latest["ping_id"]
        )
        legacy = self.call("GET", P, 200, params={
            "vehicle_id": vehicle["vehicle_id"], "limit": 10,
        })
        self.assertEqual(legacy["count"], 2)
        self.assertEqual({r["ping_id"] for r in legacy["items"]},
                         {first["ping_id"], latest["ping_id"]})
        history = self.call("GET", f"{V}/{vehicle['vehicle_id']}/pings", 200)
        self.assertEqual(history["count"], 2)
        self.assertEqual([r["ping_id"] for r in history["items"]],
                         [first["ping_id"], latest["ping_id"]])
        current = self.call("GET", f"{V}/{vehicle['vehicle_id']}/current-location", 200)
        self.assertEqual(current["vehicle_id"], vehicle["vehicle_id"])
        self.assertEqual(current["last_ts"], END)
        self.assertEqual(current["last_geom"], point(132, -42))
        self.assertIsNone(self.call(
            "GET", f"{V}/{no_ping_vehicle['vehicle_id']}/current-location", 204
        ))

    def test_95_vehicle_breadcrumb_history_trip_association_and_validation(self):
        vehicle = self.new_vehicle()
        vehicle_id = vehicle["vehicle_id"]

        trip = self.new_trip(
            vehicle_id,
            "2032-05-20T12:00:00Z",
            "2032-05-20T13:00:00Z",
        )

        # Insert records out of chronological order and add two records
        # outside the selected interval.
        self.new_ping(vehicle_id, "2032-05-20T11:59:59Z")
        later = self.new_ping(vehicle_id, "2032-05-20T12:45:00Z")
        earlier = self.new_ping(vehicle_id, "2032-05-20T12:15:00Z")
        self.new_ping(vehicle_id, "2032-05-20T13:00:01Z")

        url = f"{V}/{vehicle_id}/breadcrumb"
        interval = {
            "from_ts": "2032-05-20T12:00:00Z",
            "to_ts": "2032-05-20T13:00:00Z",
        }

        result = self.call(
            "GET",
            url,
            200,
            params={**interval, "limit": 10, "offset": 0},
        )

        self.assertEqual(
            set(result),
            {"vehicle_id", "trip_id", "items", "limit", "offset", "count"},
        )
        self.assertEqual(result["vehicle_id"], vehicle_id)
        self.assertEqual(result["trip_id"], trip["trip_id"])
        self.assertEqual(result["count"], 2)
        self.assertEqual(
            [item["ping_id"] for item in result["items"]],
            [earlier["ping_id"], later["ping_id"]],
        )
        self.assertEqual(
            [item["ts"] for item in result["items"]],
            ["2032-05-20T12:15:00Z", "2032-05-20T12:45:00Z"],
        )
        for item in result["items"]:
            self.assertEqual(
                set(item),
                {"ping_id", "ts", "geom", "speed_kph", "heading_deg"},
            )

        # Pagination must not change the associated trip ID or total count.
        page = self.call(
            "GET",
            url,
            200,
            params={**interval, "limit": 1, "offset": 1},
        )
        self.assertEqual(page["trip_id"], trip["trip_id"])
        self.assertEqual(page["count"], 2)
        self.assertEqual(len(page["items"]), 1)
        self.assertEqual(page["items"][0]["ping_id"], later["ping_id"])

        # A zero-sized page still reports the total and trip association.
        zero_page = self.call(
            "GET",
            url,
            200,
            params={**interval, "limit": 0},
        )
        self.assertEqual(zero_page["count"], 2)
        self.assertEqual(zero_page["items"], [])
        self.assertEqual(zero_page["trip_id"], trip["trip_id"])

        # No GPS records means no breadcrumb and no associated trip.
        empty = self.call(
            "GET",
            url,
            200,
            params={
                "from_ts": "2032-05-21T12:00:00Z",
                "to_ts": "2032-05-21T13:00:00Z",
            },
        )
        self.assertEqual(empty["count"], 0)
        self.assertEqual(empty["items"], [])
        self.assertIsNone(empty["trip_id"])

        # GPS history with no containing trip is still returned, with null ID.
        unmatched_vehicle = self.new_vehicle()
        self.new_ping(
            unmatched_vehicle["vehicle_id"],
            "2032-05-20T12:30:00Z",
        )
        unmatched = self.call(
            "GET",
            f"{V}/{unmatched_vehicle['vehicle_id']}/breadcrumb",
            200,
            params=interval,
        )
        self.assertEqual(unmatched["count"], 1)
        self.assertIsNone(unmatched["trip_id"])

        # If two trips both contain the selected GPS timestamp span, do not
        # arbitrarily assign one of them.
        ambiguous_vehicle = self.new_vehicle()
        self.new_trip(
            ambiguous_vehicle["vehicle_id"],
            "2032-05-20T12:00:00Z",
            "2032-05-20T13:00:00Z",
        )
        self.new_trip(
            ambiguous_vehicle["vehicle_id"],
            "2032-05-20T11:30:00Z",
            "2032-05-20T13:30:00Z",
        )
        self.new_ping(
            ambiguous_vehicle["vehicle_id"],
            "2032-05-20T12:30:00Z",
        )
        self.call(
            "GET",
            f"{V}/{ambiguous_vehicle['vehicle_id']}/breadcrumb",
            409,
            params=interval,
            detail="Selected GPS history matches multiple trips.",
        )

        # Required interval and timestamp validation.
        self.call(
            "GET", url, 400,
            params={"to_ts": interval["to_ts"]},
            detail="Invalid query parameters.",
        )
        self.call(
            "GET", url, 400,
            params={
                "from_ts": interval["to_ts"],
                "to_ts": interval["from_ts"],
            },
            detail="Invalid query parameters.",
        )
        self.call(
            "GET", url, 400,
            params={"from_ts": "not-a-timestamp", "to_ts": interval["to_ts"]},
            detail="Invalid query parameters.",
        )
        self.call(
            "GET", f"{V}/{MISSING}/breadcrumb", 404,
            params=interval,
            detail="vehicle_id does not exist.",
        )

    # -------------------------------------------------------
    # Phase III - Issue #45: Daily ping count analytics
    # -------------------------------------------------------

    @staticmethod
    def analytics_database_snapshot():
        """Return independent daily aggregates from the isolated PostgreSQL DB.

        The SQL deliberately uses DATE_TRUNC rather than copying the DAO's
        ts::date expression. The timestamp column is UTC-naive by the Phase II
        storage convention, so truncation groups the stored UTC calendar day.
        """
        script = r"""
import json
from backend.config.dbconfig import (
    initialize_connection_pool, get_db_connection, close_connection_pool
)

initialize_connection_pool()
try:
    with get_db_connection() as conn:
        with conn.cursor() as cursor:
            cursor.execute('SELECT current_database()')
            database = cursor.fetchone()[0]
            if database != 'cartracking_test':
                raise RuntimeError('Refusing analytics verification outside cartracking_test')

            cursor.execute(
                "SELECT data_type FROM information_schema.columns "
                "WHERE table_schema = 'public' "
                "AND table_name = 'location_ping' AND column_name = 'ts'"
            )
            timestamp_column = cursor.fetchone()
            if timestamp_column is None:
                raise RuntimeError('location_ping.ts column was not found')

            cursor.execute(
                "SELECT DATE_TRUNC('day', ts)::date AS date, "
                "COUNT(ping_id) AS count "
                "FROM public.location_ping "
                "GROUP BY DATE_TRUNC('day', ts) "
                "ORDER BY date ASC"
            )
            items = [
                {'date': row[0].isoformat(), 'count': row[1]}
                for row in cursor.fetchall()
            ]

            cursor.execute('SELECT COUNT(*) FROM public.location_ping')
            total = cursor.fetchone()[0]

            print(json.dumps({
                'database': database,
                'timestamp_data_type': timestamp_column[0],
                'items': items,
                'total_pings': total,
            }))
finally:
    close_connection_pool()
"""
        result = subprocess.run(
            [
                "docker", "compose", "--profile", "test", "exec", "-T",
                "backend-test", "python", "-c", script,
            ],
            capture_output=True,
            text=True,
            timeout=40,
        )
        if result.returncode != 0:
            raise RuntimeError(
                "Independent daily-ping SQL verification failed: "
                + result.stderr[-1600:]
            )
        return json.loads(result.stdout.strip())

    def assert_daily_ping_response(self, response, database):
        """Assert the exact public response contract against PostgreSQL."""
        self.assertEqual(set(response), {"items", "count"})
        self.assertIsInstance(response["items"], list)
        self.assertIs(type(response["count"]), int)
        self.assertGreaterEqual(response["count"], 0)
        self.assertEqual(response["count"], len(response["items"]))

        dates = []
        for item in response["items"]:
            self.assertEqual(set(item), {"date", "count"})
            self.assertIsInstance(item["date"], str)
            parsed_date = date.fromisoformat(item["date"])
            self.assertEqual(parsed_date.isoformat(), item["date"])
            self.assertIs(type(item["count"]), int)
            self.assertGreater(item["count"], 0)
            dates.append(parsed_date)

        self.assertEqual(dates, sorted(dates), "Daily records are not chronological")
        self.assertEqual(len(dates), len(set(dates)), "A calendar date appears more than once")
        self.assertEqual(
            response["items"],
            database["items"],
            "API daily aggregates differ from independent PostgreSQL aggregation",
        )
        self.assertEqual(
            sum(item["count"] for item in response["items"]),
            database["total_pings"],
            "The daily aggregates do not account for every location_ping row",
        )

    def test_96_daily_ping_counts_match_postgresql_and_utc_days(self):
        # First compare the untouched Phase I dataset with an independent SQL
        # aggregation. This catches missing dates, duplicate dates, wrong counts,
        # incorrect ordering, and totals that omit historical pings.
        before_api = self.call("GET", DAILY_PING_COUNTS, 200)
        before_db = self.analytics_database_snapshot()

        self.assertEqual(before_db["database"], "cartracking_test")
        self.assertEqual(
            before_db["timestamp_data_type"],
            "timestamp without time zone",
            "The project UTC-naive timestamp storage convention changed",
        )
        self.assert_daily_ping_response(before_api, before_db)

        # Insert out of chronological order and across UTC midnight. API input
        # offsets must be normalized to UTC before PostgreSQL groups by date.
        vehicle = self.new_vehicle()
        pings = [
            self.new_ping(vehicle["vehicle_id"], "2032-05-21T00:30:00Z"),
            self.new_ping(vehicle["vehicle_id"], "2032-05-21T00:30:00+02:00"),
            self.new_ping(vehicle["vehicle_id"], "2032-05-20T23:30:00-04:00"),
        ]
        self.assertEqual(
            [ping["ts"] for ping in pings],
            [
                "2032-05-21T00:30:00Z",
                "2032-05-20T22:30:00Z",
                "2032-05-21T03:30:00Z",
            ],
            "Offset timestamps were not normalized to UTC before storage",
        )

        after_api = self.call("GET", DAILY_PING_COUNTS, 200)
        after_db = self.analytics_database_snapshot()
        self.assert_daily_ping_response(after_api, after_db)
        self.assertEqual(
            after_db["total_pings"],
            before_db["total_pings"] + 3,
            "The three temporary pings were not all included in the database total",
        )

        before_by_day = {item["date"]: item["count"] for item in before_api["items"]}
        after_by_day = {item["date"]: item["count"] for item in after_api["items"]}
        expected_by_day = dict(before_by_day)
        expected_by_day["2032-05-20"] = expected_by_day.get("2032-05-20", 0) + 1
        expected_by_day["2032-05-21"] = expected_by_day.get("2032-05-21", 0) + 2
        self.assertEqual(
            after_by_day,
            expected_by_day,
            "Pings were grouped by local/input date instead of their normalized UTC date",
        )

    def test_97_daily_ping_analytics_openapi_contract(self):
        spec = self.call("GET", ROOT + "/openapi.json", 200)
        path = "/api/v1/analytics/daily-ping-counts"
        self.assertIn(path, spec["paths"])

        operation = spec["paths"][path]["get"]
        self.assertIn("Analytics", operation["tags"])
        self.assertIn("200", operation["responses"])
        self.assertIn("500", operation["responses"])
        self.assertEqual(
            operation["responses"]["200"]["description"],
            "Daily vehicle ping counts returned successfully.",
        )
        self.assertEqual(
            operation["responses"]["500"]["description"],
            "Internal server error.",
        )

        response_schema = operation["responses"]["200"]["content"][
            "application/json"
        ]["schema"]
        self.assertIn("$ref", response_schema)
        self.assertEqual(
            response_schema["$ref"].rsplit("/", 1)[-1],
            "DailyPingCountListResponse",
        )

        list_schema = spec["components"]["schemas"]["DailyPingCountListResponse"]
        self.assertEqual(set(list_schema["properties"]), {"items", "count"})
        self.assertEqual(set(list_schema["required"]), {"items", "count"})
        self.assertEqual(list_schema["properties"]["items"]["type"], "array")
        self.assertEqual(
            list_schema["properties"]["items"]["items"]["$ref"].rsplit("/", 1)[-1],
            "DailyPingCountResponse",
        )
        self.assertEqual(list_schema["properties"]["count"]["type"], "integer")
        self.assertEqual(list_schema["properties"]["count"]["minimum"], 0)

        item_schema = spec["components"]["schemas"]["DailyPingCountResponse"]
        self.assertEqual(set(item_schema["properties"]), {"date", "count"})
        self.assertEqual(set(item_schema["required"]), {"date", "count"})
        self.assertEqual(item_schema["properties"]["date"]["type"], "string")
        self.assertEqual(item_schema["properties"]["date"]["format"], "date")
        self.assertEqual(item_schema["properties"]["count"]["type"], "integer")
        self.assertEqual(item_schema["properties"]["count"]["minimum"], 0)

        # The acceptance criteria explicitly require PostgreSQL aggregation,
        # not loading all ping rows and grouping them in application/frontend code.
        dao_path = Path(__file__).resolve().parents[1] / "dao" / "analytics.py"
        self.assertTrue(dao_path.is_file(), f"Analytics DAO is missing: {dao_path}")
        dao_source = " ".join(dao_path.read_text(encoding="utf-8").lower().split())
        self.assertIn("count(*) as count", dao_source)
        self.assertIn("group by ts::date", dao_source)
        self.assertIn("order by date asc", dao_source)


    # -------------------------------------------------------
    # Issue #44 - Vehicle Breadcrumb frontend integration
    # -------------------------------------------------------

    @staticmethod
    def _load_issue44_breadcrumb_module():
        """Load the real Streamlit breadcrumb module without running the app."""
        import importlib.util
        import sys

        project_root = Path(__file__).resolve().parents[2]
        web_root = project_root / "web_application"
        module_path = web_root / "views" / "breadcrumb.py"

        if not module_path.is_file():
            raise AssertionError(
                f"Issue #44 frontend module is missing: {module_path}"
            )

        module_name = "_cartracking_issue44_breadcrumb_under_test"
        if module_name in sys.modules:
            return sys.modules[module_name]

        web_root_text = str(web_root)
        if web_root_text not in sys.path:
            sys.path.insert(0, web_root_text)

        try:
            spec = importlib.util.spec_from_file_location(
                module_name,
                module_path,
            )
            if spec is None or spec.loader is None:
                raise AssertionError(
                    f"Could not load breadcrumb module: {module_path}"
                )

            module = importlib.util.module_from_spec(spec)
            sys.modules[module_name] = module
            spec.loader.exec_module(module)
            return module

        except Exception:
            sys.modules.pop(module_name, None)
            raise

    def test_98_issue44_breadcrumb_end_to_end_association_and_independent_routes(self):
        """
        Strict end-to-end check of the actual frontend data loaders,
        per-ping trip association, Folium layers, and rendered table.

        Uses real API requests against the isolated cartracking_test DB.
        Only Streamlit's presentation calls are replaced with test doubles.
        """
        from datetime import datetime, timezone
        from types import SimpleNamespace
        from unittest.mock import patch

        import folium
        from folium.plugins import MarkerCluster

        breadcrumb = self._load_issue44_breadcrumb_module()

        vehicle = self.new_vehicle()
        vehicle_id = vehicle["vehicle_id"]
        other_vehicle = self.new_vehicle()

        # Create trips out of chronological order. Trips B and C overlap,
        # while A and D are independent. D intentionally has one ping only.
        trip_d = self.new_trip(
            vehicle_id,
            "2032-05-20T13:20:00Z",
            "2032-05-20T13:40:00Z",
        )
        trip_a = self.new_trip(
            vehicle_id,
            "2032-05-20T12:00:00Z",
            "2032-05-20T12:20:00Z",
        )
        trip_c = self.new_trip(
            vehicle_id,
            "2032-05-20T12:45:00Z",
            "2032-05-20T13:15:00Z",
        )
        trip_b = self.new_trip(
            vehicle_id,
            "2032-05-20T12:30:00Z",
            "2032-05-20T13:00:00Z",
        )
        other_trip = self.new_trip(
            other_vehicle["vehicle_id"],
            "2032-05-20T12:00:00Z",
            "2032-05-20T14:00:00Z",
        )

        # Insert GPS pings deliberately out of chronological order.
        # Coordinates are unique so accidental cross-trip lines are detectable.
        outside_before = self.new_ping(
            vehicle_id,
            "2032-05-20T11:59:59Z",
            point(-65.5300, 18.3900),
        )
        ping_c_end = self.new_ping(
            vehicle_id,
            "2032-05-20T13:15:00Z",
            point(-65.4400, 18.4600),
        )
        ping_ambiguous = self.new_ping(
            vehicle_id,
            "2032-05-20T12:50:00Z",
            point(-65.4600, 18.4400),
        )
        ping_a_end = self.new_ping(
            vehicle_id,
            "2032-05-20T12:20:00Z",
            point(-65.4900, 18.4100),
        )
        ping_b_second = self.new_ping(
            vehicle_id,
            "2032-05-20T12:40:00Z",
            point(-65.4700, 18.4300),
        )
        ping_d_single = self.new_ping(
            vehicle_id,
            "2032-05-20T13:30:00Z",
            point(-65.4300, 18.4700),
        )
        ping_a_start = self.new_ping(
            vehicle_id,
            "2032-05-20T12:00:00Z",
            point(-65.5000, 18.4000),
        )
        ping_c_middle = self.new_ping(
            vehicle_id,
            "2032-05-20T13:05:00Z",
            point(-65.4500, 18.4500),
        )
        ping_b_first = self.new_ping(
            vehicle_id,
            "2032-05-20T12:35:00Z",
            point(-65.4800, 18.4200),
        )
        unassigned_between_trips = self.new_ping(
            vehicle_id,
            "2032-05-20T12:25:00Z",
            point(-65.4850, 18.4150),
        )
        unassigned_after_overlap = self.new_ping(
            vehicle_id,
            "2032-05-20T13:17:00Z",
            point(-65.4350, 18.4650),
        )
        outside_after = self.new_ping(
            vehicle_id,
            "2032-05-20T13:40:01Z",
            point(-65.4200, 18.4800),
        )
        other_vehicle_ping = self.new_ping(
            other_vehicle["vehicle_id"],
            "2032-05-20T12:50:00Z",
            point(-65.4100, 18.4900),
        )

        class LocalAPIClient:
            """Adapter that routes the real frontend loaders to the test API."""

            @staticmethod
            def get(path, params=None):
                status, payload = http(
                    "GET",
                    ROOT + path,
                    params=params,
                )
                if status != 200:
                    raise AssertionError(
                        f"Frontend GET {path} expected 200, "
                        f"received {status}: {payload}"
                    )
                return payload

            @staticmethod
            def get_vehicle_trips(vehicle_id, limit=100, offset=0):
                return LocalAPIClient.get(
                    f"/api/v1/vehicles/{vehicle_id}/trips",
                    params={"limit": limit, "offset": offset},
                )

        # Replace only authentication/session plumbing. The HTTP requests,
        # handlers, DAOs, and PostgreSQL queries remain real.
        breadcrumb.st = SimpleNamespace(session_state={})
        start = datetime(2032, 5, 20, 12, 0, tzinfo=timezone.utc)
        end = datetime(2032, 5, 20, 13, 40, tzinfo=timezone.utc)

        with patch.object(
            breadcrumb,
            "get_authenticated_client",
            return_value=LocalAPIClient(),
        ):
            trips = breadcrumb.load_vehicle_trips(vehicle_id)
            items = breadcrumb.load_breadcrumb(vehicle_id, start, end)

        expected_trip_ids = {
            trip_a["trip_id"],
            trip_b["trip_id"],
            trip_c["trip_id"],
            trip_d["trip_id"],
        }
        self.assertEqual(
            {trip["trip_id"] for trip in trips},
            expected_trip_ids,
            "The frontend must retrieve every trip for the selected vehicle.",
        )
        self.assertNotIn(
            other_trip["trip_id"],
            {trip["trip_id"] for trip in trips},
            "Trips belonging to another vehicle must never leak into the result.",
        )

        expected_selected_ping_ids = {
            ping_a_start["ping_id"],
            ping_a_end["ping_id"],
            unassigned_between_trips["ping_id"],
            ping_b_first["ping_id"],
            ping_b_second["ping_id"],
            ping_ambiguous["ping_id"],
            ping_c_middle["ping_id"],
            ping_c_end["ping_id"],
            unassigned_after_overlap["ping_id"],
            ping_d_single["ping_id"],
        }
        actual_ping_ids = {item["ping_id"] for item in items}

        self.assertEqual(
            actual_ping_ids,
            expected_selected_ping_ids,
            "The selected interval must include all and only this vehicle's "
            "GPS pings inside the interval.",
        )
        self.assertNotIn(outside_before["ping_id"], actual_ping_ids)
        self.assertNotIn(outside_after["ping_id"], actual_ping_ids)
        self.assertNotIn(other_vehicle_ping["ping_id"], actual_ping_ids)

        ordered_timestamps = [item["ts"] for item in items]
        self.assertEqual(
            ordered_timestamps,
            sorted(ordered_timestamps),
            "The frontend loader must receive chronological GPS history.",
        )

        (
            matched_groups,
            unassigned,
            ambiguous,
            assignments,
            ordered_items,
        ) = breadcrumb.associate_pings_with_trips(items, trips)

        self.assertEqual(
            [trip["trip_id"] for trip, _ in matched_groups],
            [
                trip_a["trip_id"],
                trip_b["trip_id"],
                trip_c["trip_id"],
                trip_d["trip_id"],
            ],
            "Trip groups must be ordered by trip start time, not creation order.",
        )

        groups_by_trip = {
            trip["trip_id"]: [item["ping_id"] for item in group]
            for trip, group in matched_groups
        }
        self.assertEqual(
            groups_by_trip,
            {
                trip_a["trip_id"]: [
                    ping_a_start["ping_id"],
                    ping_a_end["ping_id"],
                ],
                trip_b["trip_id"]: [
                    ping_b_first["ping_id"],
                    ping_b_second["ping_id"],
                ],
                trip_c["trip_id"]: [
                    ping_c_middle["ping_id"],
                    ping_c_end["ping_id"],
                ],
                trip_d["trip_id"]: [
                    ping_d_single["ping_id"],
                ],
            },
            "Each GPS ping must be assigned only to the trip whose interval "
            "uniquely contains it.",
        )

        self.assertEqual(
            {item["ping_id"] for item in unassigned},
            {
                unassigned_between_trips["ping_id"],
                unassigned_after_overlap["ping_id"],
            },
        )
        self.assertEqual(
            [item["ping_id"] for item in ambiguous],
            [ping_ambiguous["ping_id"]],
            "A ping inside overlapping trip intervals must be ambiguous, "
            "not arbitrarily assigned.",
        )
        self.assertEqual(len(ordered_items), len(expected_selected_ping_ids))
        self.assertEqual(
            [item["ts"] for item in ordered_items],
            sorted(item["ts"] for item in items),
        )

        for ping in (ping_a_start, ping_a_end):
            self.assertEqual(
                assignments[ping["ping_id"]],
                {"trip_id": trip_a["trip_id"], "association": "Matched"},
            )
        self.assertEqual(
            assignments[ping_ambiguous["ping_id"]],
            {"trip_id": None, "association": "Ambiguous"},
        )
        for ping in (unassigned_between_trips, unassigned_after_overlap):
            self.assertEqual(
                assignments[ping["ping_id"]],
                {"trip_id": None, "association": "Unassigned"},
            )

        # Render the real Folium map and DataFrame while replacing only
        # Streamlit's UI output methods.
        class DummyColumn:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc_value, traceback):
                return False

        captured = {}
        metrics = []
        warnings = []
        infos = []

        fake_streamlit = SimpleNamespace(
            subheader=lambda *args, **kwargs: None,
            caption=lambda *args, **kwargs: None,
            columns=lambda count: [DummyColumn() for _ in range(count)],
            metric=lambda label, value: metrics.append((label, value)),
            warning=lambda message, *args, **kwargs: warnings.append(message),
            info=lambda message, *args, **kwargs: infos.append(message),
            dataframe=lambda frame, **kwargs: captured.update(
                table=frame.copy()
            ),
        )

        def capture_map(map_object, **kwargs):
            captured["map"] = map_object
            return {}

        render_result = {
            "plate_number": vehicle["plate_number"],
            "start": start,
            "end": end,
            "items": items,
            "trips": trips,
        }

        with (
            patch.object(breadcrumb, "st", fake_streamlit),
            patch.object(
                breadcrumb,
                "create_base_map",
                return_value=folium.Map(
                    location=[18.2, -67.1],
                    zoom_start=10,
                ),
            ),
            patch.object(breadcrumb, "st_folium", side_effect=capture_map),
        ):
            breadcrumb.render_breadcrumb(render_result)

        self.assertIn("map", captured, "The breadcrumb map was not rendered.")
        self.assertIn("table", captured, "The GPS history table was not rendered.")

        map_object = captured["map"]
        trip_layers = {
            child.layer_name: child
            for child in map_object._children.values()
            if isinstance(child, folium.FeatureGroup)
        }

        expected_layer_names = {
            f"Trip {trip_a['trip_id']}",
            f"Trip {trip_b['trip_id']}",
            f"Trip {trip_c['trip_id']}",
            f"Trip {trip_d['trip_id']}",
        }
        self.assertEqual(
            set(trip_layers),
            expected_layer_names,
            "Every matched trip must have its own independently toggleable map layer.",
        )

        all_route_coordinates = []
        for trip, group in matched_groups:
            layer = trip_layers[f"Trip {trip['trip_id']}"]
            route_lines = [
                child
                for child in layer._children.values()
                if isinstance(child, folium.PolyLine)
            ]
            trip_markers = [
                child
                for child in layer._children.values()
                if isinstance(child, folium.CircleMarker)
            ]

            expected_coordinates = [
                breadcrumb.ping_coordinates(item)
                for item in sorted(
                    group,
                    key=lambda item: (
                        breadcrumb.parse_timestamp(item["ts"]),
                        item["ping_id"],
                    ),
                )
            ]

            if len(group) >= 2:
                self.assertEqual(
                    len(route_lines),
                    1,
                    "A trip with multiple GPS pings must have exactly one route line.",
                )
                self.assertEqual(
                    route_lines[0].locations,
                    expected_coordinates,
                    "A route line may contain only its own trip's chronologically "
                    "ordered coordinates.",
                )
                self.assertEqual(
                    len(trip_markers),
                    2,
                    "A multi-ping trip must have separate start and end markers.",
                )
                all_route_coordinates.extend(route_lines[0].locations)
            else:
                self.assertEqual(
                    route_lines,
                    [],
                    "A one-ping trip must not produce a misleading route line.",
                )
                self.assertEqual(
                    len(trip_markers),
                    1,
                    "A one-ping trip must be represented by one marker.",
                )

        unmatched_coordinates = {
            tuple(breadcrumb.ping_coordinates(item))
            for item in unassigned + ambiguous
        }
        self.assertTrue(
            unmatched_coordinates.isdisjoint(
                {tuple(point) for point in all_route_coordinates}
            ),
            "Unassigned and ambiguous pings must never be connected into trip routes.",
        )

        clusters = {
            child.layer_name: child
            for child in map_object._children.values()
            if isinstance(child, MarkerCluster)
        }
        self.assertIn("Unassigned GPS pings (2)", clusters)
        self.assertIn("Ambiguous GPS pings (1)", clusters)

        unassigned_markers = [
            child
            for child in clusters["Unassigned GPS pings (2)"]._children.values()
            if isinstance(child, folium.Marker)
        ]
        ambiguous_markers = [
            child
            for child in clusters["Ambiguous GPS pings (1)"]._children.values()
            if isinstance(child, folium.Marker)
        ]
        self.assertEqual(len(unassigned_markers), 2)
        self.assertEqual(len(ambiguous_markers), 1)

        self.assertTrue(
            any(
                isinstance(child, folium.LayerControl)
                for child in map_object._children.values()
            ),
            "The map must expose independent trip layers through LayerControl.",
        )

        expected_metrics = {
            "Trips identified": 4,
            "GPS pings": len(expected_selected_ping_ids),
            "Unassigned / ambiguous": 3,
        }
        self.assertEqual(dict(metrics), expected_metrics)

        table = captured["table"]
        self.assertEqual(
            list(table.columns),
            [
                "ping_id",
                "ts",
                "trip_id",
                "association",
                "speed_kph",
                "heading_deg",
                "longitude",
                "latitude",
            ],
        )
        self.assertEqual(
            table["ping_id"].tolist(),
            [item["ping_id"] for item in ordered_items],
            "The table must contain every selected ping exactly once in time order.",
        )
        table_by_ping = table.set_index("ping_id")
        self.assertEqual(
            table_by_ping.loc[ping_ambiguous["ping_id"], "association"],
            "Ambiguous",
        )
        self.assertEqual(
            table_by_ping.loc[
                unassigned_between_trips["ping_id"], "association"
            ],
            "Unassigned",
        )
        self.assertEqual(
            int(table_by_ping.loc[ping_a_start["ping_id"], "trip_id"]),
            trip_a["trip_id"],
        )
        self.assertEqual(len(warnings), 1)
        self.assertIn("multiple trip intervals", warnings[0])
        self.assertEqual(len(infos), 1)
        self.assertIn("2 GPS pings do not fall inside", infos[0])

    def test_99_issue44_trip_selector_rounding_and_vehicle_reset(self):
        """Trip selection must fill the minute-granularity UTC interval safely."""
        from datetime import date, time
        from types import SimpleNamespace

        breadcrumb = self._load_issue44_breadcrumb_module()

        trip = {
            "trip_id": 7001,
            "start_ts": "2032-05-20T09:16:12.500Z",
            "end_ts": "2032-05-20T09:20:03.250Z",
        }
        state = {
            "breadcrumb_trip": trip,
            "breadcrumb_result": {"stale": True},
        }
        breadcrumb.st = SimpleNamespace(session_state=state)

        breadcrumb.fill_interval_from_trip()

        self.assertEqual(state["breadcrumb_start_date"], date(2032, 5, 20))
        self.assertEqual(state["breadcrumb_start_time"], time(9, 16))
        self.assertEqual(state["breadcrumb_end_date"], date(2032, 5, 20))
        self.assertEqual(state["breadcrumb_end_time"], time(9, 21))
        self.assertIsNone(
            state["breadcrumb_result"],
            "Changing the selected trip must invalidate the previous breadcrumb.",
        )

        state["breadcrumb_result"] = {"stale": True}
        breadcrumb.reset_trip()
        self.assertIsNone(state["breadcrumb_trip"])
        self.assertIsNone(state["breadcrumb_result"])

    def test_100_issue44_empty_breadcrumb_does_not_render_stale_map(self):
        """An empty interval must show a warning and must not render a map/table."""
        from datetime import datetime, timezone
        from types import SimpleNamespace
        from unittest.mock import patch

        breadcrumb = self._load_issue44_breadcrumb_module()
        warnings = []
        fake_streamlit = SimpleNamespace(
            subheader=lambda *args, **kwargs: None,
            caption=lambda *args, **kwargs: None,
            warning=lambda message, *args, **kwargs: warnings.append(message),
            info=lambda *args, **kwargs: None,
            columns=lambda count: [],
            metric=lambda *args, **kwargs: None,
            dataframe=lambda *args, **kwargs: self.fail(
                "Empty GPS history must not render a stale table."
            ),
        )

        with (
            patch.object(breadcrumb, "st", fake_streamlit),
            patch.object(
                breadcrumb,
                "create_base_map",
                side_effect=AssertionError(
                    "Empty GPS history must not create a map."
                ),
            ),
            patch.object(
                breadcrumb,
                "st_folium",
                side_effect=AssertionError(
                    "Empty GPS history must not render a map."
                ),
            ),
        ):
            breadcrumb.render_breadcrumb({
                "plate_number": "EMPTY-TEST",
                "start": datetime(2032, 5, 20, 12, 0, tzinfo=timezone.utc),
                "end": datetime(2032, 5, 20, 13, 0, tzinfo=timezone.utc),
                "items": [],
                "trips": [],
            })

        self.assertEqual(len(warnings), 1)
        self.assertIn("No GPS records were found", warnings[0])

    def test_101_issue44_frontend_loaders_enforce_full_pagination_and_cache(self):
        """Vehicle/trip/ping loaders must continue until every page is collected."""
        from datetime import datetime, timezone
        from types import SimpleNamespace
        from unittest.mock import patch

        breadcrumb = self._load_issue44_breadcrumb_module()

        class PagedClient:
            def __init__(self):
                self.vehicle_offsets = []
                self.trip_offsets = []
                self.ping_offsets = []
                self.ping_params = []

            def get_vehicles(self, limit=100, offset=0):
                self.vehicle_offsets.append(offset)
                records = [
                    {"vehicle_id": index, "plate_number": f"PAGE-{index}"}
                    for index in range(1, 102)
                ]
                return {
                    "items": records[offset:offset + limit],
                    "count": len(records),
                }

            def get_vehicle_trips(self, vehicle_id, limit=100, offset=0):
                self.trip_offsets.append(offset)
                records = [
                    {
                        "trip_id": index,
                        "vehicle_id": vehicle_id,
                        "start_ts": "2032-05-20T12:00:00Z",
                        "end_ts": "2032-05-20T13:00:00Z",
                    }
                    for index in range(1, 102)
                ]
                return {
                    "items": records[offset:offset + limit],
                    "count": len(records),
                }

            def get(self, path, params=None):
                self.ping_offsets.append(params["offset"])
                self.ping_params.append((path, dict(params)))
                records = [{"ping_id": index} for index in range(1, 1002)]
                offset = params["offset"]
                limit = params["limit"]
                return {
                    "items": records[offset:offset + limit],
                    "count": len(records),
                }

        client = PagedClient()
        breadcrumb.st = SimpleNamespace(session_state={})

        with patch.object(
            breadcrumb,
            "get_authenticated_client",
            return_value=client,
        ):
            vehicles = breadcrumb.load_vehicles()
            vehicles_cached = breadcrumb.load_vehicles()

            trips = breadcrumb.load_vehicle_trips(23)
            trips_cached = breadcrumb.load_vehicle_trips(23)

            pings = breadcrumb.load_breadcrumb(
                23,
                datetime(2032, 5, 20, 12, 0, tzinfo=timezone.utc),
                datetime(2032, 5, 20, 13, 0, tzinfo=timezone.utc),
            )

        self.assertEqual(len(vehicles), 101)
        self.assertEqual(vehicles_cached, vehicles)
        self.assertEqual(client.vehicle_offsets, [0, 100])
        self.assertEqual(len(trips), 101)
        self.assertEqual(trips_cached, trips)
        self.assertEqual(client.trip_offsets, [0, 100])
        self.assertEqual(len(pings), 1001)
        self.assertEqual(client.ping_offsets, [0, 1000])
        self.assertEqual(
            client.ping_params[0][0],
            "/api/v1/vehicles/23/pings",
            "The current frontend must reuse the existing vehicle-pings endpoint.",
        )
        self.assertEqual(client.ping_params[0][1]["from_ts"], "2032-05-20T12:00:00Z")
        self.assertEqual(client.ping_params[0][1]["to_ts"], "2032-05-20T13:00:00Z")
        self.assertEqual(client.ping_params[0][1]["limit"], 1000)
        self.assertEqual(client.ping_params[1][1]["offset"], 1000)


    def test_102_issue44_rejects_invalid_ui_interval_before_fetch(self):
        """The page must reject start >= end without making an API request."""
        from datetime import date, time
        from types import SimpleNamespace
        from unittest.mock import patch

        breadcrumb = self._load_issue44_breadcrumb_module()
        vehicle = {
            "vehicle_id": 9001,
            "plate_number": "INVALID-INTERVAL",
        }
        state = {
            "breadcrumb_start_date": date(2032, 5, 20),
            "breadcrumb_start_time": time(12, 0),
            "breadcrumb_end_date": date(2032, 5, 20),
            "breadcrumb_end_time": time(12, 0),
        }
        errors = []

        class DummyContext:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc_value, traceback):
                return False

        fake_streamlit = SimpleNamespace(
            session_state=state,
            title=lambda *args, **kwargs: None,
            write=lambda *args, **kwargs: None,
            spinner=lambda *args, **kwargs: DummyContext(),
            selectbox=lambda label, options, **kwargs: (
                vehicle if label == "Vehicle" else None
            ),
            form=lambda *args, **kwargs: DummyContext(),
            columns=lambda count: [DummyContext() for _ in range(count)],
            date_input=lambda label, key: state[key],
            time_input=lambda label, key, **kwargs: state[key],
            form_submit_button=lambda *args, **kwargs: True,
            error=lambda message: errors.append(message),
        )

        with (
            patch.object(breadcrumb, "st", fake_streamlit),
            patch.object(breadcrumb, "load_vehicles", return_value=[vehicle]),
            patch.object(breadcrumb, "load_vehicle_trips", return_value=[]),
            patch.object(
                breadcrumb,
                "load_breadcrumb",
                side_effect=AssertionError(
                    "Invalid intervals must be rejected before querying GPS history."
                ),
            ),
            patch.object(
                breadcrumb,
                "render_breadcrumb",
                side_effect=AssertionError(
                    "Invalid intervals must not render a breadcrumb."
                ),
            ),
        ):
            breadcrumb.render()

        self.assertEqual(
            errors,
            ["The start time must be before the end time."],
        )
        self.assertIsNone(state["breadcrumb_result"])


    # -------------------------------------------------------
    # Final Road Segment database preservation
    # -------------------------------------------------------

    def test_zz_road_count_preserved_at_end(self):
        # Remove any remaining temporary resources before comparing.
        self.cleanup()

        current = self.call(
            "GET",
            RS,
            200,
            params={
                "limit": 0,
            },
        )

        self.assertEqual(
            current["count"],
            self.initial_road_count,
            (
                "Road Segment records leaked, seeded records were deleted, "
                "or the original database count changed."
            ),
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
