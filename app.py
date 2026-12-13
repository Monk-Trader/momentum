import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo
import pandas as pd
import streamlit as st
from gold_ratio import (
    render_gold_copper_widget,
    render_gold_nifty_widget,
    render_gold_silver_widget,
    render_oil_gold_widget,
)


st.set_page_config(page_title="Momentum Scanner", layout="wide")

# Header section with visitor counter badge
col1, col2 = st.columns([4, 1])

with col1:
    st.title("Daily Momentum Stock Screener")
    st.write("Welcome to the automated momentum stock scanner!")

with col2:
    st.markdown(
        """
        <div style="text-align: right; padding-top: 10px;">
            <img src="https://visitor-badge.laobi.icu/badge?page_id=monk-trader.momentum" alt="Visitor Count">
        </div>
        """,
        unsafe_allow_html=True,
    )

st.divider()

# Split Main Page into Left Portion (1) and Right Portion (2.5)
left_section, right_section = st.columns([1, 2.5], gap="medium")

# ==========================================
# LEFT PORTION: Gold Ratio Suite (Tabbed)
# ==========================================
with left_section:
    st.subheader("Macro & Commodity Ratios")

    (
        tab_nifty,
        tab_copper,
        tab_silver,
        tab_oil,
    ) = st.tabs(
        ["Nifty/Gold", "Gold / Copper", "Gold / Silver", "Gold / Oil"]
    )

    with tab_nifty:
        with st.container(border=True):
            render_gold_nifty_widget()

    with tab_copper:
        with st.container(border=True):
            render_gold_copper_widget()

    with tab_silver:
        with st.container(border=True):
            render_gold_silver_widget()

    with tab_oil:
        with st.container(border=True):
            render_oil_gold_widget()

# ==========================================
# RIGHT PORTION: Momentum Stock Screener Data
# ==========================================
with right_section:
    # Look for universe.csv in resources/ folder or root folder
    universe_file = Path("resources/universe.csv")
    if not universe_file.exists():
        universe_file = Path("universe.csv")

    total_universe = "N/A"
    if universe_file.exists():
        try:
            universe_df = pd.read_csv(universe_file)
            if not universe_df.empty:
                total_universe = len(universe_df)
        except Exception:
            total_universe = "N/A"

    # Locate Technically Strong output file (Prioritize output/ folder first)
    tech_file = Path("output/strong_stocks.csv")
    if not tech_file.exists():
        tech_file = Path("strong_stocks.csv")

    if tech_file.exists():
        try:
            tech_df = pd.read_csv(tech_file)
        except Exception:
            tech_df = pd.DataFrame()
    else:
        tech_df = pd.DataFrame()

    # Locate Techno-Fundamental output file (Prioritize output/ folder first)
    tf_file = Path("output/techno_fundamental_stocks.csv")
    if not tf_file.exists():
        tf_file = Path("techno_fundamental_stocks.csv")

    if tf_file.exists():
        try:
            tf_df = pd.read_csv(tf_file)
        except Exception:
            tf_df = pd.DataFrame()
    else:
        tf_df = pd.DataFrame()

    # Display 3 summary metrics side by side
    m_col1, m_col2, m_col3 = st.columns(3)

    with m_col1:
        st.metric("Total Stock Universe", total_universe)

    with m_col2:
        st.metric("Technically Strong", len(tech_df))

    with m_col3:
        st.metric("Techno-Fundamental Strong", len(tf_df))

    st.write("")

    # Tabbed tables: Techno-Fundamental vs Pure Technical Momentum
    tab_tf, tab_tech = st.tabs([
        "Techno-Fundamental Strong",
        "Technically Strong (All Momentum)",
    ])

    with tab_tf:
        if not tf_df.empty:
            st.dataframe(tf_df, use_container_width=True, hide_index=True)
        else:
            st.info("Techno-fundamental results will appear here after the next scanner run.")

    with tab_tech:
        if not tech_df.empty:
            st.dataframe(tech_df, use_container_width=True, hide_index=True)
        else:
            st.warning("No generated scanner output found yet.")

    # ==========================================
    # DISPLAY LAST UPDATED TIMESTAMP BELOW TABLE
    # ==========================================
    timestamp_file = Path("output/last_updated.json")
    if not timestamp_file.exists():
        timestamp_file = Path("last_updated.json")

    if timestamp_file.exists():
        try:
            with open(timestamp_file, "r") as f:
                ts_data = json.load(f)
                last_updated = ts_data.get("last_updated", "N/A")
            st.caption(f"🕒 **Updated on:** {last_updated}")
        except Exception:
            st.caption("🕒 **Updated on:** Timestamp unavailable")
    elif tech_file.exists():
        mtime = tech_file.stat().st_mtime
        last_updated_dt = datetime.fromtimestamp(mtime, tz=ZoneInfo("Asia/Kolkata"))
        fallback_str = last_updated_dt.strftime("%B %d, %Y at %I:%M %p IST")
        st.caption(f"🕒 **Updated on:** {fallback_str}")
    else:
        st.caption("🕒 **Updated on:** Timestamp unavailable")
