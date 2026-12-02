"""Interactive road segments map and table."""

import folium
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

from api_client import APIError
from auth import get_authenticated_client
from map_utils import (
    add_bbox_draw_control,
    bbox_to_param,
    create_base_map,
    get_bbox_map_key,
    get_selected_properties,
    process_drawn_bbox,
    render_bbox_form,
)


TABLE_COLUMNS = [
    "road_id",
    "name",
    "speed_limit_kph",
    "is_oneway",
    "direction",
    "created_at",
]


def load_road_segments(bbox):
    """
    Retrieve the road segments for a bbox through the REST API.

    Results are kept in session state, so clicking on the map
    does not request the same data again.
    """

    cached = st.session_state.get("road_segments_data")

    if cached is not None and cached["bbox"] == bbox:
        return cached["features"]

    client = get_authenticated_client()

    features = []
    offset = 0

    # The API returns one page at a time, so keep requesting
    # pages until every road segment has been retrieved.
    while True:
        collection = client.get_road_segments_geojson(
            bbox=bbox_to_param(bbox),
            limit=15000,
            offset=offset,
        )

        page = collection["features"]
        features.extend(page)
        offset += len(page)

        if not page or offset >= collection["count"]:
            break

    st.session_state["road_segments_data"] = {
        "bbox": bbox,
        "features": features,
    }

    return features


def render():
    """Render the road segments page."""

    st.title("Road Segments")

    st.write(
        "Road segments from the REST API. Click a road on the map to "
        "see its street name and speed limit. Filter road segments "
        "by entering coordinates or drawing a rectangle on the map."
    )

    bbox = render_bbox_form("road_segments")

    try:
        with st.spinner("Loading road segments..."):
            features = load_road_segments(bbox)

    except APIError as error:
        st.error(str(error))
        return

    st.write(f"Showing **{len(features)}** road segments.")

    # The map and the table are built from the same features,
    # so they always contain exactly the same records.
    road_map = create_base_map(bbox)

    add_bbox_draw_control(road_map)

    if features:
        folium.GeoJson(
            {
                "type": "FeatureCollection",
                "features": features,
            },
            name="Road Segments",
            style_function=lambda feature: {
                "color": "#1f77b4",
                "weight": 3,
            },
            highlight_function=lambda feature: {
                "color": "#ff7f0e",
                "weight": 6,
            },
            tooltip=folium.GeoJsonTooltip(
                fields=["name"],
                aliases=["Street"],
            ),
            popup=folium.GeoJsonPopup(
                fields=["name", "speed_limit_kph"],
                aliases=["Street", "Speed limit (km/h)"],
            ),
        ).add_to(road_map)

    map_col, details_col = st.columns([3, 1])

    with map_col:
        st.caption(
            "Use the rectangle tool on the map to draw "
            "a bounding box. Drawing a new rectangle replaces "
            "the active filter."
        )

        map_state = st_folium(
            road_map,
            key=get_bbox_map_key("road_segments"),
            height=550,
            width="stretch",
            returned_objects=[
                "last_active_drawing",
                "all_drawings",
            ],
        )

        process_drawn_bbox(
            "road_segments",
            map_state,
        )

    with details_col:
        st.subheader("Selected road segment")

        selected = get_selected_properties(
            map_state,
            features,
            "road_id",
        )

        if selected is None:
            st.info("Click a road segment on the map.")

        else:
            st.metric("Street name", selected["name"])

            speed_limit = selected.get("speed_limit_kph")

            st.metric(
                "Speed limit",
                (
                    f"{speed_limit} km/h"
                    if speed_limit is not None
                    else "Not set"
                ),
            )

    st.subheader("Road segments on the map")

    table = pd.DataFrame(
        [feature["properties"] for feature in features],
        columns=TABLE_COLUMNS,
    )

    st.dataframe(
        table,
        hide_index=True,
        width="stretch",
    )
