"""Interactive parking areas map and table."""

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


TABLE_COLUMNS = ["parking_area_id", "name", "capacity", "created_at"]


def load_parking_areas(bbox):
    """
    Retrieve the parking areas for a bbox through the REST API.

    Results are kept in session state, so clicking on the map
    does not request the same data again.
    """

    cached = st.session_state.get("parking_areas_data")

    if cached is not None and cached["bbox"] == bbox:
        return cached["features"]

    client = get_authenticated_client()

    features = []
    offset = 0

    # The API returns one page at a time, so keep requesting
    # pages until every parking area has been retrieved.
    while True:
        collection = client.get_parking_areas_geojson(
            bbox=bbox_to_param(bbox),
            limit=1000,
            offset=offset,
        )

        page = collection["features"]
        features.extend(page)
        offset += len(page)

        if not page or offset >= collection["count"]:
            break

    st.session_state["parking_areas_data"] = {
        "bbox": bbox,
        "features": features,
    }

    return features


def render():
    """Render the parking areas page."""

    st.title("Parking Areas")

    st.write(
        "Parking areas from the REST API. Click a parking area on the "
        "map to see its ID and capacity. Filter parking areas by "
        "entering coordinates or drawing a rectangle on the map."
    )

    bbox = render_bbox_form("parking_areas")

    try:
        with st.spinner("Loading parking areas..."):
            features = load_parking_areas(bbox)

    except APIError as error:
        st.error(str(error))
        return

    st.write(f"Showing **{len(features)}** parking areas.")

    parking_map = create_base_map(bbox)

    add_bbox_draw_control(parking_map)

    if features:
        folium.GeoJson(
            {
                "type": "FeatureCollection",
                "features": features,
            },
            name="Parking Areas",
            style_function=lambda feature: {
                "color": "#1f77b4",
                "weight": 2,
                "fillColor": "#1f77b4",
                "fillOpacity": 0.3,
            },
            highlight_function=lambda feature: {
                "weight": 4,
                "fillOpacity": 0.6,
            },
            tooltip=folium.GeoJsonTooltip(
                fields=["parking_area_id", "name"],
                aliases=["ID", "Name"],
            ),
            popup=folium.GeoJsonPopup(
                fields=["parking_area_id", "capacity"],
                aliases=["ID", "Capacity"],
            ),
        ).add_to(parking_map)

    map_col, details_col = st.columns([3, 1])

    with map_col:
        st.caption(
            "Use the rectangle tool on the map to draw "
            "a bounding box. Drawing a new rectangle replaces "
            "the active filter."
        )

        map_state = st_folium(
            parking_map,
            key=get_bbox_map_key("parking_areas"),
            height=550,
            width="stretch",
            returned_objects=[
                "last_active_drawing",
                "all_drawings",
            ],
        )

        process_drawn_bbox(
            "parking_areas",
            map_state,
        )

    with details_col:
        st.subheader("Selected parking area")

        selected = get_selected_properties(
            map_state,
            features,
            "parking_area_id",
        )

        if selected is None:
            st.info("Click a parking area on the map.")

        else:
            st.metric("Parking area ID", selected["parking_area_id"])

            capacity = selected.get("capacity")

            st.metric(
                "Capacity",
                capacity if capacity is not None else "Not set",
            )

    st.subheader("Parking areas on the map")

    table = pd.DataFrame(
        [feature["properties"] for feature in features],
        columns=TABLE_COLUMNS,
    )

    st.dataframe(
        table,
        hide_index=True,
        width="stretch",
    )
