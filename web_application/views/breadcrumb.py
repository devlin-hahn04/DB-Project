
"""Vehicle breadcrumb map with GPS pings grouped by trip."""

from datetime import datetime, timedelta, timezone
from html import escape

import folium
import pandas as pd
import streamlit as st
from folium.plugins import MarkerCluster
from streamlit_folium import st_folium

from api_client import APIError
from auth import get_authenticated_client
from map_utils import create_base_map


TRIP_COLORS = [
    "#1f77b4",
    "#ff7f0e",
    "#2ca02c",
    "#9467bd",
    "#8c564b",
    "#e377c2",
    "#17becf",
    "#bcbd22",
]


def parse_timestamp(value: str):
    """Convert an API timestamp into a timezone-aware datetime."""

    return datetime.fromisoformat(
        value.replace("Z", "+00:00")
    )


def format_timestamp(value: datetime):
    """Format a datetime as the RFC 3339 timestamp the API expects."""

    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def format_vehicle(vehicle):
    """Label used for a vehicle in the vehicle dropdown."""

    return (
        f"{vehicle['plate_number']} "
        f"(ID {vehicle['vehicle_id']})"
    )


def format_trip(trip):
    """Label used for a trip in the trip dropdown."""

    if trip is None:
        return "Enter times manually"

    return (
        f"Trip {trip['trip_id']}: "
        f"{trip['start_ts']} to {trip['end_ts']}"
    )


def ping_coordinates(item):
    """Convert GeoJSON [longitude, latitude] to Folium [latitude, longitude]."""

    longitude, latitude = item["geom"]["coordinates"]

    return [latitude, longitude]


def load_vehicles():
    """Retrieve every vehicle through the REST API."""

    cached = st.session_state.get("breadcrumb_vehicles")

    if cached is not None:
        return cached

    client = get_authenticated_client()

    vehicles = []
    offset = 0

    while True:
        response = client.get_vehicles(
            limit=100,
            offset=offset,
        )

        page = response["items"]
        vehicles.extend(page)
        offset += len(page)

        if not page or offset >= response["count"]:
            break

    st.session_state["breadcrumb_vehicles"] = vehicles

    return vehicles


def load_vehicle_trips(vehicle_id: int):
    """Retrieve every trip of a vehicle through the REST API."""

    cached = st.session_state.setdefault(
        "breadcrumb_trips",
        {},
    )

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



def load_breadcrumb(
    vehicle_id: int,
    start: datetime,
    end: datetime,
):
    """
    Retrieve the complete GPS history for a vehicle and interval.

    This uses the existing vehicle-pings endpoint instead of the
    breadcrumb endpoint. Trip association is handled locally so
    overlapping trip intervals do not prevent GPS history retrieval.
    """

    client = get_authenticated_client()

    items = []
    offset = 0

    while True:
        response = client.get(
            f"/api/v1/vehicles/{vehicle_id}/pings",
            params={
                "from_ts": format_timestamp(start),
                "to_ts": format_timestamp(end),
                "limit": 1000,
                "offset": offset,
            },
        )

        page = response["items"]
        items.extend(page)
        offset += len(page)

        if not page or offset >= response["count"]:
            break

    return items


def associate_pings_with_trips(items, trips):
    """
    Associate GPS pings with trips using their timestamp intervals.

    A ping is assigned only when exactly one trip contains its
    timestamp.

    Zero matching trips:
        Unassigned ping.

    One matching trip:
        Successfully associated ping.

    Multiple matching trips:
        Ambiguous ping.
    """

    trip_intervals = []

    for trip in trips:
        trip_start = parse_timestamp(trip["start_ts"])
        trip_end = parse_timestamp(trip["end_ts"])

        if trip_start <= trip_end:
            trip_intervals.append(
                (trip, trip_start, trip_end)
            )

    trip_intervals.sort(
        key=lambda entry: (
            entry[1],
            entry[0]["trip_id"],
        )
    )

    trip_groups = {}
    unassigned = []
    ambiguous = []
    assignments = {}

    ordered_items = sorted(
        items,
        key=lambda item: (
            parse_timestamp(item["ts"]),
            item["ping_id"],
        ),
    )

    for item in ordered_items:
        ping_time = parse_timestamp(item["ts"])

        matching_trips = [
            trip
            for trip, trip_start, trip_end in trip_intervals
            if trip_start <= ping_time <= trip_end
        ]

        ping_id = item["ping_id"]

        if len(matching_trips) == 1:
            trip = matching_trips[0]
            trip_id = trip["trip_id"]

            trip_groups.setdefault(
                trip_id,
                [],
            ).append(item)

            assignments[ping_id] = {
                "trip_id": trip_id,
                "association": "Matched",
            }

        elif len(matching_trips) == 0:
            unassigned.append(item)

            assignments[ping_id] = {
                "trip_id": None,
                "association": "Unassigned",
            }

        else:
            ambiguous.append(item)

            assignments[ping_id] = {
                "trip_id": None,
                "association": "Ambiguous",
            }

    matched_groups = []

    for trip, _, _ in trip_intervals:
        trip_id = trip["trip_id"]
        group = trip_groups.get(trip_id, [])

        if group:
            matched_groups.append(
                (trip, group)
            )

    return (
        matched_groups,
        unassigned,
        ambiguous,
        assignments,
        ordered_items,
    )


def add_unassigned_ping_layer(
    breadcrumb_map,
    items,
    layer_name,
    marker_color,
    status,
):
    """Display unassigned or ambiguous pings as independent markers."""

    if not items:
        return

    cluster = MarkerCluster(
        name=f"{layer_name} ({len(items)})",
        options={
            "spiderfyOnMaxZoom": True,
            "showCoverageOnHover": False,
        },
    )

    for item in items:
        location = ping_coordinates(item)

        popup = folium.Popup(
            (
                f"<b>{status} GPS ping</b><br>"
                f"Ping ID: {item['ping_id']}<br>"
                f"Timestamp: {escape(str(item['ts']))}"
            ),
            max_width=300,
        )

        folium.Marker(
            location=location,
            tooltip=f"{status} ping {item['ping_id']}",
            popup=popup,
            icon=folium.Icon(
                color=marker_color,
                icon="info-sign",
            ),
        ).add_to(cluster)

    cluster.add_to(breadcrumb_map)


def render_breadcrumb(result):
    """Display independent trip routes, unmatched pings, and GPS history."""

    st.subheader(
        f"Breadcrumb for {result['plate_number']}"
    )

    st.caption(
        f"From {format_timestamp(result['start'])} "
        f"to {format_timestamp(result['end'])}"
    )

    items = result["items"]
    trips = result["trips"]

    if not items:
        st.warning(
            "No GPS records were found for this vehicle "
            "in the selected interval."
        )
        return

    (
        matched_groups,
        unassigned,
        ambiguous,
        assignments,
        ordered_items,
    ) = associate_pings_with_trips(
        items,
        trips,
    )

    unmatched_count = len(unassigned) + len(ambiguous)

    trip_col, count_col, unmatched_col = st.columns(3)

    with trip_col:
        st.metric(
            "Trips identified",
            len(matched_groups),
        )

    with count_col:
        st.metric(
            "GPS pings",
            len(items),
        )

    with unmatched_col:
        st.metric(
            "Unassigned / ambiguous",
            unmatched_count,
        )

    if not matched_groups:
        st.warning(
            "No GPS pings could be unambiguously associated "
            "with a trip in this interval. The unmatched "
            "locations are displayed separately."
        )

    if unassigned:
        st.info(
            f"{len(unassigned)} GPS pings do not fall inside "
            "any recorded trip interval. They are not connected "
            "to a trip route."
        )

    if ambiguous:
        st.warning(
            f"{len(ambiguous)} GPS pings fall inside multiple "
            "trip intervals. They are displayed separately "
            "rather than being assigned arbitrarily."
        )

    st.caption(
        "Each trip has its own route. Unassigned and ambiguous "
        "GPS pings are displayed as individual markers."
    )

    breadcrumb_map = create_base_map()

    all_coordinates = [
        ping_coordinates(item)
        for item in ordered_items
    ]

    # -----------------------------------------------------
    # Draw one independent route per trip
    # -----------------------------------------------------

    for index, (trip, trip_items) in enumerate(matched_groups):
        trip_id = trip["trip_id"]

        trip_items = sorted(
            trip_items,
            key=lambda item: (
                parse_timestamp(item["ts"]),
                item["ping_id"],
            ),
        )

        coordinates = [
            ping_coordinates(item)
            for item in trip_items
        ]

        trip_color = TRIP_COLORS[
            index % len(TRIP_COLORS)
        ]

        trip_layer = folium.FeatureGroup(
            name=f"Trip {trip_id}",
            show=True,
        )

        # Draw the route only within this trip.
        if len(coordinates) >= 2:
            folium.PolyLine(
                coordinates,
                color=trip_color,
                weight=4,
                opacity=0.85,
                tooltip=(
                    f"Trip {trip_id} "
                    f"({len(trip_items)} GPS pings)"
                ),
            ).add_to(trip_layer)

            # Start marker
            start_ping = trip_items[0]

            folium.CircleMarker(
                coordinates[0],
                radius=8,
                color="#ffffff",
                fill=True,
                fill_color="#2ca02c",
                fill_opacity=1,
                tooltip=f"Trip {trip_id} start",
                popup=(
                    f"Start: {escape(str(start_ping['ts']))}"
                    f"<br>Ping ID: {start_ping['ping_id']}"
                ),
            ).add_to(trip_layer)

            # End marker
            end_ping = trip_items[-1]

            folium.CircleMarker(
                coordinates[-1],
                radius=8,
                color="#ffffff",
                fill=True,
                fill_color="#d62728",
                fill_opacity=1,
                tooltip=f"Trip {trip_id} end",
                popup=(
                    f"End: {escape(str(end_ping['ts']))}"
                    f"<br>Ping ID: {end_ping['ping_id']}"
                ),
            ).add_to(trip_layer)

        else:
            # A trip with one recorded ping has no line to draw.
            folium.CircleMarker(
                coordinates[0],
                radius=7,
                color="#ffffff",
                fill=True,
                fill_color=trip_color,
                fill_opacity=1,
                tooltip=f"Trip {trip_id}: one GPS ping",
                popup=f"Ping ID: {trip_items[0]['ping_id']}",
            ).add_to(trip_layer)

        trip_layer.add_to(breadcrumb_map)

    # -----------------------------------------------------
    # Display pings without a unique trip association
    # -----------------------------------------------------

    add_unassigned_ping_layer(
        breadcrumb_map,
        unassigned,
        "Unassigned GPS pings",
        "gray",
        "Unassigned",
    )

    add_unassigned_ping_layer(
        breadcrumb_map,
        ambiguous,
        "Ambiguous GPS pings",
        "orange",
        "Ambiguous",
    )

    # -----------------------------------------------------
    # Map positioning and layer controls
    # -----------------------------------------------------

    if len(all_coordinates) == 1:
        breadcrumb_map.location = all_coordinates[0]
        breadcrumb_map.zoom_start = 15

    elif len(all_coordinates) > 1:
        breadcrumb_map.fit_bounds(all_coordinates)

    folium.LayerControl(
        collapsed=False,
    ).add_to(breadcrumb_map)

    st_folium(
        breadcrumb_map,
        key="breadcrumb_map",
        height=550,
        use_container_width=True,
        returned_objects=[],
    )

    # -----------------------------------------------------
    # GPS history table
    # -----------------------------------------------------

    st.subheader("GPS pings")

    table_records = []

    for item in ordered_items:
        longitude, latitude = item["geom"]["coordinates"]

        association = assignments[item["ping_id"]]

        table_records.append(
            {
                "ping_id": item["ping_id"],
                "ts": item["ts"],
                "trip_id": association["trip_id"],
                "association": association["association"],
                "speed_kph": item.get("speed_kph"),
                "heading_deg": item.get("heading_deg"),
                "longitude": longitude,
                "latitude": latitude,
            }
        )

    table = pd.DataFrame(table_records)

    st.dataframe(
        table,
        hide_index=True,
        width="stretch",
    )


def set_interval(start: datetime, end: datetime):
    """Fill the start and end inputs with an interval."""

    st.session_state["breadcrumb_start_date"] = start.date()
    st.session_state["breadcrumb_start_time"] = start.time()
    st.session_state["breadcrumb_end_date"] = end.date()
    st.session_state["breadcrumb_end_time"] = end.time()


def fill_interval_from_trip():
    """Use the selected trip's start and end times as the interval."""

    st.session_state["breadcrumb_result"] = None

    trip = st.session_state["breadcrumb_trip"]

    if trip is None:
        return

    # Round the start down and the end up to whole minutes.
    start = parse_timestamp(
        trip["start_ts"]
    ).replace(
        second=0,
        microsecond=0,
    )

    end = parse_timestamp(trip["end_ts"])

    if end.second or end.microsecond:
        end = end.replace(
            second=0,
            microsecond=0,
        ) + timedelta(minutes=1)

    set_interval(start, end)


def reset_trip():
    """Clear the selected trip and previous result when changing vehicles."""

    st.session_state["breadcrumb_trip"] = None
    st.session_state["breadcrumb_result"] = None


def render():
    """Render the vehicle breadcrumb page."""

    st.title("Vehicle Breadcrumb")

    st.write(
        "Select a vehicle and a time interval to see the routes "
        "it followed. Picking one of its trips fills in the times "
        "for you. All times are in UTC."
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
        trips = load_vehicle_trips(
            vehicle["vehicle_id"]
        )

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

    # Set a useful default interval on first page load.
    if "breadcrumb_start_date" not in st.session_state:
        now = datetime.now(
            timezone.utc
        ).replace(
            second=0,
            microsecond=0,
        )

        set_interval(
            now - timedelta(hours=1),
            now,
        )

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
        start = datetime.combine(
            start_date,
            start_time,
            tzinfo=timezone.utc,
        )

        end = datetime.combine(
            end_date,
            end_time,
            tzinfo=timezone.utc,
        )

        st.session_state["breadcrumb_result"] = None

        if start >= end:
            st.error(
                "The start time must be before the end time."
            )
            return

        try:
            with st.spinner(
                "Loading GPS history..."
            ):
                items = load_breadcrumb(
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
            "trips": trips,
        }

    result = st.session_state.get(
        "breadcrumb_result"
    )

    if result is not None:
        render_breadcrumb(result)
