"""Shared map, bounding-box, and GeoJSON helpers for the map pages."""

import math

import folium
import streamlit as st
from folium.plugins import Draw


# Mayagüez, Puerto Rico:
DEFAULT_CENTER = [18.2011, -67.1453]
DEFAULT_ZOOM = 13

BBOX_COORDINATES = (
    "min_lon",
    "min_lat",
    "max_lon",
    "max_lat",
)

def bbox_to_param(bbox):
    """Format a bbox as the minLon,minLat,maxLon,maxLat API parameter."""

    if bbox is None:
        return None

    return ",".join(str(value) for value in bbox)

def validate_bbox(bbox):
    """Validate and normalize a bounding box."""

    if not isinstance(bbox, (tuple, list)) or len(bbox) != 4:
        raise ValueError(
            "Please enter all four coordinates "
            "before applying the filter."
        )

    if any(value is None for value in bbox):
        raise ValueError(
            "Please enter all four coordinates "
            "before applying the filter."
        )

    try:
        min_lon, min_lat, max_lon, max_lat = (
            float(value) for value in bbox
        )
    except (TypeError, ValueError, OverflowError):
        raise ValueError(
            "Bounding box coordinates must be valid numbers."
        ) from None

    if not all(
        math.isfinite(value)
        for value in (
            min_lon,
            min_lat,
            max_lon,
            max_lat,
        )
    ):
        raise ValueError(
            "Bounding box coordinates must be finite numbers."
        )

    if not (
        -180.0 <= min_lon <= 180.0
        and -180.0 <= max_lon <= 180.0
    ):
        raise ValueError(
            "Longitude values must be between -180 and 180."
        )

    if not (
        -90.0 <= min_lat <= 90.0
        and -90.0 <= max_lat <= 90.0
    ):
        raise ValueError(
            "Latitude values must be between -90 and 90."
        )

    if min_lon >= max_lon:
        raise ValueError(
            "Minimum longitude must be less than "
            "maximum longitude."
        )

    if min_lat >= max_lat:
        raise ValueError(
            "Minimum latitude must be less than "
            "maximum latitude."
        )

    return min_lon, min_lat, max_lon, max_lat

def reset_bbox_map(key):
    """Remount the map to discard previous drawing events."""

    revision_key = f"{key}_map_revision"

    st.session_state[revision_key] = (
        st.session_state.get(revision_key, 0) + 1
    )


def get_bbox_map_key(key):
    """Return the current component key for a filterable map."""

    revision = st.session_state.get(
        f"{key}_map_revision",
        0,
    )

    return f"{key}_map_{revision}"

def clear_bbox_filter(key):
    """Clear the active bbox, coordinate fields and drawing state."""

    st.session_state[f"{key}_bbox"] = None

    st.session_state.pop(
        f"{key}_pending_bbox",
        None,
    )

    st.session_state.pop(
        f"{key}_draw_error",
        None,
    )

    for coordinate in BBOX_COORDINATES:
        st.session_state[
            f"{key}_bbox_{coordinate}"
        ] = None

    reset_bbox_map(key)

def apply_pending_bbox(key):
    """Apply a drawn bbox before creating coordinate widgets."""

    pending_key = f"{key}_pending_bbox"

    if pending_key not in st.session_state:
        return

    bbox = st.session_state.pop(pending_key)

    st.session_state[f"{key}_bbox"] = bbox

    for coordinate, value in zip(
        BBOX_COORDINATES,
        bbox,
    ):
        st.session_state[
            f"{key}_bbox_{coordinate}"
        ] = value


def render_bbox_form(key: str):
    """
    Render the coordinate-entry bbox filter and return the active bbox.

    The active bbox is kept in session state, so it survives the
    reruns caused by clicking on the map.
    """

    state_key = f"{key}_bbox"

    if state_key not in st.session_state:
        st.session_state[state_key] = None

    # Synchronize a newly drawn bbox before creating widgets.
    apply_pending_bbox(key)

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
            "Enter the geographic boundaries manually or use "
            "the rectangle drawing tool on the map below."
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
        try:
            validated_bbox = validate_bbox(
                (
                    min_lon,
                    min_lat,
                    max_lon,
                    max_lat,
                )
            )

        except ValueError as error:
            st.error(str(error))

        else:
            st.session_state[state_key] = validated_bbox

            st.session_state.pop(
                f"{key}_pending_bbox",
                None,
            )

            st.session_state.pop(
                f"{key}_draw_error",
                None,
            )

            reset_bbox_map(key)

    draw_error = st.session_state.pop(
        f"{key}_draw_error",
        None,
    )

    if draw_error is not None:
        st.error(draw_error)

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

def add_bbox_draw_control(base_map):
    """Add a rectangle-only drawing tool to an interactive map."""

    Draw(
        export=False,
        position="topleft",
        draw_options={
            "polyline": False,
            "polygon": False,
            "rectangle": {
                "shapeOptions": {
                    "color": "#d62728",
                    "weight": 2,
                    "fillOpacity": 0.1,
                }
            },
            "circle": False,
            "marker": False,
            "circlemarker": False,
        },
        edit_options={
            "edit": False,
            "remove": False,
        },
    ).add_to(base_map)

def extract_drawn_bbox(drawing):
    """Extract an API-compatible bbox from a drawn GeoJSON rectangle."""

    if not isinstance(drawing, dict):
        raise ValueError("Invalid bounding box drawing.")

    geometry = drawing.get("geometry")

    if not isinstance(geometry, dict):
        raise ValueError("Invalid bounding box geometry.")

    if geometry.get("type") != "Polygon":
        raise ValueError(
            "Please use the rectangle drawing tool."
        )

    rings = geometry.get("coordinates")

    if (
        not isinstance(rings, list)
        or len(rings) != 1
    ):
        raise ValueError("Invalid bounding box coordinates.")

    ring = rings[0]

    if not isinstance(ring, list) or len(ring) != 5:
        raise ValueError(
            "The drawing must be a rectangular bounding box."
        )

    points = []

    for coordinate in ring:
        if (
            not isinstance(coordinate, (list, tuple))
            or len(coordinate) != 2
        ):
            raise ValueError(
                "Invalid bounding box coordinate."
            )

        try:
            longitude = float(coordinate[0])
            latitude = float(coordinate[1])

        except (TypeError, ValueError, OverflowError):
            raise ValueError(
                "Invalid bounding box coordinate."
            ) from None

        if not (
            math.isfinite(longitude)
            and math.isfinite(latitude)
        ):
            raise ValueError(
                "Bounding box coordinates must be finite."
            )

        points.append((longitude, latitude))

    if points[0] != points[-1]:
        raise ValueError(
            "The bounding box geometry must be closed."
        )

    longitudes = [point[0] for point in points]
    latitudes = [point[1] for point in points]

    min_lon = min(longitudes)
    min_lat = min(latitudes)
    max_lon = max(longitudes)
    max_lat = max(latitudes)

    expected_corners = {
        (min_lon, min_lat),
        (min_lon, max_lat),
        (max_lon, min_lat),
        (max_lon, max_lat),
    }

    if set(points[:-1]) != expected_corners:
        raise ValueError(
            "The drawing must be an axis-aligned rectangle."
        )

    validate_bbox(
        (min_lon, min_lat, max_lon, max_lat)
    )

    # Match the six-decimal precision of the manual form.
    bbox = (
        round(min_lon, 6),
        round(min_lat, 6),
        round(max_lon, 6),
        round(max_lat, 6),
    )

    return validate_bbox(bbox)

def process_drawn_bbox(key, map_state):
    """Consume a new map drawing and schedule its bbox filter."""

    if not isinstance(map_state, dict):
        return

    drawings = map_state.get("all_drawings")

    if not isinstance(drawings, list) or not drawings:
        return

    # The most recent rectangle replaces the previous filter.
    drawing = drawings[-1]

    try:
        bbox = extract_drawn_bbox(drawing)

    except ValueError as error:
        st.session_state[
            f"{key}_draw_error"
        ] = str(error)

    else:
        st.session_state[
            f"{key}_pending_bbox"
        ] = bbox

    # Discard the consumed drawing by remounting the map.
    reset_bbox_map(key)

    # Apply pending coordinates before rendering widgets again.
    st.rerun()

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
            interactive=False,
        ).add_to(base_map)

        base_map.fit_bounds(
            [[min_lat, min_lon], [max_lat, max_lon]]
        )

    return base_map


def get_selected_properties(
    map_state,
    features,
    id_field,
):
    """Return selected properties from the current API results."""

    if not isinstance(map_state, dict):
        return None

    selected = map_state.get("last_active_drawing")

    if not isinstance(selected, dict):
        return None

    properties = selected.get("properties")

    if not isinstance(properties, dict):
        return None

    selected_id = properties.get(id_field)

    if selected_id is None:
        return None

    # Only return records belonging to the current result set.
    for feature in features:
        current_properties = feature.get("properties", {})

        if current_properties.get(id_field) == selected_id:
            return current_properties

    return None