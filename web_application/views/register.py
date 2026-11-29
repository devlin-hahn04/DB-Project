"""User registration interface."""

import streamlit as st

from api_client import APIError
from auth import register


def render():
    """Render the user registration page."""

    st.title("Create an Account")

    st.write(
        "Register to access the Car Tracking application."
    )

    with st.form("register_form", clear_on_submit=False):
        email = st.text_input(
            "Email",
            placeholder="user@example.com",
        )

        password = st.text_input(
            "Password",
            type="password",
            help="Password must contain at least 12 characters.",
        )

        confirm_password = st.text_input(
            "Confirm Password",
            type="password",
        )

        submitted = st.form_submit_button(
            "Register",
            use_container_width=True,
        )

    if submitted:
        email = email.strip()

        if not email or not password or not confirm_password:
            st.error("Please complete all fields.")
            return

        if len(password) < 12:
            st.error(
                "Password must contain at least 12 characters."
            )
            return

        if password != confirm_password:
            st.error("Passwords do not match.")
            return

        try:
            with st.spinner("Creating your account..."):
                register(email, password)

            st.success(
                "Account created successfully. You can now log in."
            )

        except APIError as error:
            st.error(str(error))