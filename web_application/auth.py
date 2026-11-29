"""Authentication and session management for the Streamlit application."""

import time

import streamlit as st

from api_client import APIClient, APIError


def initialize_session():
    """Initialize authentication-related session state."""

    defaults = {
        "access_token": None,
        "token_expires_at": None,
        "current_user": None,
    }

    for key, value in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = value


def register(email: str, password: str):
    """Register a new user through the REST API."""

    client = APIClient()

    return client.register(email, password)


def login(email: str, password: str):
    """Authenticate a user and initialize their session."""

    initialize_session()

    client = APIClient()
    request_started_at = time.time()

    response = client.login(email, password)

    token = response["access_token"]
    expires_in = response["expires_in"]

    authenticated_client = APIClient(token=token)

    user = authenticated_client.get_current_user()

    st.session_state["access_token"] = token
    st.session_state["token_expires_at"] = (
        request_started_at + expires_in
    )
    st.session_state["current_user"] = user

    return user


def logout():
    """Clear authentication information from the session."""

    st.session_state["access_token"] = None
    st.session_state["token_expires_at"] = None
    st.session_state["current_user"] = None


def is_authenticated() -> bool:
    """Check whether the current session has a valid token lifetime."""

    initialize_session()

    token = st.session_state["access_token"]
    expires_at = st.session_state["token_expires_at"]
    user = st.session_state["current_user"]

    if not token or not expires_at or not user:
        return False

    if time.time() >= expires_at:
        logout()
        return False

    return True


def get_authenticated_client() -> APIClient:
    """Return an API client configured with the user's JWT."""

    if not is_authenticated():
        raise APIError("Not authenticated.", 401)

    return APIClient(
        token=st.session_state["access_token"]
    )


def get_current_user():
    """Return the authenticated user's session information."""

    if not is_authenticated():
        return None

    return st.session_state["current_user"]


def validate_session() -> bool:
    """Validate the current session through the REST API."""

    if not is_authenticated():
        return False

    try:
        client = get_authenticated_client()

        user = client.get_current_user()

        st.session_state["current_user"] = user

        return True

    except APIError as error:
        if error.status_code == 401:
            logout()
            return False

        raise