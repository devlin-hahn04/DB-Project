
"""Latest vehicle pings map with clustering and refresh support."""

from datetime import datetime, timezone
from html import escape
import time

import folium
import pandas as pd
import streamlit as st
from folium.plugins import MarkerCluster
from streamlit_folium import st_folium

from api_client import APIError
from auth import get_authenticated_client
from map_utils import (
    add_bbox_draw_control,
    bbox_to_param,
    create_base_map,
    get_bbox_map_key,
    process_drawn_bbox,
    render_bbox_form,
)


# ---------------------------------------------------------
# Configuration
# ---------------------------------------------------------

TABLE_COLUMNS = [
    "vehicle_id",
    "plate_number",
    "ping_id",
    "ts",
    "speed_kph",
    "latitude",
    "longitude",
]

CACHE_TTL_SECONDS = 30


# ---------------------------------------------------------
# Data retrieval
# ---------------------------------------------------------

def load_latest_pings(bbox, force_refresh=False):
    """
    Retrieve the latest ping of every vehicle through the REST API.

    Cached results are reused for up to CACHE_TTL_SECONDS.
    Manual refresh bypasses the cache.

    Bounding-box filtering is performed by the backend after
    selecting each vehicle's latest GPS ping.
    """

    cached = st.session_state.get(
        "latest_pings_data"
    )

    now = time.monotonic()

    if (
        not force_refresh
        and cached is not None
        and cached["bbox"] == bbox
        and now - cached["fetched_at"] < CACHE_TTL_SECONDS
    ):
        return cached["features"]

    client = get_authenticated_client()

    features = []
    offset = 0

    # Retrieve every page from the REST API.
    while True:
        collection = client.get_latest_pings_geojson(
            bbox=bbox_to_param(bbox),
            limit=100,
            offset=offset,
        )

        page = collection["features"]

        features.extend(page)
        offset += len(page)

        if not page or offset >= collection["count"]:
            break

    # Only replace the cache after a successful retrieval.
    st.session_state["latest_pings_data"] = {
        "bbox": bbox,
        "features": features,
        "fetched_at": time.monotonic(),
        "refreshed_at": datetime.now(timezone.utc),
    }

    return features


# ---------------------------------------------------------
# Formatting helpers
# ---------------------------------------------------------

def get_feature_coordinates(feature):
    """Convert GeoJSON coordinates into Folium latitude/longitude order."""

    longitude, latitude = feature["geometry"]["coordinates"]

    return [latitude, longitude]


def build_popup(feature):
    """Build the popup displayed when an individual marker is clicked."""

    properties = feature["properties"]

    vehicle_id = escape(
        str(properties["vehicle_id"])
    )

    plate_number = escape(
        str(properties["plate_number"])
    )

    ping_id = escape(
        str(properties["ping_id"])
    )

    timestamp = escape(
        str(properties["ts"])
    )

    speed = properties.get("speed_kph")

    speed_text = (
        f"{speed} km/h"
        if speed is not None
        else "Not set"
    )

    speed_text = escape(str(speed_text))

    latitude, longitude = get_feature_coordinates(feature)

    return (
        "<div style='min-width: 200px;'>"
        f"<b>{plate_number}</b><br>"
        f"Vehicle ID: {vehicle_id}<br>"
        f"Ping ID: {ping_id}<br>"
        f"Timestamp: {timestamp}<br>"
        f"Speed: {speed_text}<br>"
        f"Latitude: {latitude:.6f}<br>"
        f"Longitude: {longitude:.6f}"
        "</div>"
    )


def build_table(features):
    """Create a table containing the same records displayed on the map."""

    records = []

    for feature in features:
        properties = feature["properties"]

        latitude, longitude = get_feature_coordinates(
            feature
        )

        records.append(
            {
                "vehicle_id": properties["vehicle_id"],
                "plate_number": properties["plate_number"],
                "ping_id": properties["ping_id"],
                "ts": properties["ts"],
                "speed_kph": properties.get("speed_kph"),
                "latitude": latitude,
                "longitude": longitude,
            }
        )

    return pd.DataFrame(
        records,
        columns=TABLE_COLUMNS,
    )


# ---------------------------------------------------------
# Map rendering
# ---------------------------------------------------------

def create_latest_pings_map(features, bbox):
    """Create a map with clustered and individually selectable vehicles."""

    pings_map = create_base_map(bbox)

    add_bbox_draw_control(pings_map)

    vehicle_cluster = MarkerCluster(
        name="Vehicles",
        options={
            "spiderfyOnMaxZoom": True,
            "showCoverageOnHover": False,
            "zoomToBoundsOnClick": True,
            "maxClusterRadius": 50,
        },
    )

    vehicle_cluster.add_to(pings_map)

    for feature in features:
        properties = feature["properties"]

        location = get_feature_coordinates(
            feature
        )

        vehicle_id = properties["vehicle_id"]
        plate_number = properties["plate_number"]

        # Each vehicle remains an independent marker.
        # MarkerCluster handles nearby and overlapping markers.
        folium.Marker(
            location=location,
            tooltip=(
                f"{plate_number} "
                f"(Vehicle {vehicle_id})"
            ),
            popup=folium.Popup(
                build_popup(feature),
                max_width=320,
            ),
            icon=folium.Icon(
                color="blue",
                icon="car",
                prefix="fa",
            ),
        ).add_to(vehicle_cluster)

    folium.LayerControl(
        collapsed=False,
    ).add_to(pings_map)

    return pings_map


# ---------------------------------------------------------
# Vehicle details
# ---------------------------------------------------------

def render_vehicle_details(features):
    """Display the details of a vehicle selected from the dropdown."""

    if not features:
        st.info(
            "There are no vehicles to display."
        )
        return

    feature_by_vehicle_id = {
        feature["properties"]["vehicle_id"]: feature
        for feature in features
    }

    vehicle_ids = list(
        feature_by_vehicle_id.keys()
    )

    selected_key = "latest_pings_selected_vehicle_id"

    # Clear a selection that no longer exists after a bbox change.
    if st.session_state.get(selected_key) not in vehicle_ids:
        st.session_state[selected_key] = None

    selected_vehicle_id = st.selectbox(
        "Select a vehicle",
        options=vehicle_ids,
        index=None,
        placeholder="Choose a vehicle",
        format_func=lambda vehicle_id: (
            f"{feature_by_vehicle_id[vehicle_id]['properties']['plate_number']} "
            f"(ID {vehicle_id})"
        ),
        key=selected_key,
    )

    if selected_vehicle_id is None:
        st.info(
            "Select a vehicle to see its GPS information. "
            "You can also click its marker on the map."
        )
        return

    selected = feature_by_vehicle_id[
        selected_vehicle_id
    ]

    properties = selected["properties"]

    latitude, longitude = get_feature_coordinates(
        selected
    )

    st.divider()

    st.metric(
        "Vehicle ID",
        properties["vehicle_id"],
    )

    st.metric(
        "Plate number",
        properties["plate_number"],
    )

    st.metric(
        "Ping ID",
        properties["ping_id"],
    )

    speed = properties.get("speed_kph")

    st.metric(
        "Speed",
        f"{speed} km/h" if speed is not None else "Not set",
    )

    st.write(
        f"**Timestamp:** {properties['ts']}"
    )

    st.write(
        f"**Latitude:** {latitude:.6f}"
    )

    st.write(
        f"**Longitude:** {longitude:.6f}"
    )


# ---------------------------------------------------------
# Main page
# ---------------------------------------------------------

def render():
    """Render the latest vehicle pings page."""

    st.title("Latest Vehicle Pings")

    st.write(
        "The most recent location of every vehicle. "
        "Nearby vehicles are grouped together. Zoom in or "
        "click a cluster to inspect individual vehicles. "
        "Filter vehicle locations by entering coordinates "
        "or drawing a rectangle on the map."
    )

    # -----------------------------------------------------
    # Bounding box filter
    # -----------------------------------------------------

    bbox = render_bbox_form(
        "latest_pings"
    )

    # -----------------------------------------------------
    # Manual refresh
    # -----------------------------------------------------

    refresh_col, status_col = st.columns([1, 3])

    with refresh_col:
        force_refresh = st.button(
            "Refresh now",
            width="stretch",
            key="latest_pings_refresh",
        )

    # -----------------------------------------------------
    # Load latest vehicle locations
    # -----------------------------------------------------

    try:
        with st.spinner(
            "Loading latest vehicle pings..."
        ):
            features = load_latest_pings(
                bbox,
                force_refresh=force_refresh,
            )

    except APIError as error:
        st.error(str(error))
        return

    cached = st.session_state.get(
        "latest_pings_data"
    )

    if cached is not None:
        refreshed_at = cached["refreshed_at"]

        with status_col:
            st.caption(
                "Last refreshed: "
                f"{refreshed_at.strftime('%Y-%m-%d %H:%M:%S UTC')}"
            )

            st.caption(
                f"Cache lifetime: {CACHE_TTL_SECONDS} seconds. "
                "The next page rerun after expiration fetches fresh data."
            )

    # -----------------------------------------------------
    # Results summary
    # -----------------------------------------------------

    st.write(
        f"Showing **{len(features)}** vehicles."
    )

    if not features:
        st.info(
            "No vehicles have GPS records matching the selected filter."
        )

    # -----------------------------------------------------
    # Map and selected vehicle information
    # -----------------------------------------------------

    map_col, details_col = st.columns([3, 1])

    with map_col:
        st.caption(
            "Use the rectangle tool on the map to draw "
            "a bounding box. Drawing a new rectangle replaces "
            "the active filter."
        )

        pings_map = create_latest_pings_map(
            features,
            bbox,
        )

        map_state = st_folium(
            pings_map,
            key=get_bbox_map_key("latest_pings"),
            height=550,
            width="stretch",
            returned_objects=["all_drawings"],
        )

        process_drawn_bbox(
            "latest_pings",
            map_state,
        )

    with details_col:
        st.subheader("Vehicle details")

        render_vehicle_details(
            features
        )

    # -----------------------------------------------------
    # Complete vehicle table
    # -----------------------------------------------------

    st.subheader("Latest pings on the map")

    table = build_table(
        features
    )

    st.dataframe(
        table,
        hide_index=True,
        width="stretch",
    )
