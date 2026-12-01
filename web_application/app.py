"""Main entry point for the Car Tracking Streamlit application."""

import streamlit as st

from config import APP_TITLE, APP_ICON
from api_client import APIError

from auth import (
    initialize_session,
    is_authenticated,
    validate_session,
    get_current_user,
    logout,
)

from views import login
from views import register
from views import dashboard
from views import parking_areas
from views import road_segments
from views import latest_pings
from views import breadcrumb
from views import analytics


st.set_page_config(
    page_title=APP_TITLE,
    page_icon=APP_ICON,
    layout="wide",
    initial_sidebar_state="expanded",
)


def render_public_navigation():
    """Display navigation for unauthenticated users."""

    with st.sidebar:
        st.title(f"{APP_ICON} {APP_TITLE}")

        st.divider()

        page = st.radio(
            "Navigation",
            ["Login", "Register"],
            key="public_navigation",
        )

    if page == "Login":
        login.render()

    elif page == "Register":
        register.render()


def render_protected_navigation():
    """Display navigation for authenticated users."""

    user = get_current_user()

    with st.sidebar:
        st.title(f"{APP_ICON} {APP_TITLE}")

        st.caption("Signed in as")
        st.write(user["email"])

        st.divider()

        page = st.radio(
            "Navigation",
            [
                "Dashboard",
                "Parking Areas",
                "Road Segments",
                "Latest Vehicle Pings",
                "Vehicle Breadcrumb",
                "Daily Ping Analytics",
            ],
            key="protected_navigation",
        )

        st.divider()

        if st.button("Logout", use_container_width=True):
            logout()
            st.rerun()

    if page == "Dashboard":
        dashboard.render()

    elif page == "Parking Areas":
        parking_areas.render()

    elif page == "Road Segments":
        road_segments.render()

    elif page == "Latest Vehicle Pings":
        latest_pings.render()

    elif page == "Vehicle Breadcrumb":
        breadcrumb.render()

    elif page == "Daily Ping Analytics":
        analytics.render()


def main():
    """Initialize the application and manage access to pages."""

    initialize_session()

    if is_authenticated():
        try:
            if validate_session():
                render_protected_navigation()
                return

        except APIError as error:
            st.error(str(error))

            if st.button("Retry"):
                st.rerun()

            if st.button("Logout"):
                logout()
                st.rerun()

            return

    render_public_navigation()


if __name__ == "__main__":
    main()