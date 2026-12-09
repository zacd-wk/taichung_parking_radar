import os
import json
import time
import html as html_lib
import streamlit as st
import streamlit.components.v1 as components
import requests
import pandas as pd
import numpy as np
from datetime import datetime, timedelta, timezone
from streamlit_js_eval import get_geolocation
from streamlit_autorefresh import st_autorefresh

# ==========================================
# 1. 網頁基本設定
# ==========================================
st.set_page_config(
    page_title="TAICHUNG PARKING RADAR // AI-HUD",
    page_icon="📡",
    layout="wide",
    initial_sidebar_state="collapsed",
)

# ==========================================
# 2. 註冊原生雙向地圖元件（前端放在 frontend/index.html）
# ==========================================
FRONTEND_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "frontend")
radar_map_component = components.declare_component(
    "taichung_radar_map", path=FRONTEND_DIR
)

# ==========================================
# 3. 初始化 Session State
# ==========================================
if "pos_mode" not in st.session_state:
    st.session_state.pos_mode = "CURRENT"
if "manual_lat" not in st.session_state:
    st.session_state.manual_lat = 24.1725
if "manual_lng" not in st.session_state:
    st.session_state.manual_lng = 120.6065
if "current_lat" not in st.session_state:
    st.session_state.current_lat = None
if "current_lng" not in st.session_state:
    st.session_state.current_lng = None
if "geo_req_id" not in st.session_state:
    st.session_state.geo_req_id = 0
if "refresh_trigger_token" not in st.session_state:
    st.session_state.refresh_trigger_token = 0
if "last_handled_token" not in st.session_state:
    st.session_state.last_handled_token = 0
if "occupied_spots" not in st.session_state:
    st.session_state.occupied_spots = set()
if "last_data_batch_id" not in st.session_state:
    st.session_state.last_data_batch_id = None
if "force_sync_token" not in st.session_state:
    st.session_state.force_sync_token = 0
if "last_handled_parking_token" not in st.session_state:
    st.session_state.last_handled_parking_token = 0
if "parking_data_ts" not in st.session_state:
    st.session_state.parking_data_ts = 0
if "last_parking" not in st.session_state:
    st.session_state.last_parking = None
if "parking_error" not in st.session_state:
    st.session_state.parking_error = ""

# ==========================================
# 4. 側邊欄控制面板
# ==========================================
with st.sidebar:
    st.markdown("### 🎨 UI THEME")
    theme_choice = st.selectbox(
        "選擇色系風格",
        options=["cyber_cyan", "matrix_green", "crimson_recon"],
        format_func=lambda x: {
            "cyber_cyan": "方案 A：賽博電光藍 (Cyber Cyan)",
            "matrix_green": "方案 B：駭客任務綠 (Matrix Green)",
            "crimson_recon": "方案 C：暗夜紅外線 (Crimson Recon)",
        }[x],
    )

    st.divider()
    st.markdown("### 📍 POSITION LOCK")
    st.radio(
        "定位與刷新模式",
        options=["CURRENT", "TRACK", "MANUAL"],
        key="pos_mode",
        format_func=lambda x: {
            "CURRENT": "📡 當前（手動刷新）",
            "TRACK": "🚗 追蹤（每 15 秒刷新）",
            "MANUAL": "📌 自訂（手動刷新）",
        }[x],
    )

    if st.session_state.pos_mode == "MANUAL":
        st.caption(
            "💡 提示：在地圖上拖拉「紅色圖標」或點擊路口後，按下地圖上方「🔄 手動刷新」更新車位。"
        )
        if st.button("📍 重設回中彰投職訓局", use_container_width=True):
            st.session_state.manual_lat = 24.1725
            st.session_state.manual_lng = 120.6065
            st.rerun()

    st.divider()
    st.markdown("### ⚙️ RADAR SETTINGS")
    radius = st.slider(
        "掃描半徑 (公尺)", min_value=300, max_value=3000, value=500, step=100
    )
    spot_type = st.selectbox(
        "車格過濾 FILTER",
        options=["0", "1", "2", "4"],
        format_func=lambda x: {
            "0": "[00] 一般小型車格",
            "1": "[01] 身心障礙車格",
            "2": "[02] 卸貨專用車格",
            "4": "[04] 親子友善車格",
        }[x],
    )

    st.divider()
    if st.button("⚡ FORCE UPDATE (DATA.GOV)", use_container_width=True):
        st.session_state.force_sync_token += 1
        st.session_state.occupied_spots = set()
        st.session_state.last_data_batch_id = None
        st.rerun()

# ==========================================
# 5. 注入 CSS 變數（徹底消除隱藏通訊元件的頂部佔位高度，並保留上方安全距離避免標題被遮擋）
# ==========================================
PALETTES = {
    "cyber_cyan": {
        "name": "CYBER CYAN",
        "dark": {
            "bg": "#040B14",
            "sidebar": "#071220",
            "card": "rgba(10, 25, 44, 0.88)",
            "target": "rgba(0, 240, 255, 0.14)",
            "primary": "#00F0FF",
            "secondary": "#38BDF8",
            "text": "#F0F9FF",
            "muted": "#7DD3FC",
            "border": "rgba(0, 240, 255, 0.45)",
            "glow": "0 0 16px rgba(0, 240, 255, 0.25)",
            "btn_bg": "linear-gradient(90deg, #00F0FF, #0284C7)",
            "btn_fg": "#020617",
        },
        "light": {
            "bg": "#F0F7FF",
            "sidebar": "#E0F0FE",
            "card": "rgba(255, 255, 255, 0.94)",
            "target": "rgba(2, 132, 199, 0.10)",
            "primary": "#0284C7",
            "secondary": "#0369A1",
            "text": "#0F172A",
            "muted": "#475569",
            "border": "rgba(2, 132, 199, 0.40)",
            "glow": "0 4px 12px rgba(2, 132, 199, 0.12)",
            "btn_bg": "linear-gradient(90deg, #0284C7, #0369A1)",
            "btn_fg": "#FFFFFF",
        },
        "circle_color": "#0055FF",
        "circle_fill": "#00A3FF",
    },
    "matrix_green": {
        "name": "MATRIX GREEN",
        "dark": {
            "bg": "#050A0E",
            "sidebar": "#081218",
            "card": "rgba(10, 22, 26, 0.90)",
            "target": "rgba(0, 255, 156, 0.14)",
            "primary": "#00FF9C",
            "secondary": "#10B981",
            "text": "#ECFDF5",
            "muted": "#6EE7B7",
            "border": "rgba(0, 255, 156, 0.45)",
            "glow": "0 0 16px rgba(0, 255, 156, 0.25)",
            "btn_bg": "linear-gradient(90deg, #00FF9C, #059669)",
            "btn_fg": "#022C22",
        },
        "light": {
            "bg": "#F0FDF4",
            "sidebar": "#DCFCE7",
            "card": "rgba(255, 255, 255, 0.94)",
            "target": "rgba(5, 150, 105, 0.10)",
            "primary": "#059669",
            "secondary": "#047857",
            "text": "#064E3B",
            "muted": "#374151",
            "border": "rgba(5, 150, 105, 0.40)",
            "glow": "0 4px 12px rgba(5, 150, 105, 0.12)",
            "btn_bg": "linear-gradient(90deg, #059669, #047857)",
            "btn_fg": "#FFFFFF",
        },
        "circle_color": "#D90429",
        "circle_fill": "#EF233C",
    },
    "crimson_recon": {
        "name": "CRIMSON RECON",
        "dark": {
            "bg": "#0C0508",
            "sidebar": "#15080E",
            "card": "rgba(28, 10, 19, 0.90)",
            "target": "rgba(255, 42, 109, 0.16)",
            "primary": "#FF2A6D",
            "secondary": "#F59E0B",
            "text": "#FFF1F2",
            "muted": "#FDA4AF",
            "border": "rgba(255, 42, 109, 0.45)",
            "glow": "0 0 16px rgba(255, 42, 109, 0.28)",
            "btn_bg": "linear-gradient(90deg, #FF2A6D, #E11D48)",
            "btn_fg": "#FFFFFF",
        },
        "light": {
            "bg": "#FFF1F2",
            "sidebar": "#FFE4E6",
            "card": "rgba(255, 255, 255, 0.94)",
            "target": "rgba(225, 29, 72, 0.09)",
            "primary": "#E11D48",
            "secondary": "#D97706",
            "text": "#1F2937",
            "muted": "#4B5563",
            "border": "rgba(225, 29, 72, 0.40)",
            "glow": "0 4px 12px rgba(225, 29, 72, 0.12)",
            "btn_bg": "linear-gradient(90deg, #E11D48, #BE123C)",
            "btn_fg": "#FFFFFF",
        },
        "circle_color": "#7209B7",
        "circle_fill": "#B5179E",
    },
}

P = PALETTES[theme_choice]
D, L = P["dark"], P["light"]

st.markdown(
    f"""
<style>
    @import url('https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@500;700&family=Noto+Sans+TC:wght@400;700&display=swap');

    :root, html[data-radar-mode="dark"] {{
        --r-bg: {D['bg']};
        --r-sidebar: {D['sidebar']};
        --r-card: {D['card']};
        --r-target: {D['target']};
        --r-primary: {D['primary']};
        --r-secondary: {D['secondary']};
        --r-text: {D['text']};
        --r-muted: {D['muted']};
        --r-border: {D['border']};
        --r-glow: {D['glow']};
        --r-btn-bg: {D['btn_bg']};
        --r-btn-fg: {D['btn_fg']};
    }}

    html[data-radar-mode="light"] {{
        --r-bg: {L['bg']};
        --r-sidebar: {L['sidebar']};
        --r-card: {L['card']};
        --r-target: {L['target']};
        --r-primary: {L['primary']};
        --r-secondary: {L['secondary']};
        --r-text: {L['text']};
        --r-muted: {L['muted']};
        --r-border: {L['border']};
        --r-glow: {L['glow']};
        --r-btn-bg: {L['btn_bg']};
        --r-btn-fg: {L['btn_fg']};
    }}

    .stApp {{
        background-color: var(--r-bg) !important;
        color: var(--r-text) !important;
        font-family: 'Noto Sans TC', sans-serif;
        transition: background-color 0.25s ease, color 0.25s ease;
    }}

    [data-testid="stSidebar"] {{
        background-color: var(--r-sidebar) !important;
        border-right: 1px solid var(--r-border) !important;
    }}
    [data-testid="stSidebar"] * {{
        color: var(--r-text) !important;
    }}

    [data-testid="stMainBlockContainer"],
    .block-container {{
        padding-top: 3.6rem !important;
        padding-bottom: 0.8rem !important;
        padding-left: 1.5rem !important;
        padding-right: 1.5rem !important;
        max-width: 100% !important;
    }}

    /* 徹底隱藏背景通訊 iframe 及其外層容器，消除頂部空白擠壓 */
    .st-key-gps_auto_tracker,
    div[class*="st-key-geo_track_"],
    div[class*="st-key-geo_curr_"],
    .stElementContainer:has(iframe[height="0"]),
    iframe[title*="streamlit_js_eval"],
    iframe[title*="streamlit_autorefresh"] {{
        display: none !important;
        height: 0 !important;
        min-height: 0 !important;
        margin: 0 !important;
        padding: 0 !important;
        overflow: hidden !important;
    }}

    .hud-header-card {{
        background: var(--r-card);
        border: 1px solid var(--r-border);
        border-radius: 10px;
        padding: 10px 18px;
        box-shadow: var(--r-glow);
        height: 84px;
        box-sizing: border-box;
        display: flex;
        flex-direction: column;
        justify-content: center;
    }}
    .hacker-title {{
        font-family: 'JetBrains Mono', 'Noto Sans TC', monospace;
        font-size: clamp(1.05rem, 1.5vw, 1.32rem);
        font-weight: 700;
        color: var(--r-primary);
        margin: 0;
        line-height: 1.25;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
    }}
    .hud-sub-line {{
        font-family: 'JetBrains Mono', 'Noto Sans TC', monospace;
        font-size: 0.74rem;
        color: var(--r-muted);
        margin-top: 3px;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
    }}
    .hud-coord-line {{
        font-family: 'JetBrains Mono', 'Noto Sans TC', monospace;
        font-size: 0.73rem;
        color: var(--r-text);
        opacity: 0.9;
        margin-top: 2px;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
    }}

    .hud-pill-grid {{
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 1rem;
    }}
    .hud-pill {{
        background: var(--r-card);
        border: 1px solid var(--r-border);
        border-radius: 10px;
        padding: 10px 8px;
        text-align: center;
        box-shadow: var(--r-glow);
        height: 84px;
        box-sizing: border-box;
        display: flex;
        flex-direction: column;
        justify-content: center;
    }}
    .hud-pill-label {{
        font-family: 'JetBrains Mono', 'Noto Sans TC', monospace;
        font-size: 0.72rem;
        color: var(--r-muted);
        display: block;
        margin-bottom: 4px;
        white-space: nowrap;
    }}
    .hud-pill-val {{
        font-family: 'JetBrains Mono', monospace;
        font-size: clamp(0.85rem, 1.1vw, 1.08rem);
        font-weight: 700;
        color: var(--r-primary);
        white-space: nowrap;
    }}

    .target-banner {{
        background: var(--r-target);
        border: 1.5px solid var(--r-primary);
        border-radius: 10px;
        padding: 0 18px;
        margin-top: 10px;
        margin-bottom: 8px;
        box-shadow: var(--r-glow);
        height: 46px;
        box-sizing: border-box;
        display: flex;
        align-items: center;
    }}
    .target-banner-text {{
        font-family: 'JetBrains Mono', 'Noto Sans TC', monospace;
        font-size: 0.92rem;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
    }}

    [data-testid="stAlert"] {{
        margin-top: 10px;
        margin-bottom: 8px;
    }}

    .map-hint-box {{
        height: 36px;
        display: flex;
        align-items: center;
        font-size: 0.83rem;
        color: var(--r-muted);
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
    }}
    .st-key-manual_refresh_btn button {{
        height: 36px !important;
        min-height: 36px !important;
        padding: 0 12px !important;
        background: transparent !important;
        color: var(--r-primary) !important;
        font-family: 'JetBrains Mono', 'Noto Sans TC', monospace !important;
        font-weight: 700 !important;
        font-size: 0.82rem !important;
        border: 1.5px solid var(--r-primary) !important;
        border-radius: 8px !important;
        box-shadow: none !important;
        white-space: nowrap !important;
    }}
    .st-key-manual_refresh_btn button:hover {{
        background: var(--r-target) !important;
    }}

    /* 車格小卡（外框為 st.container，內含資訊 + 沒車位按鈕） */
    [class*="st-key-card_"] {{
        background: var(--r-card);
        border: 1px solid var(--r-border);
        border-left: 4px solid var(--r-secondary);
        border-radius: 8px;
        padding: 10px 12px;
        min-height: 64px;
        box-sizing: border-box;
        gap: 0 !important;
        cursor: pointer;
        transition: border-color 0.15s ease, box-shadow 0.15s ease, background-color 0.2s ease, opacity 0.2s ease;
    }}
    [class*="st-key-card_"]:hover {{
        border-color: var(--r-primary);
        border-left-color: var(--r-primary);
        box-shadow: var(--r-glow);
    }}
    [class*="st-key-card_"] [data-testid="stHorizontalBlock"] {{
        flex-wrap: nowrap !important;
        gap: 0.5rem !important;
        align-items: center !important;
    }}
    [class*="st-key-card_"] [data-testid="stColumn"],
    [class*="st-key-card_"] [data-testid="column"] {{
        min-width: 0 !important;
    }}
    [class*="st-key-card_"] [data-testid="stColumn"]:first-child,
    [class*="st-key-card_"] [data-testid="column"]:first-child {{
        flex: 1 1 auto !important;
        width: auto !important;
    }}
    [class*="st-key-card_"] [data-testid="stColumn"]:last-child,
    [class*="st-key-card_"] [data-testid="column"]:last-child {{
        flex: 0 0 76px !important;
        width: 76px !important;
        min-width: 76px !important;
    }}

    [class*="st-key-spot_list"] [data-testid="stVerticalBlock"] {{
        gap: 0.6rem !important;
    }}

    .spot-item {{
        background: transparent;
        border: none;
        padding: 0 0 8px 0;
        margin: 0;
        min-width: 0;
        display: flex;
        flex-direction: column;
        justify-content: center;
        font-family: 'JetBrains Mono', 'Noto Sans TC', monospace;
    }}
    .spot-line-1 {{
        color: var(--r-primary);
        font-weight: 700;
        font-size: 0.9rem;
         line-height: 1.4;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
    }}
    .spot-line-2 {{
        color: var(--r-muted);
        font-size: 0.78rem;
        line-height: 1.5;
        margin-top: 3px;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
    }}

    /* 沒車位（暗灰色）卡片樣式 */
    [class*="st-key-card_occ_"] {{
        background: rgba(55, 65, 81, 0.65) !important;
        border-color: rgba(156, 163, 175, 0.35) !important;
        border-left: 4px solid #6B7280 !important;
        box-shadow: none !important;
        opacity: 0.85;
    }}
    [class*="st-key-card_occ_"] .spot-line-1 {{
        color: #D1D5DB !important;
    }}
    [class*="st-key-card_occ_"] .spot-line-2 {{
        color: #9CA3AF !important;
    }}

    /* 「沒車位」按鈕（琥珀色系） */
    div[class*="st-key-occ_btn_"] button {{
        height: 38px !important;
        min-height: 38px !important;
        margin: 0 !important;
        padding: 0 6px !important;
        background: linear-gradient(90deg, #F59E0B, #D97706) !important;
        color: #111827 !important;
        font-family: 'JetBrains Mono', 'Noto Sans TC', monospace !important;
        font-weight: 700 !important;
        font-size: 0.78rem !important;
        border: none !important;
        border-radius: 8px !important;
        white-space: nowrap !important;
        position: relative;
        top: 2px;
    }}
    div[class*="st-key-occ_btn_"] button:hover {{
        filter: brightness(1.08);
    }}

    /* 「復原」按鈕（暗灰色系） */
    div[class*="st-key-rst_btn_"] button {{
        height: 38px !important;
        min-height: 38px !important;
        margin: 0 !important;
        padding: 0 6px !important;
        background: #4B5563 !important;
        color: #F9FAFB !important;
        font-family: 'JetBrains Mono', 'Noto Sans TC', monospace !important;
        font-weight: 700 !important;
        font-size: 0.78rem !important;
        border: 1px solid #9CA3AF !important;
        border-radius: 8px !important;
        box-shadow: none !important;
        white-space: nowrap !important;
        position: relative;
        top: 2px;
    }}
    div[class*="st-key-rst_btn_"] button:hover {{
        background: #374151 !important;
    }}

    .stLinkButton {{
        margin-top: 10px;
        margin-bottom: 8px;
    }}
    .stLinkButton > a {{
        background: linear-gradient(90deg, #10B981, #059669) !important;
        color: #FFFFFF !important;
        font-weight: 700 !important;
        font-size: 0.86rem !important;
        border: none !important;
        border-radius: 8px !important;
        padding: 0.4rem 0.7rem !important;
        box-shadow: 0 2px 10px rgba(16, 185, 129, 0.35) !important;
        height: 46px !important;
        display: flex !important;
        align-items: center !important;
        justify-content: center !important;
    }}
    .stLinkButton > a:hover {{
        filter: brightness(1.1);
    }}

    /* PC：地圖上方與清單上方的標題列等高，讓地圖頂端與 #01 卡片對齊 */
    @media (min-width: 769px) {{
        .st-key-map_hdr,
        .st-key-list_hdr {{
            height: 40px !important;
            min-height: 40px !important;
            max-height: 40px !important;
            justify-content: center !important;
            overflow: visible !important;
        }}
    }}

    @media (max-width: 768px) {{
        [data-testid="stMainBlockContainer"],
        .block-container {{
            padding-top: 3.8rem !important;
            padding-left: 0.8rem !important;
            padding-right: 0.8rem !important;
        }}
        [data-testid="stMainBlockContainer"] [data-testid="stVerticalBlock"] {{
            gap: 1rem !important;
        }}
        .hud-header-card {{
            height: auto;
            padding: 10px 14px;
        }}
        .hacker-title,
        .hud-sub-line,
        .hud-coord-line {{
            white-space: normal;
            overflow: visible;
            text-overflow: clip;
        }}
        .hud-pill-grid {{
            grid-template-columns: repeat(2, minmax(0, 1fr));
            gap: 0.3rem;
            margin-top: 0.3rem;
            margin-bottom: 1.2rem;
        }}
        .hud-pill {{
            height: auto;
            padding: 10px 6px;
        }}
        .target-banner {{
            height: auto;
            min-height: 46px;
            padding: 12px 14px;
            margin-top: 0 !important;
            margin-bottom: 0 !important;
        }}
        .target-banner-text {{
            white-space: normal;
            overflow: visible;
            line-height: 1.45;
        }}
        .stLinkButton {{
            margin-top: 0.2rem !important;
            margin-bottom: 0 !important;
        }}
        .stLinkButton > a {{
            height: 44px !important;
        }}
        [data-testid="stAlert"] {{
            margin-top: 0 !important;
            margin-bottom: 0 !important;
        }}
        .map-hint-box {{
            height: auto;
            white-space: normal;
            font-size: 0.78rem;
            line-height: 1.45;
        }}

        .st-key-manual_refresh_btn button {{
            height: 42px !important;
            min-height: 42px !important;
        }}

        .st-key-map_hdr {{
            gap: 0.5rem !important;
        }}
        .st-key-map_hdr [data-testid="stVerticalBlock"] {{
            gap: 0.5rem !important;
        }}
        .st-key-list_hdr {{
            margin-top: 0.4rem;
            margin-bottom: 0.6rem;
        }}
    }}
</style>
""",
    unsafe_allow_html=True,
)


# ==========================================
# 6. 資料抓取函式（TDX 路段對照表 + 市府即時車位）
# ==========================================
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
SEGMENTS_BACKUP_PATH = os.path.join(BASE_DIR, "data", "taichung_segments.json")
TDX_SEGMENT_URL = "https://tdx.transportdata.tw/api/basic/v1/Parking/OnStreet/ParkingSegment/City/Taichung?$format=JSON"
GOV_PARKING_URL = "https://newdatacenter.taichung.gov.tw/api/v1/no-auth/resource.download?rid=1744bc00-cd16-48f3-9632-309f364662bb"
BROWSER_HEADERS = {
    "accept": "application/json",
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
}
TW_TZ = timezone(timedelta(hours=8))
TDX_RETRY_COOLDOWN = 30 * 60  # TDX 訪客每日僅 20 次：失敗後 30 分鐘內不再即時呼叫
GOV_REQUIRED_COLUMNS = {"Lat", "Lng", "status", "PS_type", "Section_ID", "PS_ID"}


@st.cache_resource
def get_api_state():
    """跨使用者共用的 API 失敗紀錄（用於冷卻計時）。"""
    return {"tdx_fail_ts": 0.0}


def parse_segments(data):
    """TDX 路段 JSON -> {路段代碼: {"name": 路名, "fare": 費用說明}}"""
    segments = data.get("ParkingSegments", []) if isinstance(data, dict) else data
    if not isinstance(segments, list):
        raise ValueError("TDX 回傳格式非預期")
    seg_map = {}
    for s in segments:
        if not isinstance(s, dict):
            continue
        sid = str(s.get("ParkingSegmentID", "")).strip()
        if not sid:
            continue
        name = str((s.get("ParkingSegmentName") or {}).get("Zh_tw", "")).strip()
        fare = str(s.get("FareDescription") or "").strip()
        if name or fare:
            seg_map[sid] = {"name": name, "fare": fare}
    if not seg_map:
        raise ValueError("TDX 路段資料為空")
    return seg_map


@st.cache_data(ttl=86400, show_spinner=False)
def fetch_tdx_segments_live():
    # 只有成功才會被快取（例外不會），所以成功後 24 小時內不會再消耗 TDX 額度
    res = requests.get(TDX_SEGMENT_URL, headers=BROWSER_HEADERS, timeout=12)
    res.raise_for_status()
    return parse_segments(res.json())


@st.cache_data(ttl=3600, show_spinner=False)
def load_segments_backup():
    try:
        with open(SEGMENTS_BACKUP_PATH, "r", encoding="utf-8") as f:
            return parse_segments(json.load(f))
    except Exception:
        return {}


def get_segment_info():
    """回傳 (路段資料, 狀態)；狀態：ok=即時成功、backup=改用備份檔、fail=兩者皆失敗"""
    state = get_api_state()
    if time.time() - state["tdx_fail_ts"] >= TDX_RETRY_COOLDOWN:
        try:
            info = fetch_tdx_segments_live()
            state["tdx_fail_ts"] = 0.0
            return info, "ok"
        except Exception:
            state["tdx_fail_ts"] = time.time()
    backup = load_segments_backup()
    if backup:
        return backup, "backup"
    return {}, "fail"


def make_empty_parking_df():
    """尚未收到瀏覽器傳回的市府資料時使用的空表（欄位齊全，後續流程不會缺欄位）"""
    return pd.DataFrame(
        {
            "Lat": pd.Series(dtype="float64"),
            "Lng": pd.Series(dtype="float64"),
            "status": pd.Series(dtype="object"),
            "PS_type": pd.Series(dtype="object"),
            "Section_ID": pd.Series(dtype="object"),
            "PS_ID": pd.Series(dtype="object"),
        }
    )


def build_parking_df(data):
    """瀏覽器傳回的市府 JSON -> 清理後的 DataFrame（欄位檢查 / 轉數值 / 座標過濾）"""
    if isinstance(data, dict):
        for key in ("data", "result", "records", "items"):
            if isinstance(data.get(key), list):
                data = data[key]
                break
        else:
            raise ValueError(f"API 回傳格式非預期：{str(data)[:100]}")
    if not isinstance(data, list):
        raise ValueError("API 回傳格式非預期")
    df = pd.DataFrame(data)
    missing = GOV_REQUIRED_COLUMNS - set(df.columns)
    if df.empty or missing:
        raise ValueError(f"API 資料為空或缺少欄位：{sorted(missing)}")
    df["Lat"] = pd.to_numeric(df["Lat"], errors="coerce")
    df["Lng"] = pd.to_numeric(df["Lng"], errors="coerce")
    df["status"] = df["status"].astype(str).str.strip()
    df["PS_type"] = df["PS_type"].astype(str).str.strip()
    df = df[(df["Lat"] > 20) & (df["Lng"] > 118)]
    return df.reset_index(drop=True)


def handle_parking_event(ev):
    """處理瀏覽器回傳的 PARKING_DATA / PARKING_ERROR；有新事件回傳 True（需要 rerun 讓確認訊號回傳給前端）"""
    try:
        token = int(ev.get("token") or 0)
    except (TypeError, ValueError):
        token = 0
    if token <= st.session_state.last_handled_parking_token:
        return False
    st.session_state.last_handled_parking_token = token

    if ev.get("action") == "PARKING_DATA":
        try:
            df = build_parking_df(ev.get("data"))
            fetch_time = str(
                ev.get("fetch_time") or datetime.now(TW_TZ).strftime("%H:%M:%S")
            )
            st.session_state.last_parking = (df, fetch_time, str(token))
            st.session_state.parking_data_ts = token
            st.session_state.parking_error = ""
        except Exception as exc:
            st.session_state.parking_error = f"{type(exc).__name__}: {exc}"[:120]
    else:
        err = str(ev.get("error") or "瀏覽器抓取市府資料失敗")
        st.session_state.parking_error = err[:120]
    return True


# ==========================================
# 7. 局部隔離渲染區塊（切換三種模式零閃爍 + 全模式手動刷新）
# ==========================================
@st.fragment
def render_radar_dashboard():
    mode = st.session_state.pos_mode

    if mode == "TRACK":
        st_autorefresh(interval=15000, key="gps_auto_tracker")

    my_lat, my_lng = None, None
    gps_status = "WAITING"

    if mode == "MANUAL":
        my_lat = st.session_state.manual_lat
        my_lng = st.session_state.manual_lng
        gps_status = "自訂"
    elif mode == "TRACK":
        loc = get_geolocation(component_key=f"geo_track_{st.session_state.geo_req_id}")
        if loc and "coords" in loc:
            my_lat = loc["coords"]["latitude"]
            my_lng = loc["coords"]["longitude"]
            st.session_state.current_lat = my_lat
            st.session_state.current_lng = my_lng
            st.session_state.manual_lat = my_lat
            st.session_state.manual_lng = my_lng
            gps_status = "追蹤"
        elif st.session_state.current_lat is not None:
            my_lat = st.session_state.current_lat
            my_lng = st.session_state.current_lng
            gps_status = "追蹤"
        else:
            st.warning(
                "📡 正在等待 GPS 訊號鎖定...（請允許瀏覽器定位權限，或於左側切換為「📌 自訂（手動刷新）」）"
            )
            return
    else:
        if (
            st.session_state.current_lat is not None
            and st.session_state.current_lng is not None
        ):
            my_lat = st.session_state.current_lat
            my_lng = st.session_state.current_lng
            gps_status = "當前"
        else:
            loc = get_geolocation(
                component_key=f"geo_curr_{st.session_state.geo_req_id}"
            )
            if loc and "coords" in loc:
                my_lat = loc["coords"]["latitude"]
                my_lng = loc["coords"]["longitude"]
                st.session_state.current_lat = my_lat
                st.session_state.current_lng = my_lng
                st.session_state.manual_lat = my_lat
                st.session_state.manual_lng = my_lng
                gps_status = "當前"
            else:
                st.warning(
                    "📡 正在取得當前 GPS 座標...（請允許瀏覽器定位權限，或於左側切換為「📌 自訂（手動刷新）」）"
                )
                return

    # 市府車位資料由使用者瀏覽器（台灣 IP）抓取後回傳；尚未收到時先渲染地圖，讓前端開始下載
    parking = st.session_state.last_parking
    parking_err = st.session_state.parking_error
    if parking is None:
        df = make_empty_parking_df()
        fetch_time = "--:--:--"
        batch_id = None
        gov_ok = False
        gov_icon = "🔴" if parking_err else "⏳"
        gov_tip = (
            f"瀏覽器載入失敗，將自動重試：{parking_err}"
            if parking_err
            else "正在透過瀏覽器下載市府車位資料"
        )
        if parking_err:
            st.error(f"⚠️ 無法取得市府車位資料，將自動重試。（{parking_err}）")
        else:
            st.info("📡 正在透過瀏覽器下載市府最新車位資料...")
    else:
        df, fetch_time, batch_id = parking
        gov_ok = not parking_err
        gov_icon = "🟢" if gov_ok else "🔴"
        gov_tip = (
            "市府車位資料載入成功"
            if gov_ok
            else f"載入失敗，顯示上次資料：{parking_err}"
        )
        if not gov_ok:
            st.warning("⚠️ 市府車位資料更新失敗，目前顯示的是上次成功取得的資料。")

    # 當 10 分鐘資料快取失效重抓或強制重抓產生新 batch_id 時，自動重置沒車位清單
    if st.session_state.last_data_batch_id != batch_id:
        st.session_state.occupied_spots = set()
        st.session_state.last_data_batch_id = batch_id

    seg_info, tdx_status = get_segment_info()
    road_map = {k: v["name"] for k, v in seg_info.items() if v["name"]}
    fare_map = {k: v["fare"] for k, v in seg_info.items() if v["fare"]}

    empty_df = df[(df["status"] == "0") & (df["PS_type"] == spot_type)].copy()
    lat_diff = (empty_df["Lat"] - my_lat) * 111000
    lng_diff = (empty_df["Lng"] - my_lng) * 101000
    empty_df["距離(公尺)"] = np.sqrt(lat_diff**2 + lng_diff**2).round(0).astype(int)
    nearby = (
        empty_df[empty_df["距離(公尺)"] <= radius]
        .sort_values("距離(公尺)")
        .reset_index(drop=True)
    )

    nearby["sec_id_clean"] = nearby["Section_ID"].astype(str).str.strip()
    nearby["mapped_road"] = nearby["sec_id_clean"].map(road_map).fillna("")
    nearby["display_road"] = np.where(
        nearby["mapped_road"] != "", nearby["mapped_road"], nearby["sec_id_clean"]
    )
    nearby["fare"] = nearby["sec_id_clean"].map(fare_map).fillna("")
    nearby["rank"] = np.arange(1, len(nearby) + 1)
    # 向量化字串運算（nearby 為空時 DataFrame.apply 會回傳 DataFrame 而報錯）
    ps_id_str = nearby["PS_ID"].astype(str).str.strip()
    nearby["spot_uid"] = nearby["sec_id_clean"] + "_" + ps_id_str
    nearby["is_occupied"] = nearby["spot_uid"].isin(st.session_state.occupied_spots)
    nearby["title_line"] = (
        "#"
        + nearby["rank"].astype(str).str.zfill(2)
        + " 車格 "
        + nearby["PS_ID"].astype(str)
        + " ("
        + nearby["距離(公尺)"].astype(str)
        + "m)"
    )
    nearby["road_line"] = "路段：" + nearby["display_road"].astype(str)

    available_nearby = nearby[~nearby["is_occupied"]].reset_index(drop=True)

    mode_brief_map = {
        "CURRENT": "📡 當前（手動刷新）",
        "TRACK": "🚗 追蹤（每 15 秒自動刷新）",
        "MANUAL": "📌 自訂（手動刷新）",
    }
    mode_brief = mode_brief_map[mode]

    # --- 資料來源狀態燈號 ---
    tdx_icon = {"ok": "🟢", "backup": "🟡", "fail": "🔴"}[tdx_status]
    tdx_tip = {
        "ok": "TDX 路段資料即時載入成功",
        "backup": "TDX 即時呼叫失敗，目前使用備份檔",
        "fail": "TDX 即時與備份皆失敗，僅顯示路段代碼",
    }[tdx_status]
    source_html = (
        f'<span title="{html_lib.escape(gov_tip, quote=True)}">{gov_icon} DATA.GOV</span>'
        "&nbsp;&nbsp;"
        f'<span title="{html_lib.escape(tdx_tip, quote=True)}">{tdx_icon} TDX</span>'
    )

    # --- 頂部列 ---
    top_left, top_right = st.columns([5.6, 4.4])
    with top_left:
        st.markdown(
            f"""
        <div class="hud-header-card">
            <div class="hacker-title">📡 台中車位雷達 (僅地磁車位)</div>
            <div class="hud-sub-line">來源: {source_html} ｜ 車位更新頻率: 10 分鐘</div>
            <div class="hud-coord-line">📍 基準座標: {my_lat:.5f}, {my_lng:.5f}</div>
        </div>
        """,
            unsafe_allow_html=True,
        )

    with top_right:
        min_dist = (
            f"{available_nearby.iloc[0]['距離(公尺)']}m"
            if len(available_nearby) > 0
            else "N/A"
        )
        pill_items = [
            ("定位模式", gps_status),
            ("範圍空位", f"{len(available_nearby)} 格"),
            ("最近距離", min_dist),
            ("最後更新", fetch_time),
        ]
        pills_html = "".join(
            f'<div class="hud-pill"><span class="hud-pill-label">{label}</span>'
            f'<span class="hud-pill-val">{val}</span></div>'
            for label, val in pill_items
        )
        st.markdown(
            f'<div class="hud-pill-grid">{pills_html}</div>', unsafe_allow_html=True
        )

    # --- 第二列：最佳推薦車位橫幅（排除已標記沒車位的車格） ---
    if len(available_nearby) > 0:
        best = available_nearby.iloc[0]
        best_nav = f"https://www.google.com/maps/dir/?api=1&destination={best['Lat']},{best['Lng']}"
        b_col1, b_col2 = st.columns([7.4, 2.6])
        with b_col1:
            st.markdown(
                f"""
            <div class="target-banner">
                <div class="target-banner-text">
                    🎯 <b style="color:var(--r-primary);">最佳推薦：{best['title_line']}</b>
                </div>
            </div>
            """,
                unsafe_allow_html=True,
            )
        with b_col2:
            st.link_button("🚀 立即導航至此車位", best_nav, use_container_width=True)
    elif len(nearby) > 0:
        st.warning(
            "⚠️ 範圍內車格皆已標記為「沒車位」，請點擊右側「復原」或調大掃描半徑。"
        )
    else:
        st.warning(
            f"⚠️ 掃描半徑 {radius} 公尺內無符合車格，請點選左上角 `>` 調大掃描半徑或切換自訂模式點擊其他路口。"
        )

    # --- 第三列：左側大地圖 + 右側清單 ---
    col_map, col_list = st.columns([7.2, 2.8])

    with col_map:
        with st.container(key="map_hdr"):
            hint_col, btn_col = st.columns([8.1, 1.9])
            with hint_col:
                if mode == "MANUAL":
                    st.markdown(
                        '<div class="map-hint-box">📌 自訂模式：拖拉「紅色圖標」或點擊路口，再按右側手動刷新</div>',
                        unsafe_allow_html=True,
                    )
                elif mode == "TRACK":
                    st.markdown(
                        '<div class="map-hint-box">🚗 追蹤模式：每 15 秒自動更新（亦可隨時按右側手動刷新）</div>',
                        unsafe_allow_html=True,
                    )
                else:
                    st.markdown(
                        '<div class="map-hint-box">📡 當前模式：已鎖定當前座標（需要重新定位請按右側手動刷新）</div>',
                        unsafe_allow_html=True,
                    )
            with btn_col:
                if st.button(
                    "🔄 手動刷新", key="manual_refresh_btn", use_container_width=True
                ):
                    st.session_state.refresh_trigger_token += 1
                    if mode in ("CURRENT", "TRACK"):
                        st.session_state.current_lat = None
                        st.session_state.current_lng = None
                        st.session_state.geo_req_id += 1
                        st.rerun()

        spots_payload = []
        for _, r in nearby.iterrows():
            spots_payload.append(
                {
                    "rank": int(r["rank"]),
                    "ps_id": str(r["PS_ID"]),
                    "dist": int(r["距離(公尺)"]),
                    "lat": float(r["Lat"]),
                    "lng": float(r["Lng"]),
                    "title_line": r["title_line"],
                    "road_line": r["road_line"],
                    "fare": str(r["fare"]),
                    "is_occupied": bool(r["is_occupied"]),
                }
            )

        map_event = radar_map_component(
            base_lat=float(my_lat),
            base_lng=float(my_lng),
            radius=int(radius),
            pos_mode=mode,
            circle_color=P["circle_color"],
            circle_fill=P["circle_fill"],
            trigger_token=int(st.session_state.refresh_trigger_token),
            refresh_ack=int(st.session_state.last_handled_token),
            force_sync_token=int(st.session_state.force_sync_token),
            parking_ack=int(st.session_state.last_handled_parking_token),
            parking_data_ts=int(st.session_state.parking_data_ts),
            gov_url=GOV_PARKING_URL,
            spots_json=json.dumps(spots_payload, ensure_ascii=False),
            key="taichung_native_radar_map",
        )

        if isinstance(map_event, dict):
            action = map_event.get("action")
            if action in ("PARKING_DATA", "PARKING_ERROR"):
                # 車位資料事件：更新 last_parking 後 rerun，渲染完整清單與地圖標記
                if handle_parking_event(map_event):
                    st.rerun()
            elif action in ("MANUAL_REFRESH", "STANDARD_REFRESH"):
                ev_token = int(map_event.get("token", 0) or 0)
                if ev_token > st.session_state.last_handled_token:
                    st.session_state.last_handled_token = ev_token
                    if action == "MANUAL_REFRESH":
                        st.session_state.manual_lat = float(map_event["lat"])
                        st.session_state.manual_lng = float(map_event["lng"])
                    # rerun 讓「已收到」確認訊號傳回前端，前端才會送出下一則訊息
                    st.rerun()

    with col_list:
        with st.container(key="list_hdr"):
            st.markdown(
                f'<div class="map-hint-box" style="font-weight:700; color:var(--r-text);">📋 附近空位排行（可用 {len(available_nearby)}/{len(nearby)} 筆，點擊卡片定位）</div>',
                unsafe_allow_html=True,
            )
        with st.container(height=505, border=False, key="spot_list"):
            if len(nearby) > 0:
                for _, row in nearby.iterrows():
                    uid = row["spot_uid"]
                    rank = int(row["rank"])
                    is_occ = bool(row["is_occupied"])
                    card_key = f"card_{'occ' if is_occ else 'ok'}_{rank}"
                    title = html_lib.escape(str(row["title_line"]))
                    road = html_lib.escape(str(row["road_line"]))
                    with st.container(key=card_key):
                        c_info, c_btn = st.columns([7, 3], vertical_alignment="center")
                        with c_info:
                            st.markdown(
                                f'<div class="spot-item" data-rank-id="{rank}" title="點擊於地圖定位並跳動提示">'
                                f'<div class="spot-line-1">{title}</div>'
                                f'<div class="spot-line-2">{road}</div></div>',
                                unsafe_allow_html=True,
                            )
                        with c_btn:
                            if is_occ:
                                if st.button(
                                    "復原",
                                    key=f"rst_btn_{uid}_{rank}",
                                    use_container_width=True,
                                ):
                                    st.session_state.occupied_spots.discard(uid)
                                    st.rerun()
                            else:
                                if st.button(
                                    "沒車位",
                                    key=f"occ_btn_{uid}_{rank}",
                                    use_container_width=True,
                                ):
                                    st.session_state.occupied_spots.add(uid)
                                    st.rerun()
            else:
                st.info("此範圍內無空車位")


render_radar_dashboard()
