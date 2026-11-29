"""Shared map, bounding-box, and GeoJSON helpers for the map pages."""

import folium
import streamlit as st


# Mayagüez, Puerto Rico: 
DEFAULT_CENTER = [18.2011, -67.1453]
DEFAULT_ZOOM = 13


def bbox_to_param(bbox):
    """Format a bbox as the minLon,minLat,maxLon,maxLat API parameter."""

    if bbox is None:
        return None

    return ",".join(str(value) for value in bbox)


def render_bbox_form(key: str):
    """
    Render the coordinate-entry bbox filter and return the active bbox.

    The active bbox is kept in session state, so it survives the
    reruns caused by clicking on the map.
    """

    state_key = f"{key}_bbox"

    if state_key not in st.session_state:
        st.session_state[state_key] = None

    with st.form(f"{key}_bbox_form"):
        st.write("**Bounding box filter**")

        col1, col2, col3, col4 = st.columns(4)

        with col1:
            min_lon = st.number_input(
                "Min longitude",
                min_value=-180.0,
                max_value=180.0,
                value=None,
                format="%.6f",
                placeholder="-67.2100",
            )

        with col2:
            min_lat = st.number_input(
                "Min latitude",
                min_value=-90.0,
                max_value=90.0,
                value=None,
                format="%.6f",
                placeholder="18.1800",
            )

        with col3:
            max_lon = st.number_input(
                "Max longitude",
                min_value=-180.0,
                max_value=180.0,
                value=None,
                format="%.6f",
                placeholder="-67.1200",
            )

        with col4:
            max_lat = st.number_input(
                "Max latitude",
                min_value=-90.0,
                max_value=90.0,
                value=None,
                format="%.6f",
                placeholder="18.2600",
            )

        apply_col, clear_col = st.columns(2)

        with apply_col:
            applied = st.form_submit_button(
                "Apply filter",
                width="stretch",
            )

        with clear_col:
            cleared = st.form_submit_button(
                "Clear filter",
                width="stretch",
            )

    if cleared:
        st.session_state[state_key] = None

    elif applied:
        values = [min_lon, min_lat, max_lon, max_lat]

        if any(value is None for value in values):
            st.error("Please enter all four coordinates.")

        elif min_lon >= max_lon or min_lat >= max_lat:
            st.error(
                "Minimum values must be less than maximum values."
            )

        else:
            st.session_state[state_key] = (
                min_lon,
                min_lat,
                max_lon,
                max_lat,
            )

    bbox = st.session_state[state_key]

    if bbox is None:
        st.caption("No filter applied. Showing all records.")

    else:
        st.caption(
            "Active filter: "
            f"min lon {bbox[0]}, min lat {bbox[1]}, "
            f"max lon {bbox[2]}, max lat {bbox[3]}"
        )

    return bbox


def create_base_map(bbox=None):
    """Create an OpenStreetMap map, zoomed to the bbox when one is set."""

    base_map = folium.Map(
        location=DEFAULT_CENTER,
        zoom_start=DEFAULT_ZOOM,
        tiles="OpenStreetMap",
    )

    if bbox is not None:
        min_lon, min_lat, max_lon, max_lat = bbox

        # Outline the selected area so users can see the filter.
        folium.Rectangle(
            bounds=[[min_lat, min_lon], [max_lat, max_lon]],
            color="#d62728",
            weight=2,
            fill=False,
            dash_array="6",
        ).add_to(base_map)

        base_map.fit_bounds(
            [[min_lat, min_lon], [max_lat, max_lon]]
        )

    return base_map


def get_selected_properties(map_state):
    """Return the properties of the feature the user clicked, if any."""

    if not map_state:
        return None

    feature = map_state.get("last_active_drawing")

    if not feature:
        return None

    return feature.get("properties")
