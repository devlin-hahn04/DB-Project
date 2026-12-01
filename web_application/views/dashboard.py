"""Main dashboard for authenticated users."""

import streamlit as st

from auth import get_current_user


def navigate_to(page):
    """Navigate to a protected page using the sidebar state."""

    st.session_state["protected_navigation"] = page


def render_feature(title, description, page, key):
    """Render a clickable application feature card."""

    with st.container(border=True):
        st.markdown(f"### {title}")
        st.caption(description)

        st.button(
            f"Open {title}",
            key=key,
            width="stretch",
            on_click=navigate_to,
            args=(page,),
        )


def render():
    """Render the authenticated dashboard."""

    user = get_current_user()

    if user is None:
        st.error("You must log in to access the dashboard.")
        return

    st.title("Car Tracking Dashboard")

    st.write(f"Welcome, {user['email']}!")

    st.markdown(
        "Select an application feature below or use "
        "the sidebar navigation menu."
    )

    st.divider()

    st.subheader("Application Features")

    col1, col2 = st.columns(2)

    with col1:
        render_feature(
            title="Parking Areas",
            description=(
                "Explore parking areas on an interactive map."
            ),
            page="Parking Areas",
            key="dashboard_parking_areas",
        )

        render_feature(
            title="Latest Vehicle Locations",
            description=(
                "View the latest recorded vehicle positions."
            ),
            page="Latest Vehicle Pings",
            key="dashboard_latest_pings",
        )

        render_feature(
            title="Daily Ping Analytics",
            description=(
                "Analyze daily vehicle location ping counts."
            ),
            page="Daily Ping Analytics",
            key="dashboard_analytics",
        )

    with col2:
        render_feature(
            title="Road Segments",
            description=(
                "Explore road segments on an interactive map."
            ),
            page="Road Segments",
            key="dashboard_road_segments",
        )

        render_feature(
            title="Vehicle Breadcrumb",
            description=(
                "Visualize historical vehicle movements."
            ),
            page="Vehicle Breadcrumb",
            key="dashboard_breadcrumb",
        )