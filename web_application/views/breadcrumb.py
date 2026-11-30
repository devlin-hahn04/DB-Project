"""Vehicle breadcrumb map for a selected time interval."""

from datetime import datetime, timedelta, timezone

import folium
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

from api_client import APIError
from auth import get_authenticated_client
from map_utils import create_base_map


def parse_timestamp(value: str):
    """Convert an API timestamp into a UTC datetime."""

    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def format_timestamp(value: datetime):
    """Format a datetime as the RFC 3339 timestamp the API expects."""

    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def format_vehicle(vehicle):
    """Label used for a vehicle in the vehicle dropdown."""

    return f"{vehicle['plate_number']} (ID {vehicle['vehicle_id']})"


def format_trip(trip):
    """Label used for a trip in the trip dropdown."""

    if trip is None:
        return "Enter times manually"

    return (
        f"Trip {trip['trip_id']}: "
        f"{trip['start_ts']} to {trip['end_ts']}"
    )


def load_vehicles():
    """Retrieve every vehicle through the REST API."""

    cached = st.session_state.get("breadcrumb_vehicles")

    if cached is not None:
        return cached

    client = get_authenticated_client()

    vehicles = []
    offset = 0

    while True:
        response = client.get_vehicles(limit=100, offset=offset)

        page = response["items"]
        vehicles.extend(page)
        offset += len(page)

        if not page or offset >= response["count"]:
            break

    st.session_state["breadcrumb_vehicles"] = vehicles

    return vehicles


def load_vehicle_trips(vehicle_id: int):
    """Retrieve every trip of a vehicle through the REST API."""

    cached = st.session_state.setdefault("breadcrumb_trips", {})

    if vehicle_id in cached:
        return cached[vehicle_id]

    client = get_authenticated_client()

    trips = []
    offset = 0

    while True:
        response = client.get_vehicle_trips(
            vehicle_id,
            limit=100,
            offset=offset,
        )

        page = response["items"]
        trips.extend(page)
        offset += len(page)

        if not page or offset >= response["count"]:
            break

    cached[vehicle_id] = trips

    return trips


def load_breadcrumb(vehicle_id: int, start: datetime, end: datetime):
    """Retrieve the complete GPS history of a vehicle for an interval."""

    client = get_authenticated_client()

    items = []
    offset = 0

    while True:
        response = client.get_vehicle_breadcrumb(
            vehicle_id,
            from_ts=format_timestamp(start),
            to_ts=format_timestamp(end),
            limit=1000,
            offset=offset,
        )

        page = response["items"]
        items.extend(page)
        offset += len(page)

        if not page or offset >= response["count"]:
            break

    return items, response["trip_id"]


def set_interval(start: datetime, end: datetime):
    """Fill the start and end inputs with an interval."""

    st.session_state["breadcrumb_start_date"] = start.date()
    st.session_state["breadcrumb_start_time"] = start.time()
    st.session_state["breadcrumb_end_date"] = end.date()
    st.session_state["breadcrumb_end_time"] = end.time()


def fill_interval_from_trip():
    """Use the selected trip's start and end times as the interval."""

    trip = st.session_state["breadcrumb_trip"]

    if trip is None:
        return

    # The time inputs only go down to minutes, so round the
    # start down and the end up to keep the whole trip inside.
    start = parse_timestamp(trip["start_ts"]).replace(second=0)
    end = parse_timestamp(trip["end_ts"])

    if end.second:
        end = end.replace(second=0) + timedelta(minutes=1)

    set_interval(start, end)


def reset_trip():
    """Clear the selected trip when another vehicle is chosen."""

    st.session_state["breadcrumb_trip"] = None


def render_breadcrumb(result):
    """Display the breadcrumb trail, its trip ID, and its pings."""

    st.subheader(f"Breadcrumb for {result['plate_number']}")

    st.caption(
        f"From {format_timestamp(result['start'])} "
        f"to {format_timestamp(result['end'])}"
    )

    items = result["items"]

    if not items:
        st.warning(
            "No GPS records were found for this vehicle in the "
            "selected interval."
        )
        return

    trip_col, count_col = st.columns(2)

    with trip_col:
        st.metric(
            "Trip ID",
            (
                result["trip_id"]
                if result["trip_id"] is not None
                else "None"
            ),
        )

    with count_col:
        st.metric("GPS pings", len(items))

    if result["trip_id"] is None:
        st.info("No single trip contains every ping in this interval.")

    # Pings come from the API in chronological order, so the
    # line follows the route the vehicle actually drove.
    coordinates = [
        [
            item["geom"]["coordinates"][1],
            item["geom"]["coordinates"][0],
        ]
        for item in items
    ]

    breadcrumb_map = create_base_map()

    folium.PolyLine(
        coordinates,
        color="#1f77b4",
        weight=4,
    ).add_to(breadcrumb_map)

    folium.CircleMarker(
        coordinates[0],
        radius=8,
        color="#ffffff",
        fill=True,
        fill_color="#2ca02c",
        fill_opacity=1,
        tooltip=f"Start: {items[0]['ts']}",
    ).add_to(breadcrumb_map)

    folium.CircleMarker(
        coordinates[-1],
        radius=8,
        color="#ffffff",
        fill=True,
        fill_color="#d62728",
        fill_opacity=1,
        tooltip=f"End: {items[-1]['ts']}",
    ).add_to(breadcrumb_map)

    breadcrumb_map.fit_bounds(coordinates)

    st_folium(
        breadcrumb_map,
        key="breadcrumb_map",
        height=550,
        use_container_width=True,
        returned_objects=[],
    )

    st.subheader("GPS pings")

    table = pd.DataFrame(
        [
            {
                "ping_id": item["ping_id"],
                "ts": item["ts"],
                "speed_kph": item["speed_kph"],
                "heading_deg": item["heading_deg"],
                "longitude": item["geom"]["coordinates"][0],
                "latitude": item["geom"]["coordinates"][1],
            }
            for item in items
        ]
    )

    st.dataframe(
        table,
        hide_index=True,
        width="stretch",
    )


def render():
    """Render the vehicle breadcrumb page."""

    st.title("Vehicle Breadcrumb")

    st.write(
        "Select a vehicle and a time interval to see the route it "
        "followed. Picking one of its trips fills in the times for "
        "you. All times are in UTC."
    )

    try:
        with st.spinner("Loading vehicles..."):
            vehicles = load_vehicles()

    except APIError as error:
        st.error(str(error))
        return

    if not vehicles:
        st.info("There are no vehicles to display.")
        return

    vehicle = st.selectbox(
        "Vehicle",
        vehicles,
        format_func=format_vehicle,
        key="breadcrumb_vehicle",
        on_change=reset_trip,
    )

    try:
        trips = load_vehicle_trips(vehicle["vehicle_id"])

    except APIError as error:
        st.error(str(error))
        return

    st.selectbox(
        "Trip (optional)",
        [None] + trips,
        format_func=format_trip,
        key="breadcrumb_trip",
        on_change=fill_interval_from_trip,
    )

    # Start with something useful the first time the page opens.
    if "breadcrumb_start_date" not in st.session_state:
        now = datetime.now(timezone.utc).replace(second=0, microsecond=0)
        set_interval(now - timedelta(hours=1), now)

    with st.form("breadcrumb_form"):
        start_col, end_col = st.columns(2)

        with start_col:
            start_date = st.date_input(
                "Start date",
                key="breadcrumb_start_date",
            )

            start_time = st.time_input(
                "Start time",
                key="breadcrumb_start_time",
                step=60,
            )

        with end_col:
            end_date = st.date_input(
                "End date",
                key="breadcrumb_end_date",
            )

            end_time = st.time_input(
                "End time",
                key="breadcrumb_end_time",
                step=60,
            )

        submitted = st.form_submit_button(
            "Show breadcrumb",
            width="stretch",
        )

    if submitted:
        start = datetime.combine(start_date, start_time, tzinfo=timezone.utc)
        end = datetime.combine(end_date, end_time, tzinfo=timezone.utc)

        st.session_state["breadcrumb_result"] = None

        if start >= end:
            st.error("The start time must be before the end time.")
            return

        try:
            with st.spinner("Loading GPS history..."):
                items, trip_id = load_breadcrumb(
                    vehicle["vehicle_id"],
                    start,
                    end,
                )

        except APIError as error:
            st.error(str(error))
            return

        st.session_state["breadcrumb_result"] = {
            "plate_number": vehicle["plate_number"],
            "start": start,
            "end": end,
            "items": items,
            "trip_id": trip_id,
        }

    result = st.session_state.get("breadcrumb_result")

    if result is not None:
        render_breadcrumb(result)
