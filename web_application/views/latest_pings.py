"""Latest vehicle pings map and table."""

import folium
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

from api_client import APIError
from auth import get_authenticated_client
from map_utils import (
    bbox_to_param,
    create_base_map,
    get_selected_properties,
    render_bbox_form,
)


TABLE_COLUMNS = ["vehicle_id", "plate_number", "ping_id", "ts", "speed_kph"]


def load_latest_pings(bbox):
    """
    Retrieve the latest ping of every vehicle through the REST API.

    Results are kept in session state, so clicking on the map
    does not request the same data again.
    """

    cached = st.session_state.get("latest_pings_data")

    if cached is not None and cached["bbox"] == bbox:
        return cached["features"]

    client = get_authenticated_client()

    features = []
    offset = 0

    # The API returns one page at a time, so keep requesting
    # pages until every vehicle has been retrieved.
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

    st.session_state["latest_pings_data"] = {
        "bbox": bbox,
        "features": features,
    }

    return features


def render():
    """Render the latest vehicle pings page."""

    st.title("Latest Vehicle Pings")

    st.write(
        "The most recent location of every vehicle. Click a marker "
        "to see the details of that ping, or filter the vehicles "
        "with a bounding box."
    )

    bbox = render_bbox_form("latest_pings")

    try:
        with st.spinner("Loading latest vehicle pings..."):
            features = load_latest_pings(bbox)

    except APIError as error:
        st.error(str(error))
        return

    st.write(f"Showing **{len(features)}** vehicles.")

    pings_map = create_base_map(bbox)

    if features:
        folium.GeoJson(
            {
                "type": "FeatureCollection",
                "features": features,
            },
            name="Latest Pings",
            marker=folium.CircleMarker(
                radius=8,
                fill=True,
            ),
            style_function=lambda feature: {
                "color": "#ffffff",
                "weight": 2,
                "fillColor": "#1f77b4",
                "fillOpacity": 0.9,
            },
            highlight_function=lambda feature: {
                "fillColor": "#ff7f0e",
            },
            tooltip=folium.GeoJsonTooltip(
                fields=["plate_number"],
                aliases=["Plate"],
            ),
            popup=folium.GeoJsonPopup(
                fields=TABLE_COLUMNS,
                aliases=[
                    "Vehicle ID",
                    "Plate",
                    "Ping ID",
                    "Timestamp",
                    "Speed (km/h)",
                ],
            ),
        ).add_to(pings_map)

    map_col, details_col = st.columns([3, 1])

    with map_col:
        map_state = st_folium(
            pings_map,
            key="latest_pings_map",
            height=550,
            use_container_width=True,
            returned_objects=["last_active_drawing"],
        )

    with details_col:
        st.subheader("Selected vehicle")

        selected = get_selected_properties(map_state)

        if selected is None:
            st.info("Click a vehicle on the map.")

        else:
            st.metric("Vehicle ID", selected["vehicle_id"])
            st.metric("Plate number", selected["plate_number"])
            st.metric("Ping ID", selected["ping_id"])

            speed = selected.get("speed_kph")

            st.metric(
                "Speed",
                f"{speed} km/h" if speed is not None else "Not set",
            )

            st.write(f"**Timestamp:** {selected['ts']}")

    st.subheader("Latest pings on the map")

    table = pd.DataFrame(
        [feature["properties"] for feature in features],
        columns=TABLE_COLUMNS,
    )

    st.dataframe(
        table,
        hide_index=True,
        width="stretch",
    )
