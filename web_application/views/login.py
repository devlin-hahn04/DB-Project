"""User login interface."""

import streamlit as st

from api_client import APIError
from auth import login


def render():
    """Render the user login page."""

    st.title("Login")

    st.write(
        "Log in to access the Car Tracking application."
    )

    with st.form("login_form", clear_on_submit=True):
        email = st.text_input(
            "Email",
            placeholder="user@example.com",
        )

        password = st.text_input(
            "Password",
            type="password",
        )

        submitted = st.form_submit_button(
            "Login",
            use_container_width=True,
        )

    if submitted:
        email = email.strip()

        if not email or not password:
            st.error("Please complete all fields.")
            return

        try:
            with st.spinner("Logging in..."):
                login(email, password)

        except APIError as error:
            st.error(str(error))
            return

        st.rerun()