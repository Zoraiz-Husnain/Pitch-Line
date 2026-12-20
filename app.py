"""PitchLine multi-page local Streamlit application.

Run with: streamlit run app.py
"""

from __future__ import annotations

import streamlit as st

from pitchline.logging_utils import configure_logging
from pitchline.ui.pages import home, new_analysis, processing, reports, settings, workspace
from pitchline.ui.state import get_services, register_pages
from pitchline.ui.theme import PITCHLINE_LOGO_SVG, inject_theme

configure_logging()

st.set_page_config(
    page_title="PitchLine",
    layout="wide",
    initial_sidebar_state="expanded",
)

inject_theme()
get_services()

pages = {
    "home": st.Page(home.render, title="Home", icon=":material/home:", url_path="home", default=True),
    "new_analysis": st.Page(
        new_analysis.render,
        title="New analysis",
        icon=":material/add_circle:",
        url_path="new-analysis",
    ),
    "processing": st.Page(
        processing.render,
        title="Processing",
        icon=":material/schedule:",
        url_path="processing",
    ),
    "workspace": st.Page(
        workspace.render,
        title="Analysis workspace",
        icon=":material/analytics:",
        url_path="workspace",
    ),
    "reports": st.Page(
        reports.render,
        title="Reports",
        icon=":material/description:",
        url_path="reports",
    ),
    "settings": st.Page(
        settings.render,
        title="Settings",
        icon=":material/settings:",
        url_path="settings",
    ),
}

register_pages(pages)

with st.sidebar:
    st.markdown(
        f"""
        <div style="display:flex;align-items:center;gap:10px;padding:4px 0 12px;border-bottom:1px solid #D5DDD7;margin-bottom:8px;">
            {PITCHLINE_LOGO_SVG}
            <div>
                <div style="font-weight:700;font-size:1.05rem;line-height:1.1;">PitchLine</div>
                <div style="font-size:0.75rem;color:#525D57;">Local match intelligence</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

navigation = st.navigation(list(pages.values()), position="sidebar")
navigation.run()

st.markdown(
    '<div class="pl-footer">PitchLine local workspace · measured tracking data is persisted separately '
    'from interpretation. Outputs are prototype estimates for review, not official match statistics.</div>',
    unsafe_allow_html=True,
)
