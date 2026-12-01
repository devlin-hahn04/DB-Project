"""Daily location ping analytics interface."""

import altair as alt
import pandas as pd
import streamlit as st

from api_client import APIError
from auth import get_authenticated_client, is_authenticated


def prepare_daily_counts(response):
    """Convert the API response into a chronological DataFrame."""

    if not isinstance(response, dict):
        raise ValueError("Invalid analytics response.")

    items = response.get("items")
    count = response.get("count")

    if not isinstance(items, list):
        raise ValueError("Invalid daily ping records.")

    if count != len(items):
        raise ValueError("Analytics record count does not match.")

    if not items:
        return pd.DataFrame(columns=["date", "count"])

    df = pd.DataFrame(items)

    if not {"date", "count"}.issubset(df.columns):
        raise ValueError("Required analytics fields are missing.")

    df = df[["date", "count"]].copy()

    df["date"] = pd.to_datetime(
        df["date"],
        format="%Y-%m-%d",
        errors="raise",
    )

    df["count"] = pd.to_numeric(
        df["count"],
        errors="raise",
    )

    if df["date"].isna().any() or df["count"].isna().any():
        raise ValueError("Analytics records contain missing values.")

    if (df["count"] < 0).any():
        raise ValueError("Ping counts cannot be negative.")

    if (df["count"] % 1 != 0).any():
        raise ValueError("Ping counts must be integers.")

    if df["date"].duplicated().any():
        raise ValueError("Analytics records contain duplicate dates.")

    df["count"] = df["count"].astype("int64")

    return df.sort_values("date").reset_index(drop=True)


def render_summary(df):
    """Display summary statistics calculated from daily records."""

    total_pings = int(df["count"].sum())
    recorded_days = len(df)
    average_pings = df["count"].mean()
    peak_pings = int(df["count"].max())

    col1, col2, col3, col4 = st.columns(4)

    with col1:
        st.metric(
            "Total Pings",
            f"{total_pings:,}",
        )

    with col2:
        st.metric(
            "Recorded Days",
            f"{recorded_days:,}",
        )

    with col3:
        st.metric(
            "Average Pings per Recorded Day",
            f"{average_pings:,.2f}",
        )

    with col4:
        st.metric(
            "Highest Daily Ping Count",
            f"{peak_pings:,}",
        )

    first_date = df["date"].min().strftime("%Y-%m-%d")
    last_date = df["date"].max().strftime("%Y-%m-%d")

    st.caption(
        f"Recorded date range: {first_date} to {last_date} (UTC)"
    )


def render_chart(df):
    """Display an interactive chart of daily location ping counts."""

    st.subheader("Daily Location Ping Counts")

    chart_type = st.radio(
        "Chart Type",
        ["Bar Chart", "Line Chart"],
        horizontal=True,
        key="daily_ping_chart_type",
    )

    chart_df = df.copy()

    chart_df["date"] = pd.to_datetime(
        chart_df["date"],
        utc=True,
    )

    chart_df["formatted_date"] = chart_df["date"].dt.strftime(
        "%b %d, %Y"
    )

    base_chart = alt.Chart(chart_df).encode(
        x=alt.X(
            "date:T",
            title="Date (UTC)",
            scale=alt.Scale(type="utc"),
            axis=alt.Axis(
                format="%b %d, %Y",
                labelAngle=-45,
                labelOverlap="greedy",
                tickCount=10,
            ),
        ),
        y=alt.Y(
            "count:Q",
            title="Number of Pings",
            scale=alt.Scale(zero=True),
            axis=alt.Axis(format=",d"),
        ),
        tooltip=[
            alt.Tooltip(
                "formatted_date:N",
                title="Date (UTC)",
            ),
            alt.Tooltip(
                "count:Q",
                title="Number of Pings",
                format=",d",
            ),
        ],
    )

    if chart_type == "Bar Chart":
        chart = base_chart.mark_bar()

    else:
        chart = base_chart.mark_line(
            point=True,
        )

    chart = chart.properties(
        height=450,
    )

    st.altair_chart(
        chart,
        width="stretch",
        theme="streamlit",
    )

    st.caption(
        "Each data point represents the total number of "
        "location pings recorded during a UTC calendar day. "
        "Only dates returned by the API are included."
    )

    if chart_type == "Line Chart":
        st.caption(
            "Lines connect recorded observations. "
            "Dates without records are not assigned "
            "estimated or zero values."
        )


def render_table(df):
    """Display the daily records returned by the API."""

    st.subheader("Daily Ping Records")

    display_df = df.copy()

    display_df["date"] = display_df["date"].dt.strftime(
        "%Y-%m-%d"
    )

    display_df = display_df.rename(
        columns={
            "date": "Date",
            "count": "Ping Count",
        }
    )

    st.dataframe(
        display_df,
        hide_index=True,
        width="stretch",
    )

    st.caption(
        f"Showing all {len(display_df):,} recorded days."
    )


def render():
    """Render the protected daily ping analytics dashboard."""

    if not is_authenticated():
        st.error(
            "You must log in to access daily ping analytics."
        )
        return

    st.title("Daily Ping Analytics")

    st.write(
        "Analyze the number of vehicle location pings "
        "recorded per day across the entire dataset."
    )

    try:
        with st.spinner("Loading daily ping analytics..."):
            client = get_authenticated_client()

            response = client.get_daily_ping_counts()

            df = prepare_daily_counts(response)

    except APIError as error:
        st.error(
            f"Could not retrieve daily ping analytics: {error}"
        )

        if st.button("Retry", key="daily_ping_retry"):
            st.rerun()

        return

    except (ValueError, TypeError, OverflowError):
        st.error(
            "The REST API returned invalid daily ping analytics data."
        )
        return

    if df.empty:
        st.info(
            "No daily location ping records are available."
        )
        return

    render_summary(df)

    st.divider()

    render_chart(df)

    st.divider()

    render_table(df)