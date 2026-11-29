"""Main dashboard for authenticated users."""

import streamlit as st

from auth import get_current_user


def render():
    """Render the authenticated dashboard."""

    user = get_current_user()

    if user is None:
        st.error("You must log in to access the dashboard.")
        return

    st.title("Car Tracking Dashboard")

    st.write(f"Welcome, {user['email']}!")

    st.markdown(
        "Use the navigation menu to access the "
        "Car Tracking application features."
    )

    st.divider()

    st.subheader("Application Features")

    col1, col2 = st.columns(2)

    with col1:
        st.info(
            "**Parking Areas**\n\n"
            "Explore parking areas on an interactive map."
        )

        st.info(
            "**Latest Vehicle Locations**\n\n"
            "View the latest recorded vehicle positions."
        )

    with col2:
        st.info(
            "**Road Segments**\n\n"
            "Explore road segments on an interactive map."
        )

        st.info(
            "**Vehicle Breadcrumb**\n\n"
            "Visualize historical vehicle movements."
        )

    st.info(
        "**Daily Ping Analytics**\n\n"
        "Analyze daily vehicle location ping counts."
    )