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


def clear_bbox_filter(key):
    """Clear the active bbox and all coordinate input fields."""

    st.session_state[f"{key}_bbox"] = None

    for coordinate in (
        "min_lon",
        "max_lon",
        "min_lat",
        "max_lat",
    ):
        st.session_state[f"{key}_bbox_{coordinate}"] = None


def render_bbox_form(key: str):
    """
    Render the coordinate-entry bbox filter and return the active bbox.

    The active bbox is kept in session state, so it survives the
    reruns caused by clicking on the map.
    """

    state_key = f"{key}_bbox"

    if state_key not in st.session_state:
        st.session_state[state_key] = None

    # Restore active coordinates when returning to the page.
    active_bbox = st.session_state[state_key]

    coordinate_keys = {
        "min_lon": f"{key}_bbox_min_lon",
        "max_lon": f"{key}_bbox_max_lon",
        "min_lat": f"{key}_bbox_min_lat",
        "max_lat": f"{key}_bbox_max_lat",
    }

    coordinate_indices = {
        "min_lon": 0,
        "min_lat": 1,
        "max_lon": 2,
        "max_lat": 3,
    }

    for coordinate, widget_key in coordinate_keys.items():
        if widget_key not in st.session_state:
            st.session_state[widget_key] = (
                active_bbox[coordinate_indices[coordinate]]
                if active_bbox is not None
                else None
            )

    with st.form(f"{key}_bbox_form"):
        st.write("**Bounding box filter**")

        st.caption(
            "Enter the geographic boundaries of the area "
            "you want to explore."
        )

        col1, col2 = st.columns(2)

        with col1:
            min_lon = st.number_input(
                "Min longitude",
                min_value=-180.0,
                max_value=180.0,
                value=None,
                format="%.6f",
                placeholder="West longitude",
                key=coordinate_keys["min_lon"],
                help=(
                    "Western boundary. "
                    "Valid range: -180 to 180 degrees."
                ),
            )

        with col2:
            max_lon = st.number_input(
                "Max longitude",
                min_value=-180.0,
                max_value=180.0,
                value=None,
                format="%.6f",
                placeholder="East longitude",
                key=coordinate_keys["max_lon"],
                help=(
                    "Eastern boundary. "
                    "Valid range: -180 to 180 degrees."
                ),
            )

        col3, col4 = st.columns(2)

        with col3:
            min_lat = st.number_input(
                "Min latitude",
                min_value=-90.0,
                max_value=90.0,
                value=None,
                format="%.6f",
                placeholder="South latitude",
                key=coordinate_keys["min_lat"],
                help=(
                    "Southern boundary. "
                    "Valid range: -90 to 90 degrees."
                ),
            )

        with col4:
            max_lat = st.number_input(
                "Max latitude",
                min_value=-90.0,
                max_value=90.0,
                value=None,
                format="%.6f",
                placeholder="North latitude",
                key=coordinate_keys["max_lat"],
                help=(
                    "Northern boundary. "
                    "Valid range: -90 to 90 degrees."
                ),
            )

        st.caption(
            "Longitude range: -180 to 180 | "
            "Latitude range: -90 to 90"
        )

        apply_col, clear_col = st.columns(2)

        with apply_col:
            applied = st.form_submit_button(
                "Apply filter",
                width="stretch",
                type="primary",
            )

        with clear_col:
            st.form_submit_button(
                "Clear filter",
                width="stretch",
                on_click=clear_bbox_filter,
                args=(key,),
            )

    if applied:
        values = [min_lon, min_lat, max_lon, max_lat]

        if any(value is None for value in values):
            st.error(
                "Please enter all four coordinates "
                "before applying the filter."
            )

        elif not (
            -180.0 <= min_lon <= 180.0
            and -180.0 <= max_lon <= 180.0
        ):
            st.error(
                "Longitude values must be between -180 and 180."
            )

        elif not (
            -90.0 <= min_lat <= 90.0
            and -90.0 <= max_lat <= 90.0
        ):
            st.error(
                "Latitude values must be between -90 and 90."
            )

        elif min_lon >= max_lon:
            st.error(
                "Minimum longitude must be less than "
                "maximum longitude."
            )

        elif min_lat >= max_lat:
            st.error(
                "Minimum latitude must be less than "
                "maximum latitude."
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
            f"min lon {bbox[0]}, max lon {bbox[2]}, "
            f"min lat {bbox[1]}, max lat {bbox[3]}"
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