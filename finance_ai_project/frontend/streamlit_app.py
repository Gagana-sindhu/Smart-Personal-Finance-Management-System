"""Smart Personal Finance Management System
Modern Streamlit Dashboard with AI-driven Analytics, Budget Intelligence & Expense Prediction.
"""

from __future__ import annotations

import html
import sys
import textwrap
from datetime import date
from pathlib import Path
from typing import Any

import matplotlib.pyplot as plt
import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from config.categories import MANUAL_ENTRY_CATEGORIES  # noqa: E402
from frontend import api_client  # noqa: E402
from parsers.ocr_service import is_ocr_available  # noqa: E402

# ---------------------------------------------------------------------------
# Page Configuration & Global Styling
# ---------------------------------------------------------------------------
st.set_page_config(
    page_title="Smart Personal Finance Management System",
    page_icon="💼",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Inject custom design stylesheet
CSS_PATH = Path(__file__).resolve().parent / "styles" / "main.css"
if CSS_PATH.is_file():
    with open(CSS_PATH, "r", encoding="utf-8") as f:
        st.markdown(f"<style>{f.read()}</style>", unsafe_allow_html=True)

# Session state initialization
for key, default in {
    "logged_in": False,
    "token": "",
    "username": "",
    "auth_view": "landing",
    "pdf_uploader_key": 0,
    "pdf_preview_data": None,
    "last_pdf_name": None,
    "pdf_preview_provider": None,
    "csv_uploader_key": 0,
    "csv_preview_data": None,
    "last_csv_name": None,
    "active_statement_context": None,
    "last_import_summary": None,
}.items():
    if key not in st.session_state:
        st.session_state[key] = default

# Restore persistent session across browser refresh if present in query params
if not st.session_state.logged_in:
    persisted_token = st.query_params.get("session_token")
    if persisted_token:
        try:
            me_info = api_client.get_me(persisted_token)
            st.session_state.logged_in = True
            st.session_state.token = persisted_token
            st.session_state.username = me_info.get("username", "")
            st.session_state.auth_view = "landing"
        except Exception:
            # Token invalid or expired - clear query param
            st.query_params.pop("session_token", None)


def render_html(html_str: str) -> None:
    """Render raw HTML safely without Markdown parser interpretation or backtick quoting."""
    clean = textwrap.dedent(html_str).strip()
    if hasattr(st, "html"):
        st.html(clean)
    else:
        st.markdown(clean, unsafe_allow_html=True)


def inr(value) -> str:
    """Format numeric value as Indian Rupee string."""
    if value is None:
        return "n/a"
    return f"₹{float(value):,.0f}"


# ---------------------------------------------------------------------------
# Modern Dark Landing Page (No Login Form Shown Immediately)
# ---------------------------------------------------------------------------
def landing_page():
    col_nav1, col_nav2 = st.columns([3.5, 1])
    with col_nav1:
        render_html(
            """
            <div style="display: flex; align-items: center; gap: 12px; padding: 0.5rem 0;">
                <div style="background: rgba(13, 148, 136, 0.2); width: 42px; height: 42px; border-radius: 10px; display: flex; align-items: center; justify-content: center; font-size: 1.4rem; border: 1px solid rgba(13, 148, 136, 0.4);">
                    💼
                </div>
                <div>
                    <span style="font-size: 1.25rem; font-weight: 800; color: #ffffff; letter-spacing: -0.02em;">
                        Smart Personal Finance Management System
                    </span>
                    <span class="status-pill pill-active" style="margin-left: 10px; vertical-align: middle;">Enterprise AI</span>
                </div>
            </div>
            """
        )
    with col_nav2:
        st.write("")
        if st.button("🔑 Sign In / Register", key="nav_signin_btn", use_container_width=True, type="primary"):
            st.session_state.auth_view = "auth"
            st.rerun()

    hero_html = """
    <div class="landing-hero">
        <h1 class="landing-title">Smart Personal Finance Management System</h1>
        <p class="landing-subtitle">
            An intelligent financial platform designed to ingest multi-source digital statements, 
            isolate genuine living consumption from peer-to-peer transfers, monitor monthly target budgets, 
            estimate future expenses with statement-scoped forecasting, and deliver actionable spending guidance.
        </p>
    </div>
    """
    render_html(hero_html)

    cta_c1, cta_c2, cta_c3 = st.columns([1.4, 1.2, 1.4])
    with cta_c2:
        if st.button("🚀 Get Started / Sign In", key="hero_get_started", type="primary", use_container_width=True):
            st.session_state.auth_view = "auth"
            st.rerun()

    st.write("")
    st.write("")

    render_html(
        """
        <div class="feature-grid">
            <div class="feature-card">
                <div class="feature-icon-circle">📑</div>
                <h4 class="feature-card-title">Multi-Source Statement Parsing</h4>
                <p class="feature-card-desc">
                    Native digital text extraction for Google Pay and PhonePe statements, with automated Tesseract OCR fallback for scanned or image-based receipts.
                </p>
            </div>
            <div class="feature-card">
                <div class="feature-icon-circle">📊</div>
                <h4 class="feature-card-title">CSV & Manual Entry Center</h4>
                <p class="feature-card-desc">
                    Flexible spreadsheet column normalization supporting diverse header variations, alongside keyboard-friendly manual transaction entry.
                </p>
            </div>
            <div class="feature-card">
                <div class="feature-icon-circle">🧠</div>
                <h4 class="feature-card-title">Automatic Categorization</h4>
                <p class="feature-card-desc">
                    Intelligent classification pipeline pairing deterministic merchant keyword heuristics with multi-class supervised classification.
                </p>
            </div>
            <div class="feature-card">
                <div class="feature-icon-circle">⚖️</div>
                <h4 class="feature-card-title">Real-Consumption Isolation</h4>
                <p class="feature-card-desc">
                    Strict mathematical separation of peer-to-peer (P2P) transfers, self-transfers, cashbacks, and reversals from living consumption expenses.
                </p>
            </div>
            <div class="feature-card">
                <div class="feature-icon-circle">🎯</div>
                <h4 class="feature-card-title">1-to-1 Monthly Budget Tracking</h4>
                <p class="feature-card-desc">
                    Real-time monitoring against user-configured monthly income and budget limits, with proactive threshold alerts at 80% and 100% capacity.
                </p>
            </div>
            <div class="feature-card">
                <div class="feature-icon-circle">🔮</div>
                <h4 class="feature-card-title">Strict Statement-Scoped Forecasting</h4>
                <p class="feature-card-desc">
                    Next-month expense projections isolated strictly to the active uploaded statement and provider, preventing historical database data leakage.
                </p>
            </div>
            <div class="feature-card">
                <div class="feature-icon-circle">💡</div>
                <h4 class="feature-card-title">Dual Spending Guidance</h4>
                <p class="feature-card-desc">
                    Separate analytical views: View A evaluates current-month budget status while View B formulates proactive discretionary trims for upcoming forecast gaps.
                </p>
            </div>
            <div class="feature-card">
                <div class="feature-icon-circle">🛡️</div>
                <h4 class="feature-card-title">Discretionary Trim Safeguards</h4>
                <p class="feature-card-desc">
                    Optimization algorithms target flexible spending (Shopping, Dining, Entertainment) while strictly protecting essential living expenses (Groceries, Utilities).
                </p>
            </div>
            <div class="feature-card">
                <div class="feature-icon-circle">🔒</div>
                <h4 class="feature-card-title">Local Security & Data Privacy</h4>
                <p class="feature-card-desc">
                    Standalone SQLite database with scrypt password encryption. Financial data and statement records remain strictly on your local system.
                </p>
            </div>
        </div>
        """
    )


# ---------------------------------------------------------------------------
# Dedicated Authentication View
# ---------------------------------------------------------------------------
def auth_page():
    back_c1, back_c2 = st.columns([1, 4])
    with back_c1:
        if st.button("← Back to Overview", key="auth_back_btn"):
            st.session_state.auth_view = "landing"
            st.rerun()

    auth_c1, auth_c2, auth_c3 = st.columns([1, 1.4, 1])
    with auth_c2:
        render_html(
            """
            <div class="auth-header">
                <div style="background: rgba(13, 148, 136, 0.2); width: 48px; height: 48px; border-radius: 12px; display: inline-flex; align-items: center; justify-content: center; font-size: 1.6rem; border: 1px solid rgba(13, 148, 136, 0.4); margin-bottom: 0.75rem;">
                    💼
                </div>
                <h3>Account Access</h3>
                <p>Sign in to your financial workspace or create a new user profile.</p>
            </div>
            """
        )

        tab_login, tab_register = st.tabs(["🔑 Sign In", "📝 Create Account"])

        with tab_login:
            user = st.text_input("Username", key="login_user", placeholder="Enter your username")
            show_pwd = st.checkbox("Show password", key="show_login_pass")
            pwd = st.text_input(
                "Password",
                type="default" if show_pwd else "password",
                key="login_pass",
                placeholder="Enter your password",
            )
            remember_me = st.checkbox(
                "Remember session in URL across page refreshes",
                key="login_remember_me",
                value=False,
                help="Stores session token in the browser URL query parameter to persist across browser refreshes. Leave unchecked on public or shared computers.",
            )
            st.write("")
            if st.button("Sign In to Account", type="primary", use_container_width=True, key="btn_signin"):
                if not user.strip() or not pwd:
                    st.warning("Please enter both username and password.")
                else:
                    with st.spinner("Authenticating credentials..."):
                        try:
                            data = api_client.login(user.strip(), pwd)
                            st.session_state.logged_in = True
                            st.session_state.token = data["token"]
                            st.session_state.username = user.strip()
                            st.session_state.auth_view = "landing"
                            if remember_me:
                                st.query_params["session_token"] = data["token"]
                            else:
                                st.query_params.pop("session_token", None)
                            st.rerun()
                        except api_client.ApiError as exc:
                            st.error(f"Authentication failed: {exc}")

        with tab_register:
            reg_user = st.text_input("Choose Username", key="reg_user", placeholder="At least 3 characters")
            show_reg_pwd = st.checkbox("Show password", key="show_reg_pass")
            reg_pwd = st.text_input(
                "Choose Password",
                type="default" if show_reg_pwd else "password",
                key="reg_pass",
                placeholder="At least 6 characters",
            )
            st.write("")
            if st.button("Register New User", use_container_width=True, key="btn_register"):
                if len(reg_user.strip()) < 3:
                    st.warning("Username must be at least 3 characters.")
                elif len(reg_pwd) < 6:
                    st.warning("Password must be at least 6 characters.")
                else:
                    with st.spinner("Creating user profile..."):
                        try:
                            api_client.register(reg_user.strip(), reg_pwd)
                            st.success("Account created successfully! Switch to the Sign In tab to log in.")
                        except api_client.ApiError as exc:
                            st.error(f"Registration failed: {exc}")


def login_page():
    """Authentication view for backwards compatibility with tests."""
    hero_html = """
    <div class="landing-hero">
        <h1 class="landing-title">Smart Personal Finance Management System</h1>
    </div>
    """
    render_html(hero_html)
    auth_page()


# ---------------------------------------------------------------------------
# Data Visualizations & Chart Helpers (Dark Fintech Styled)
# ---------------------------------------------------------------------------
CHART_PALETTE = [
    "#0d9488", "#2563eb", "#6366f1", "#8b5cf6",
    "#ec4899", "#f59e0b", "#10b981", "#64748b",
    "#0284c7", "#14b8a6", "#3b82f6", "#a855f7",
]


def chart_donut(category_totals: dict[str, float]):
    if not category_totals:
        st.info("No expense categories recorded for this period.")
        return
    series = pd.Series(category_totals).sort_values(ascending=False)
    fig, ax = plt.subplots(figsize=(4.5, 4.5), facecolor="#131f37")
    ax.set_facecolor("#131f37")
    colors = CHART_PALETTE[: len(series)]
    wedges, _ = ax.pie(
        series,
        startangle=90,
        colors=colors,
        wedgeprops=dict(width=0.42, edgecolor="#131f37", linewidth=2),
    )
    legend = ax.legend(
        wedges,
        [f"{name} ({inr(val)})" for name, val in series.items()],
        loc="center left",
        bbox_to_anchor=(1.0, 0.5),
        fontsize=8,
        frameon=False,
    )
    for text in legend.get_texts():
        text.set_color("#cbd5e1")
    ax.set_title("Consumption by Category", fontsize=11, fontweight="bold", pad=12, color="#ffffff")
    st.pyplot(fig, use_container_width=True)
    plt.close(fig)


def chart_bar(category_totals: dict[str, float]):
    if not category_totals:
        return
    series = pd.Series(category_totals).sort_values()
    fig, ax = plt.subplots(figsize=(4.5, 4.5), facecolor="#131f37")
    ax.set_facecolor("#131f37")
    series.plot(kind="barh", ax=ax, color="#14b8a6", edgecolor="none", width=0.65)
    ax.set_xlabel("Amount (₹)", fontsize=9, fontweight="bold", color="#cbd5e1")
    ax.set_title("Category Spending Comparison", fontsize=11, fontweight="bold", pad=12, color="#ffffff")
    ax.tick_params(colors="#cbd5e1", labelsize=8)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#334155")
    ax.spines["bottom"].set_color("#334155")
    fig.tight_layout()
    st.pyplot(fig, use_container_width=True)
    plt.close(fig)


def chart_monthly(monthly_trend: dict[str, float]):
    if not monthly_trend:
        st.info("Need dated debit transactions to generate monthly consumption trend.")
        return
    series = pd.Series(monthly_trend).sort_index()
    fig, ax = plt.subplots(figsize=(5, 4.5), facecolor="#131f37")
    ax.set_facecolor("#131f37")
    series.plot(kind="bar", ax=ax, color="#3b82f6", edgecolor="none", width=0.55)
    ax.set_ylabel("Consumption Spending (₹)", fontsize=9, fontweight="bold", color="#cbd5e1")
    ax.set_title("Monthly Consumption Trend", fontsize=11, fontweight="bold", pad=12, color="#ffffff")
    ax.tick_params(colors="#cbd5e1", labelsize=8)
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color("#334155")
    ax.spines["bottom"].set_color("#334155")
    plt.setp(ax.get_xticklabels(), rotation=45, ha="right", fontsize=8, color="#cbd5e1")
    fig.tight_layout()
    st.pyplot(fig, use_container_width=True)
    plt.close(fig)


# ---------------------------------------------------------------------------
# Check Login State & Entry Routing
# ---------------------------------------------------------------------------
if not st.session_state.logged_in:
    if st.session_state.get("auth_view") == "auth":
        auth_page()
    else:
        landing_page()
    st.stop()

token = st.session_state.token

# ---------------------------------------------------------------------------
# 1. Dashboard Header & Account Overview
# ---------------------------------------------------------------------------
head_col1, head_col2 = st.columns([4.2, 1.2])
with head_col1:
    render_html(
        f"""
        <div style="display: flex; align-items: baseline; gap: 14px; margin-bottom: 0.25rem;">
            <h1 style="margin: 0; font-size: 2.1rem; letter-spacing: -0.03em;">
                Smart Personal Finance Management System
            </h1>
        </div>
        <div style="display: flex; align-items: center; gap: 12px; margin-bottom: 1.25rem;">
            <span style="color: #cbd5e1; font-size: 0.95rem;">
                Welcome back, <strong style="color: #ffffff;">{st.session_state.username}</strong>
            </span>
            <span class="status-pill pill-active">● SQLite Database Active</span>
            <span class="status-pill pill-info">● Ingestion Engine Ready</span>
        </div>
        """
    )
with head_col2:
    st.write("")
    if st.button("🚪 Sign Out", use_container_width=True):
        try:
            api_client.logout(token)
        except Exception:
            pass
        st.session_state.logged_in = False
        st.session_state.token = ""
        st.session_state.username = ""
        st.session_state.auth_view = "landing"
        st.session_state.active_statement_context = None
        st.session_state.pdf_preview_data = None
        st.session_state.last_pdf_name = None
        st.query_params.pop("session_token", None)
        st.rerun()

try:
    overview = api_client.get_summary(token)
except api_client.ApiError as exc:
    st.error(f"Could not load dashboard data: {exc}")
    st.stop()

# ---------------------------------------------------------------------------
# 2. Monthly Income & Budget Settings
# ---------------------------------------------------------------------------
income = float(overview.get("income", 0) or 0)
budget = float(overview.get("budget", 0) or 0)

with st.expander("⚙️ Monthly Income & Budget Targets (User Settings)", expanded=False):
    col_a, col_b, col_c = st.columns([1.5, 1.5, 1])
    with col_a:
        income = st.number_input(
            "Configured Monthly Income (₹)",
            min_value=0.0,
            value=income,
            step=500.0,
            help="Your recurring monthly income. Statement credits (merchant reversals/cashbacks) are not treated as salary.",
        )
    with col_b:
        budget = st.number_input(
            "Target Monthly Budget (₹)",
            min_value=0.0,
            value=budget,
            step=500.0,
            help="Target spending limit. Evaluated 1-to-1 against a single calendar month's actual consumption.",
        )

    existing_cat_budgets = overview.get("category_budgets") or {}
    st.markdown("##### 🎯 Category-Wise Budget Allocations (Optional)")
    st.caption("Assign specific spending limits to categories. The sum of category allocations cannot exceed your overall monthly budget.")

    top_categories = ["Food", "Shopping", "Transport", "Utilities", "Entertainment", "Healthcare", "Education", "Others"]
    cat_inputs = {}
    cat_cols = st.columns(4)
    for idx, c_name in enumerate(top_categories):
        col = cat_cols[idx % 4]
        with col:
            val = float(existing_cat_budgets.get(c_name, 0.0))
            cat_inputs[c_name] = st.number_input(
                f"{c_name} (₹)",
                min_value=0.0,
                value=val,
                step=250.0,
                key=f"cat_budget_input_{c_name}",
            )

    total_cat_alloc = sum(cat_inputs.values())
    is_over_allocated = False
    if budget > 0:
        alloc_pct = (total_cat_alloc / budget) * 100.0
        if total_cat_alloc > budget:
            is_over_allocated = True
            st.error(
                f"🚨 Total allocated category budget (₹{total_cat_alloc:,.0f}) exceeds your target monthly budget "
                f"(₹{budget:,.0f}) by ₹{total_cat_alloc - budget:,.0f} ({alloc_pct:.1f}%). Please reduce allocations before saving."
            )
        else:
            st.caption(
                f"📊 Total Category Allocation: **₹{total_cat_alloc:,.0f}** of **₹{budget:,.0f}** "
                f"({alloc_pct:.1f}% allocated, ₹{budget - total_cat_alloc:,.0f} unallocated buffer)."
            )

    with col_c:
        st.write("")
        st.write("")
        if st.button("💾 Save Settings", use_container_width=True, type="primary"):
            if is_over_allocated:
                st.error("Cannot save: Total category allocations exceed the overall monthly budget.")
            else:
                try:
                    active_cats = {k: v for k, v in cat_inputs.items() if v > 0}
                    api_client.set_budget(token, income, budget, category_budgets=active_cats)
                    st.success("Budget settings and category allocations saved.")
                    st.rerun()
                except api_client.ApiError as exc:
                    st.error(str(exc))

# ---------------------------------------------------------------------------
# 3. Transaction Import Center (PDF + OCR, CSV, Manual)
# ---------------------------------------------------------------------------
st.markdown("### 📥 Transaction Import Center")
ocr_status = "Available (Tesseract v5.5 Active)" if is_ocr_available() else "Unavailable (Requires Tesseract-OCR)"
st.caption(f"Document Processing Engine: **PyMuPDF Direct Text Extraction** with **OCR Fallback**: {ocr_status}")

# Render prominent import result summary if an import was recently executed
if st.session_state.get("last_import_summary"):
    summary = st.session_state.last_import_summary
    if isinstance(summary, dict):
        status_code = summary.get("status", "completed")
        if status_code == "completed":
            status_color = "#10b981"
            border_color = "#10b981"
        elif status_code in {"partial", "all_duplicates"}:
            status_color = "#f59e0b"
            border_color = "#f59e0b"
        else:
            status_color = "#ef4444"
            border_color = "#ef4444"

        extracted_val = summary.get("extracted", summary.get("total_extracted", 0))
        inserted_val = summary.get("inserted", summary.get("imported", 0))
        duplicate_val = summary.get("duplicate", summary.get("duplicates_skipped", 0))
        invalid_val = summary.get("invalid", summary.get("invalid_rejected", 0))
        status_lbl = summary.get("status_label") or ("Completed" if status_code == "completed" else "Skipped Duplicates")

        source_info = html.escape(str(summary.get("filename") or "Statement"))
        provider_info = html.escape(str(summary.get("provider") or "Statement")).replace("_", " ").title()

        render_html(
            f"""
            <div style="background: rgba(15, 23, 42, 0.95); border: 2px solid {border_color}; border-radius: 12px; padding: 20px 24px; margin: 16px 0 20px 0; box-shadow: 0 4px 20px rgba(0,0,0,0.3);">
                <div style="display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 10px; margin-bottom: 14px; border-bottom: 1px solid rgba(255,255,255,0.08); padding-bottom: 10px;">
                    <div>
                        <span style="font-size: 1.15rem; font-weight: 700; color: #f8fafc;">📋 Statement Import Result Summary</span>
                        <span style="margin-left: 10px; font-size: 0.85rem; color: #94a3b8;">Source: <strong>{source_info}</strong> ({provider_info})</span>
                    </div>
                    <div>
                        <span style="background: {status_color}22; color: {status_color}; border: 1px solid {status_color}; padding: 4px 12px; border-radius: 999px; font-weight: 600; font-size: 0.85rem;">
                            {html.escape(str(status_lbl))}
                        </span>
                    </div>
                </div>
                <div style="display: grid; grid-template-columns: repeat(auto-fit, minmax(180px, 1fr)); gap: 12px;">
                    <div style="background: rgba(30, 41, 59, 0.7); border-radius: 8px; padding: 12px 16px; border: 1px solid rgba(255,255,255,0.05);">
                        <div style="color: #94a3b8; font-size: 0.82rem; font-weight: 500; text-transform: uppercase; letter-spacing: 0.03em;">Transactions Extracted from PDF</div>
                        <div style="font-size: 1.45rem; font-weight: 700; color: #38bdf8; margin-top: 4px;">{extracted_val}</div>
                    </div>
                    <div style="background: rgba(30, 41, 59, 0.7); border-radius: 8px; padding: 12px 16px; border: 1px solid rgba(255,255,255,0.05);">
                        <div style="color: #94a3b8; font-size: 0.82rem; font-weight: 500; text-transform: uppercase; letter-spacing: 0.03em;">New Transactions Inserted</div>
                        <div style="font-size: 1.45rem; font-weight: 700; color: #4ade80; margin-top: 4px;">{inserted_val}</div>
                    </div>
                    <div style="background: rgba(30, 41, 59, 0.7); border-radius: 8px; padding: 12px 16px; border: 1px solid rgba(255,255,255,0.05);">
                        <div style="color: #94a3b8; font-size: 0.82rem; font-weight: 500; text-transform: uppercase; letter-spacing: 0.03em;">Duplicate Transactions Skipped</div>
                        <div style="font-size: 1.45rem; font-weight: 700; color: #fbbf24; margin-top: 4px;">{duplicate_val}</div>
                    </div>
                    <div style="background: rgba(30, 41, 59, 0.7); border-radius: 8px; padding: 12px 16px; border: 1px solid rgba(255,255,255,0.05);">
                        <div style="color: #94a3b8; font-size: 0.82rem; font-weight: 500; text-transform: uppercase; letter-spacing: 0.03em;">Invalid Transactions Rejected</div>
                        <div style="font-size: 1.45rem; font-weight: 700; color: #f87171; margin-top: 4px;">{invalid_val}</div>
                    </div>
                </div>
            </div>
            """
        )
        if st.button("✕ Dismiss Summary", key="dismiss_import_summary_btn"):
            st.session_state.last_import_summary = None
            st.rerun()

import_tabs = st.tabs(["📄 PDF Statement (UPI / Bank)", "📊 CSV Spreadsheet", "✍️ Manual Transaction Entry"])

with import_tabs[0]:
    st.markdown("#### 📄 Upload Digital or Scanned PDF Statement")
    st.caption("Upload Google Pay or PhonePe statement. Preview the statement without modifying database records.")

    col_prov, col_file = st.columns([1, 2.5])
    with col_prov:
        provider_options = ["Auto-Detect Provider", "Google Pay", "PhonePe"]
        selected_prov_label = st.selectbox(
            "Statement Provider Override",
            provider_options,
            help="Leave as Auto-Detect or explicitly specify the provider.",
            key="pdf_provider_override_choice",
        )
        provider_hint = None
        if selected_prov_label == "Google Pay":
            provider_hint = "google_pay"
        elif selected_prov_label == "PhonePe":
            provider_hint = "phonepe"

    with col_file:
        uploader_key = f"pdf_uploader_{st.session_state.pdf_uploader_key}"
        pdf_file = st.file_uploader(
            "Select statement PDF",
            type=["pdf"],
            key=uploader_key,
            help="Supports native digital statements and scanned/image-only PDFs via automatic OCR fallback.",
        )

    if pdf_file is not None:
        st.session_state.csv_preview_data = None
        st.session_state.last_csv_name = None
        if (
            st.session_state.pdf_preview_data is None
            or st.session_state.last_pdf_name != pdf_file.name
            or st.session_state.pdf_preview_provider != provider_hint
        ):
            # Changing the PDF or provider invalidates stale preview and context
            st.session_state.pdf_preview_data = None
            context = st.session_state.get("active_statement_context")
            if isinstance(context, dict) and context.get("mode") == "preview":
                st.session_state.active_statement_context = None

            with st.spinner("Inspecting and previewing statement (read-only)..."):
                try:
                    preview = api_client.preview_pdf(
                        token,
                        pdf_file.getvalue(),
                        pdf_file.name,
                        provider=provider_hint,
                    )
                    st.session_state.pdf_preview_data = preview
                    st.session_state.last_pdf_name = pdf_file.name
                    st.session_state.pdf_preview_provider = provider_hint
                    st.session_state.active_statement_context = {
                        "mode": "preview",
                        "provider": preview.get("provider"),
                        "filename": pdf_file.name,
                        "transactions": preview.get("transactions", []),
                        "date_range": preview.get("date_range", {}),
                    }
                except api_client.ApiError as exc:
                    st.error(f"Preview inspection failed: {exc}")
                    st.session_state.pdf_preview_data = None
                    st.session_state.last_pdf_name = None
                    st.session_state.pdf_preview_provider = None
                    st.session_state.active_statement_context = None

        if st.session_state.pdf_preview_data:
            prev = st.session_state.pdf_preview_data
            prov_display = prev.get("provider", "unknown").replace("_", " ").title()
            d_range = prev.get("date_range") if isinstance(prev.get("date_range"), dict) else {}
            period_start = d_range.get("start") or "n/a"
            period_end = d_range.get("end") or "n/a"

            render_html(
                f"""
                <div style="background: rgba(19, 31, 55, 0.85); border: 1px solid #243356; border-radius: 10px; padding: 14px 18px; margin: 12px 0;">
                    <div style="display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px;">
                        <div>
                            <span class="status-pill pill-active">🟢 Detected Provider: {prov_display}</span>
                            <span class="status-pill pill-info">📑 {prev.get('transaction_count', 0)} Transactions Found</span>
                            {'<span class="status-pill pill-warning">🔍 OCR Used</span>' if prev.get('ocr_used') else '<span class="status-pill pill-active">⚡ Direct Text Extraction</span>'}
                        </div>
                        <div style="color: #cbd5e1; font-size: 0.88rem;">
                            <strong>Period:</strong> {period_start} to {period_end}
                        </div>
                    </div>
                </div>
                """
            )

            if prev.get("sample_transactions"):
                with st.expander("👁️ View Sample Extracted Rows (Read-Only Preview)", expanded=False):
                    st.dataframe(pd.DataFrame(prev["sample_transactions"]), use_container_width=True)

            if prev.get("warnings"):
                for w in prev["warnings"]:
                    st.warning(f"Inspection notice: {w}")

            btn_col1, btn_col2 = st.columns([1.5, 1.5])
            with btn_col1:
                if st.button("✅ Confirm & Import Transactions", type="primary", use_container_width=True):
                    with st.spinner("Importing and deduplicating transactions in SQLite..."):
                        try:
                            result = api_client.import_pdf(
                                token,
                                pdf_file.getvalue(),
                                pdf_file.name,
                                provider=provider_hint,
                            )
                            import_id = result.get("import_id")
                            extracted_count = result.get("extracted", result.get("total_extracted", len(prev.get("transactions", []))))
                            inserted_count = result.get("inserted", result.get("imported", 0))
                            duplicate_count = result.get("duplicates_skipped", result.get("duplicate", 0))
                            invalid_count = result.get("invalid_rejected", result.get("invalid", 0))
                            status_code = result.get("status", "completed")
                            status_label = result.get("status_label", "Completed Successfully")

                            st.session_state.last_import_summary = {
                                "extracted": extracted_count,
                                "inserted": inserted_count,
                                "duplicate": duplicate_count,
                                "invalid": invalid_count,
                                "status": status_code,
                                "status_label": status_label,
                                "provider": result.get("provider", prev.get("provider", "google_pay")),
                                "filename": pdf_file.name,
                                "import_id": import_id,
                            }
                            st.session_state.active_statement_context = {
                                "mode": "imported",
                                "import_id": import_id,
                                "provider": result.get("provider"),
                                "filename": pdf_file.name,
                            }
                            st.session_state.pdf_preview_data = None
                            st.session_state.last_pdf_name = None
                            st.session_state.pdf_preview_provider = None
                            st.session_state.pdf_uploader_key += 1
                            st.rerun()
                        except api_client.ApiError as exc:
                            st.error(f"Import failed: {exc}")

            with btn_col2:
                if st.button("❌ Cancel / Clear Selection", use_container_width=True):
                    st.session_state.pdf_preview_data = None
                    st.session_state.last_pdf_name = None
                    st.session_state.pdf_preview_provider = None
                    st.session_state.active_statement_context = None
                    st.session_state.pdf_uploader_key += 1
                    st.rerun()
    else:
        context = st.session_state.get("active_statement_context")
        if isinstance(context, dict) and context.get("mode") == "preview" and context.get("provider") in {"google_pay", "phonepe", "pdf"}:
            st.session_state.active_statement_context = None
        st.session_state.pdf_preview_data = None
        st.session_state.last_pdf_name = None
        st.session_state.pdf_preview_provider = None

with import_tabs[1]:
    st.markdown("#### 📊 Upload CSV Spreadsheet Statement")
    st.caption("Upload bank or transaction CSV statement. Preview and validate records before committing to database.")

    csv_uploader_key = f"csv_uploader_{st.session_state.csv_uploader_key}"
    csv_file = st.file_uploader(
        "Upload CSV statement (supports flexible column names)",
        type=["csv"],
        key=csv_uploader_key,
        help="Accepted column variations: Date (txn_date, transaction date), Description (details, merchant, narration), Amount (or separate Debit/Credit columns), Type (dr/cr, direction), UTR/Reference.",
    )

    if csv_file is not None:
        # Cross-tab invalidation: when CSV is active, clear PDF preview
        st.session_state.pdf_preview_data = None
        st.session_state.last_pdf_name = None
        st.session_state.pdf_preview_provider = None

        if (
            st.session_state.csv_preview_data is None
            or st.session_state.last_csv_name != csv_file.name
        ):
            st.session_state.csv_preview_data = None
            context = st.session_state.get("active_statement_context")
            if isinstance(context, dict) and context.get("mode") == "preview":
                st.session_state.active_statement_context = None

            with st.spinner("Inspecting and previewing CSV statement (read-only)..."):
                try:
                    preview = api_client.preview_csv(token, csv_file.getvalue(), csv_file.name)
                    st.session_state.csv_preview_data = preview
                    st.session_state.last_csv_name = csv_file.name
                    st.session_state.active_statement_context = {
                        "mode": "preview",
                        "provider": "csv",
                        "filename": csv_file.name,
                        "transactions": preview.get("transactions", []),
                        "date_range": preview.get("date_range", {}),
                    }
                except api_client.ApiError as exc:
                    st.error(f"CSV preview inspection failed: {exc}")
                    st.session_state.csv_preview_data = None
                    st.session_state.last_csv_name = None
                    st.session_state.active_statement_context = None

        if st.session_state.csv_preview_data:
            cprev = st.session_state.csv_preview_data
            d_range = cprev.get("date_range") if isinstance(cprev.get("date_range"), dict) else {}
            period_start = d_range.get("start") or "n/a"
            period_end = d_range.get("end") or "n/a"
            rows_read = cprev.get("rows_read", len(cprev.get("transactions", [])))
            valid_count = cprev.get("valid_count", len(cprev.get("transactions", [])))
            invalid_count = cprev.get("invalid_count", 0)

            render_html(
                f"""
                <div style="background: rgba(19, 31, 55, 0.85); border: 1px solid #243356; border-radius: 10px; padding: 14px 18px; margin: 12px 0;">
                    <div style="display: flex; align-items: center; justify-content: space-between; flex-wrap: wrap; gap: 8px;">
                        <div>
                            <span class="status-pill pill-active">📊 Format: CSV Spreadsheet</span>
                            <span class="status-pill pill-info">📑 {valid_count} Valid / {rows_read} Rows</span>
                            {'<span class="status-pill pill-warning">⚠️ ' + str(invalid_count) + ' Invalid</span>' if invalid_count > 0 else '<span class="status-pill pill-active">✅ All Rows Valid</span>'}
                        </div>
                        <div style="color: #cbd5e1; font-size: 0.88rem;">
                            <strong>Period:</strong> {period_start} to {period_end}
                        </div>
                    </div>
                </div>
                """
            )

            if cprev.get("sample_transactions"):
                with st.expander("👁️ View Sample Extracted Rows (Read-Only Preview)", expanded=False):
                    st.dataframe(pd.DataFrame(cprev["sample_transactions"]), use_container_width=True)

            if cprev.get("warnings"):
                for w in cprev["warnings"]:
                    st.warning(f"Inspection notice: {w}")
            if cprev.get("invalid_reasons"):
                with st.expander(f"⚠️ View Invalid Row Details ({len(cprev['invalid_reasons'])})", expanded=False):
                    for r in cprev["invalid_reasons"]:
                        st.write(f"- {r}")

            csv_btn1, csv_btn2 = st.columns([1.5, 1.5])
            with csv_btn1:
                if st.button("✅ Confirm & Import CSV", type="primary", use_container_width=True, key="confirm_csv_import"):
                    with st.spinner("Importing and deduplicating CSV records in SQLite..."):
                        try:
                            result = api_client.import_csv(token, csv_file.getvalue(), csv_file.name)
                            import_id = result.get("import_id")
                            extracted_count = result.get("extracted", result.get("total_extracted", len(cprev.get("transactions", []))))
                            inserted_count = result.get("inserted", result.get("imported", 0))
                            duplicate_count = result.get("duplicates_skipped", result.get("duplicate", 0))
                            invalid_count = result.get("invalid_rejected", result.get("invalid", 0))
                            status_code = result.get("status", "completed")
                            status_label = result.get("status_label", "Completed Successfully")

                            st.session_state.last_import_summary = {
                                "extracted": extracted_count,
                                "inserted": inserted_count,
                                "duplicate": duplicate_count,
                                "invalid": invalid_count,
                                "status": status_code,
                                "status_label": status_label,
                                "provider": "csv",
                                "filename": csv_file.name,
                                "import_id": import_id,
                            }
                            st.session_state.active_statement_context = {
                                "mode": "imported",
                                "import_id": import_id,
                                "provider": "csv",
                                "filename": csv_file.name,
                            }
                            st.session_state.csv_preview_data = None
                            st.session_state.last_csv_name = None
                            st.session_state.csv_uploader_key += 1
                            st.rerun()
                        except api_client.ApiError as exc:
                            st.error(f"CSV import error: {exc}")
            with csv_btn2:
                if st.button("❌ Cancel / Clear Selection", use_container_width=True, key="cancel_csv_import"):
                    st.session_state.csv_preview_data = None
                    st.session_state.last_csv_name = None
                    st.session_state.active_statement_context = None
                    st.session_state.csv_uploader_key += 1
                    st.rerun()
    else:
        context = st.session_state.get("active_statement_context")
        if isinstance(context, dict) and context.get("mode") == "preview" and context.get("provider") == "csv":
            st.session_state.active_statement_context = None
        st.session_state.csv_preview_data = None
        st.session_state.last_csv_name = None

with import_tabs[2]:
    with st.form("manual_entry_form"):
        man_c1, man_c2, man_c3, man_c4 = st.columns(4)
        with man_c1:
            m_date = st.date_input("Transaction Date", value=date.today())
        with man_c2:
            m_merchant = st.text_input("Merchant / Description", placeholder="e.g. Swiggy, Metro, Rent")
        with man_c3:
            m_amount = st.number_input("Amount (₹)", min_value=1.0, step=10.0)
        with man_c4:
            m_category = st.selectbox("Category", MANUAL_ENTRY_CATEGORIES)

        m_notes = st.text_input("Optional Notes", placeholder="e.g. Cash expense at dinner")
        if st.form_submit_button("Record Manual Transaction", type="primary"):
            if not m_merchant.strip():
                st.warning("Please enter a merchant or description.")
            else:
                try:
                    api_client.add_manual(
                        token,
                        m_date.isoformat(),
                        float(m_amount),
                        m_category,
                        merchant=m_merchant.strip(),
                        direction="debit",
                    )
                    st.success(f"Recorded manual expense of ₹{m_amount:,.0f} for '{m_merchant}'.")
                    st.rerun()
                except api_client.ApiError as exc:
                    st.error(str(exc))

# ---------------------------------------------------------------------------
# 4. Period Selection & Statement Coverage
# ---------------------------------------------------------------------------
st.markdown("---")
st.markdown("### 📅 Period Selection & Statement Scope")

available_months = overview.get("available_months") or []
month_count = int(overview.get("month_count") or 0)
date_range = overview.get("date_range") or {}

if date_range.get("start") and date_range.get("end"):
    st.caption(
        f"Persisted history spans **{date_range.get('start')}** to **{date_range.get('end')}** "
        f"across **{month_count}** calendar month(s) with recorded transactions."
    )
else:
    st.caption("No transactions found in database.")

missing = overview.get("missing_months") or []
if missing:
    st.info(f"ℹ️ Statement gaps detected with no recorded activity: **{', '.join(missing)}**")

try:
    user_imports = api_client.list_imports(token)
except Exception:
    user_imports = []

p_col1, p_col2, p_col3 = st.columns([1.5, 1.2, 1.5])

# Column 1: Analysis Mode & Statement Focus
import_options = ["All Uploaded Statements / Whole DB"]
import_map = {}
for imp in user_imports:
    if imp.get("is_duplicate_reupload"):
        lbl = f"Upload #{imp['id']}: {imp.get('filename') or 'statement'} [Duplicate Re-upload of #{imp.get('original_import_id')}]"
    else:
        lbl = f"Upload #{imp['id']}: {imp.get('filename') or 'statement'} ({imp.get('source_provider', '').replace('_', ' ').title()})"
    if imp.get("first_txn_date") and imp.get("last_txn_date"):
        lbl += f" [{imp['first_txn_date']} to {imp['last_txn_date']}]"
    import_options.append(lbl)
    import_map[lbl] = imp

with p_col1:
    selected_import_label = st.selectbox(
        "Analysis Mode & Statement Focus",
        import_options,
        help="Select a specific statement upload for Mode A isolation, or Whole DB for multi-statement overview.",
        key="statement_upload_focus_select",
    )

selected_import_id = None
effective_import_id = None
selected_import_provider = None
chosen_imp = None
if selected_import_label != "All Uploaded Statements / Whole DB":
    chosen_imp = import_map.get(selected_import_label)
    if chosen_imp:
        selected_import_id = chosen_imp["id"]
        effective_import_id = chosen_imp.get("original_import_id") or chosen_imp["id"]
        selected_import_provider = chosen_imp.get("source_provider")

# Column 2: Source Provider Scope
with p_col2:
    if chosen_imp:
        prov_disp = (selected_import_provider or "Unknown").replace("_", " ").title()
        st.selectbox("Source Provider Scope", [prov_disp], disabled=True, key=f"prov_scope_{selected_import_id}")
        provider_filter_code = selected_import_provider
        selected_provider_label = prov_disp
    else:
        provider_filter_options = ["All Providers", "Google Pay", "PhonePe", "CSV File", "Manual Entry"]
        selected_provider_label = st.selectbox("Source Provider Scope", provider_filter_options, key="prov_scope_wholedb")
        provider_filter_code = None
        if selected_provider_label == "Google Pay":
            provider_filter_code = "google_pay"
        elif selected_provider_label == "PhonePe":
            provider_filter_code = "phonepe"
        elif selected_provider_label == "CSV File":
            provider_filter_code = "csv"
        elif selected_provider_label == "Manual Entry":
            provider_filter_code = "manual"

# Column 3: Analysis Period
with p_col3:
    if chosen_imp:
        s_start = chosen_imp.get("first_txn_date")
        s_end = chosen_imp.get("last_txn_date")
        stmt_bounds_str = f"{s_start} to {s_end}" if (s_start and s_end) else "Full Statement"
        stmt_period_options = [f"Full Statement Period [{stmt_bounds_str}]"]

        # Calculate distinct months spanned by statement
        stmt_months = []
        if s_start and s_end:
            try:
                m_start = pd.Period(s_start[:7], freq="M")
                m_end = pd.Period(s_end[:7], freq="M")
                cur = m_start
                while cur <= m_end:
                    stmt_months.append(str(cur))
                    cur = cur + 1
            except Exception:
                pass
        for sm in stmt_months:
            stmt_period_options.append(f"Calendar month: {sm}")

        selected_label = st.selectbox(
            "Statement Analysis Period",
            stmt_period_options,
            key=f"period_scope_{selected_import_id}",
            help="View the full multi-week statement or narrow down to a specific calendar month.",
        )
    else:
        period_presets = ["All available months", "Last 1 month", "Last 3 months", "Last 6 months"]
        month_specific = [f"Calendar month: {m}" for m in available_months]
        period_options = period_presets + month_specific
        selected_label = st.selectbox(
            "Filter Dashboard Analysis Period",
            period_options,
            key="period_scope_wholedb",
            help="Aggregate transactions across all statements for the selected timeframe.",
        )

# Parse selected period / month
selected_month = None
selected_period = None
if selected_label.startswith("Full Statement Period"):
    selected_period = "all"
    selected_month = None
elif selected_label == "All available months":
    selected_period = "all"
elif selected_label == "Last 1 month":
    selected_period = "1m"
elif selected_label == "Last 3 months":
    selected_period = "3m"
elif selected_label == "Last 6 months":
    selected_period = "6m"
elif selected_label.startswith("Calendar month: "):
    selected_month = selected_label.split("Calendar month: ")[1]

try:
    summary = api_client.get_summary(
        token,
        month=selected_month,
        period=selected_period,
        provider=provider_filter_code,
        import_id=selected_import_id,
    )
except api_client.ApiError as exc:
    st.error(f"Could not load period summary: {exc}")
    st.stop()

scoped_months = summary.get("scoped_months") or ([selected_month] if selected_month else available_months)

start_date_filter = None
end_date_filter = None
if selected_import_id and chosen_imp:
    if selected_month:
        start_date_filter = f"{selected_month}-01"
        last_d = pd.Period(selected_month, freq="M").days_in_month
        end_date_filter = f"{selected_month}-{last_d:02d}"
    else:
        start_date_filter = chosen_imp.get("first_txn_date")
        end_date_filter = chosen_imp.get("last_txn_date")
elif selected_month:
    start_date_filter = f"{selected_month}-01"
    last_d = pd.Period(selected_month, freq="M").days_in_month
    end_date_filter = f"{selected_month}-{last_d:02d}"
elif selected_period in {"1m", "3m", "6m"} and scoped_months:
    start_date_filter = f"{scoped_months[0]}-01"
    last_d = pd.Period(scoped_months[-1], freq="M").days_in_month
    end_date_filter = f"{scoped_months[-1]}-{last_d:02d}"

# Mode Banner for Statement Focus vs Whole DB
if selected_import_id and chosen_imp:
    imp_fname = chosen_imp.get("filename") or f"Statement #{selected_import_id}"
    imp_prov = (chosen_imp.get("source_provider") or "Unknown").replace("_", " ").title()
    d_bounds = f"{chosen_imp.get('first_txn_date')} to {chosen_imp.get('last_txn_date')}" if chosen_imp.get('first_txn_date') else "Full Statement"
    period_tag = f"Calendar Month {selected_month}" if selected_month else f"Full Period ({d_bounds})"
    st.info(
        f"🎯 **Mode A: Statement-Scoped Analysis Active** | **{imp_fname}** ({imp_prov}) | "
        f"Scope: **{period_tag}** | "
        "All metrics, charts, budget utilization, and spending forecast below reflect strictly this statement upload."
    )
    if chosen_imp.get("is_duplicate_reupload") or summary.get("is_duplicate_reupload"):
        st.warning(
            f"ℹ️ **Duplicate Upload Notification:** Upload #{chosen_imp['id']} was a duplicate upload "
            f"({chosen_imp.get('duplicate_count', 0)} duplicate transactions skipped, 0 new). "
            f"The active records are stored under original Upload #{chosen_imp.get('original_import_id')} and are displayed seamlessly."
        )
else:
    st.info(
        f"🌐 **Mode B: Multi-Statement / Whole Database Analysis Active** | "
        f"Aggregating across all uploaded statements and providers for: **{summary.get('period_label', 'Selected Scope')}**."
    )

# Partial month coverage indicator
if selected_month and not selected_import_id:
    coverage = next(
        (c for c in (summary.get("month_coverage") or []) if c.get("month") == selected_month),
        {},
    )
    if coverage.get("has_data") and not coverage.get("is_complete"):
        st.warning(
            f"⚠️ Partial coverage: {selected_month} statement ends on {coverage.get('last_txn_date')}. "
            "Totals reflect recorded activity for this date range."
        )

# ---------------------------------------------------------------------------
# 5. Financial Overview Metrics (Persisted DB Data)
# ---------------------------------------------------------------------------
st.markdown("### 💼 Financial Overview")
st.caption(f"📊 **Statement Period Aggregates:** Calculated from genuine database transactions for **{summary.get('period_label', 'Selected Scope')}** ({summary.get('transaction_count', 0)} transactions).")

# Primary 5 Key Metrics
m1, m2, m3, m4, m5 = st.columns(5)
m1.metric("Total Debits", inr(summary.get("total_debit", 0)))
m2.metric("Total Credits", inr(summary.get("total_credit", 0)), help="All incoming funds (cashbacks, refunds, and credits).")
m3.metric("Actual Consumption", inr(summary.get("consumption_debit", 0)), help="Core consumption debits (strictly excluding transfers and refunds).")

net_flow = summary.get("net_cash_flow", 0)
m4.metric(
    "Net Cash Flow",
    inr(net_flow),
    delta=f"{'+' if net_flow >= 0 else ''}{inr(net_flow)}",
    delta_color="normal",
    help="Total Credits minus Total Debits.",
)

# Metric 5: Monthly Budget Status Badge
tracker = summary.get("budget_tracker") or {}
t_status = tracker.get("status", "no_budget")
status_label_map = {
    "within_budget": "Within Budget",
    "approaching_limit": "Approaching Limit",
    "budget_exceeded": "Budget Exceeded",
    "no_budget": "Budget Not Set",
}
t_budget_val = tracker.get("monthly_budget")
m5.metric(
    "Budget Status",
    status_label_map.get(t_status, "Active"),
    delta=f"{tracker.get('utilization_pct', 0):.1f}% used" if t_budget_val else "No limit",
    delta_color="inverse" if t_status == "budget_exceeded" else "normal",
    help="Current consumption spending evaluated against your monthly budget limit.",
)

# Secondary Breakdown Metrics
s1, s2, s3, s4 = st.columns(4)
s1.metric("Personal Transfers (P2P)", inr(summary.get("personal_transfers", 0)), help="Peer-to-peer transfers excluded from consumption.")
s2.metric("Own-Account Transfers", inr(summary.get("own_account_transfers", 0)), help="Transfers between user's own accounts.")
s3.metric("Refunds & Reversals", inr(summary.get("refunds", 0)), help="Cashbacks, refunds, and reversal credits.")
savings_val = summary.get("estimated_savings")
savings_lbl = summary.get("estimated_savings_label", "Income Remaining After Tracked Consumption")
s4.metric(
    savings_lbl,
    inr(savings_val) if savings_val is not None else "n/a",
    help="Configured monthly income minus tracked consumption spending in the selected month.",
)

if summary.get("savings_formula"):
    st.caption(f"**Calculation Basis:** {summary.get('savings_formula')}")
if summary.get("savings_limitations"):
    st.caption(f"ℹ️ **Limitations:** {summary.get('savings_limitations')}")

# ---------------------------------------------------------------------------
# 6. Monthly Budget Tracker & Alerts
# ---------------------------------------------------------------------------
st.markdown("---")
st.markdown("### 🎯 Monthly Budget Tracker & Spending Status")
t_budget = tracker.get("monthly_budget")
t_cons = tracker.get("consumption_spending", 0.0)
t_rem = tracker.get("remaining_budget")
t_over = tracker.get("overrun_amount", 0.0)
t_util = tracker.get("utilization_pct")
t_prog = tracker.get("progress_pct", 0.0)
t_month = tracker.get("target_month", "")

st.caption(
    f"🎯 **1-to-1 Monthly Budget Context:** Evaluates calendar month **{t_month or 'active month'}** consumption "
    f"({inr(t_cons)}) against your target monthly limit ({inr(t_budget) if t_budget else 'Not Set'}). "
    "Multi-month statement totals are isolated so they are not directly compared against a single month's budget."
)

col_bt1, col_bt2, col_bt3, col_bt4 = st.columns(4)
col_bt1.metric("Target Monthly Budget", inr(t_budget) if t_budget else "Not set")
col_bt2.metric(f"Actual Consumption ({t_month or 'Period'})", inr(t_cons))

if t_budget is not None and t_rem is not None and t_rem >= 0:
    col_bt3.metric("Remaining Budget", inr(t_rem))
elif t_budget is not None and t_over > 0:
    col_bt3.metric("Budget Overrun", inr(t_over), delta=f"-{inr(t_over)}", delta_color="inverse")
else:
    col_bt3.metric("Remaining Budget", "n/a")

col_bt4.metric("Budget Utilization", f"{t_util:.1f}%" if t_util is not None else "n/a")

# Visual progress bar
st.progress(float(t_prog or 0.0))

if t_status == "within_budget":
    st.success(f"🟢 **Within Budget:** {tracker.get('status_message')}")
elif t_status == "approaching_limit":
    st.warning(f"🟡 **Approaching Limit (≥80%):** {tracker.get('status_message')}")
elif t_status == "budget_exceeded":
    st.error(f"🔴 **Budget Exceeded (≥100%):** {tracker.get('status_message')}")
else:
    st.info(f"ℹ️ **Budget Status:** {tracker.get('status_message')}")

st.caption(
    f"Basis of evaluation: **{tracker.get('evaluation_context', '')}**. "
    "Multi-month selections isolate the latest active month to ensure valid 1-to-1 comparison against a monthly budget."
)

cat_util = summary.get("category_budget_utilization") or {}
if cat_util:
    with st.expander("🎯 Category-Wise Budget Performance", expanded=True):
        st.caption("Tracking actual spending against your configured category budget allocations:")
        for c_name, c_data in sorted(cat_util.items()):
            cu_col1, cu_col2, cu_col3, cu_col4 = st.columns([1.5, 1, 1, 1.5])
            cu_col1.write(f"**{c_name}**")
            cu_col2.write(f"Budget: {inr(c_data['budget'])}")
            cu_col3.write(f"Spent: {inr(c_data['spent'])}")
            prog = min(1.0, max(0.0, c_data['spent'] / c_data['budget'])) if c_data['budget'] > 0 else 0.0
            u_pct = c_data['utilization_pct']
            status_text = f"🚨 {u_pct}% (Over by {inr(c_data['spent'] - c_data['budget'])})" if c_data['is_over'] else f"✅ {u_pct}% ({inr(c_data['remaining'])} left)"
            cu_col4.write(status_text)
            st.progress(prog)

# ---------------------------------------------------------------------------
# 7. Next-Month Expense Prediction & Forecast Warning
# ---------------------------------------------------------------------------
st.markdown("---")
st.markdown("### 🔮 Next-Month Expense Prediction & Forecast Warning")

active_ctx = st.session_state.get("active_statement_context")
predict_kwargs: dict[str, Any] = {"statement_scoped": True}

if (
    isinstance(active_ctx, dict)
    and active_ctx.get("mode") == "preview"
    and active_ctx.get("transactions")
):
    predict_kwargs["transactions"] = active_ctx["transactions"]
    predict_kwargs["provider"] = active_ctx.get("provider")
    predict_kwargs["statement_name"] = active_ctx.get("filename")
    st.info(
        f"📑 **Statement Preview Forecast Active:** Currently analyzing uncommitted upload "
        f"**{active_ctx.get('filename')}** ({active_ctx.get('provider', '').replace('_', ' ').title()}). "
        f"Forecasting is strictly scoped to the {len(active_ctx['transactions'])} extracted transactions from this file."
    )
elif selected_import_id:
    predict_kwargs["import_id"] = selected_import_id
    predict_kwargs["provider"] = selected_import_provider
    if selected_month:
        predict_kwargs["target_month"] = selected_month
    st.info(
        f"📑 **Statement-Scoped Forecast Active:** Scoped strictly to statement upload **#{selected_import_id}** "
        f"({selected_import_provider.replace('_', ' ').title() if selected_import_provider else 'Statement'}). Older history and other providers excluded."
    )
elif provider_filter_code or selected_month or selected_period in {"1m", "3m", "6m"}:
    predict_kwargs["provider"] = provider_filter_code
    predict_kwargs["start_date"] = start_date_filter
    predict_kwargs["end_date"] = end_date_filter
    if selected_month:
        predict_kwargs["target_month"] = selected_month
    st.info(
        f"🎯 **Statement-Scoped Forecast Active:** Scoped strictly to **{selected_provider_label}** "
        f"for **{summary.get('period_label', 'selected period')}**. Older database history and other providers excluded."
    )
else:
    predict_kwargs["statement_scoped"] = False

pred = None
pred_impact = {}

if month_count < 1 and not predict_kwargs.get("transactions"):
    st.info(
        "ℹ️ No recorded transactions found in database. "
        "Import a statement (PDF/CSV) or record manual transactions to generate spending forecasts."
    )
else:
    try:
        pred = api_client.predict(token, income, budget, **predict_kwargs)
        pred_impact = pred.get("predicted_budget_impact") or {}
        is_prov = pred.get("is_provisional", False)

        if pred.get("scope_label"):
            st.success(f"🎯 **Forecast Scope:** {pred['scope_label']}")

        if pred.get("forecast_type_label"):
            if pred.get("is_historical_forecast"):
                st.info(
                    f"📅 **{pred.get('forecast_type_label')}:** This projection is an out-of-sample historical forecast "
                    f"evaluating month {pred.get('predicted_for_month')} strictly within the selected statement scope. "
                    f"It represents chronological statement backcasting, not the upcoming future calendar month relative to today ({pred.get('current_calendar_month')})."
                )
            elif pred.get("forecast_horizon") == "current_month_estimate":
                st.info(
                    f"📅 **{pred.get('forecast_type_label')}:** Estimating ongoing calendar month {pred.get('predicted_for_month')} "
                    f"from closed preceding statement month {pred.get('reference_month')}."
                )
            else:
                st.success(
                    f"📅 **{pred.get('forecast_type_label')}:** Projecting upcoming calendar month {pred.get('predicted_for_month')} "
                    f"from active statement history."
                )

        if is_prov:
            st.info(
                f"ℹ️ **Machine Learning Unavailable — Insufficient Statement History:** Personalized Machine Learning "
                f"forecasting requires at least 2 distinct calendar months of transactions (currently 1 month available: {pred.get('statement_period', '')}). "
                f"The figure of **{inr(pred.get('actual_consumption', pred.get('predicted_expense')))}** is your **observed eligible consumption** "
                f"displayed as an unpredicted baseline for reference only — this is not an ML model prediction."
            )
            st.caption(
                f"📊 **Context Boundary:** The metrics above in Section 5 reflect **actual persisted transactions** for {summary.get('period_label', 'selected period')}. "
                f"The figures below are a **provisional forward baseline for {pred.get('predicted_for_month', 'next month')}** "
                f"projected from the single available statement month."
            )

        col_p1, col_p2, col_p3, col_p4 = st.columns(4)
        display_exp = pred.get("recommended_expense") if pred.get("recommended_expense") is not None else pred.get("predicted_expense")
        col_p1.metric(
            f"Forecast for {pred.get('predicted_for_month')}",
            inr(display_exp),
            delta="ML Unavailable (Single-Month Baseline)" if is_prov else ("Baseline Fallback Applied" if pred.get("production_fallback_applied") else "ML Regression (RandomForestRegressor)"),
            delta_color="off" if is_prov else ("inverse" if pred.get("production_fallback_applied") else "normal"),
        )
        col_p2.metric("Configured Budget", inr(budget) if budget else "Not set")

        if pred_impact.get("is_over_budget"):
            col_p3.metric(
                "Predicted Overrun",
                inr(pred_impact.get("predicted_overrun", 0)),
                delta=f"-{inr(pred_impact.get('predicted_overrun', 0))}",
                delta_color="inverse",
            )
        elif budget and pred_impact.get("predicted_remaining") is not None:
            col_p3.metric(
                "Predicted Remaining",
                inr(pred_impact.get("predicted_remaining")),
                delta=f"+{inr(pred_impact.get('predicted_remaining'))}",
                delta_color="normal",
            )
        else:
            col_p3.metric("Predicted Difference", "n/a")

        p_util = pred_impact.get("predicted_utilization_pct")
        col_p4.metric("Predicted Utilization", f"{p_util:.1f}%" if p_util is not None else "n/a")

        if pred_impact.get("is_over_budget") and pred_impact.get("warning_message"):
            st.error(f"⚠️ {pred_impact['warning_message']}")
        elif budget and pred_impact.get("status_message"):
            st.success(f"✅ {pred_impact['status_message']}")

        stmt_name_disp = f" | Statement: **{pred.get('statement_name')}**" if pred.get('statement_name') else ""
        prov_name_disp = f" ({pred.get('source_provider')})" if pred.get('source_provider') else ""
        source_breakdown = (
            f" | Feature Sources: **{pred.get('reference_month')}** & **{pred.get('prior_month')}**"
            if pred.get("prior_month")
            else f" | Feature Source: **{pred.get('reference_month')}**"
        )
        st.caption(
            f"Forecasting Method: **{pred.get('forecasting_method', pred.get('model_type'))}**{prov_name_disp}{stmt_name_disp} "
            f"(transfers and non-consumption debits excluded). "
            f"Forecast Source Month: **{pred.get('reference_month')}** ({pred.get('statement_period', '')}){source_breakdown} | "
            f"Forecast Target Month: **{pred.get('predicted_for_month')}**."
        )

        latest_cons = pred.get("baseline_latest_consumption", pred.get("baseline_latest_month_expense"))
        latest_tot = pred.get("baseline_latest_total_debit")
        prev_cons = pred.get("baseline_prev_consumption", pred.get("baseline_prev_month_expense"))
        prev_tot = pred.get("baseline_prev_total_debit")
        hist_cons = pred.get("baseline_historical_avg_consumption")
        hist_tot = pred.get("baseline_historical_avg_debit")
        base_bk = pred.get("baseline_breakdown") or {}

        if pred.get("feature_source_summary") and not is_prov:
            st.info(f"📊 **Feature Source Provenance:** {pred['feature_source_summary']}")

        # -------------------------------------------------------------
        # Multi-Tier Expense Forecast Breakdown
        # -------------------------------------------------------------
        st.markdown("#### 🏛️ Multi-Tier Expense Forecast & Validation Architecture")

        # Tier 1: Historical Observed Spending
        st.markdown("##### 1️⃣ Tier 1: Historical Observed Spending (Actual Statement Records)")
        t1_col1, t1_col2, t1_col3 = st.columns(3)
        t1_col1.metric(f"Observed Month ({pred.get('reference_month')}) Consumption", inr(latest_cons))
        if latest_tot is not None:
            t1_col1.caption(f"Total debits including transfers: {inr(latest_tot)}")

        prior_m_label = f"Prior Month ({pred['prior_month']}) Consumption" if pred.get("prior_month") else "Prior Month Consumption"
        t1_col2.metric(prior_m_label, inr(prev_cons) if prev_cons is not None else "Awaiting Month 2")
        if prev_tot is not None:
            t1_col2.caption(f"Total debits including transfers: {inr(prev_tot)}")
        elif is_prov:
            t1_col2.caption("Will populate once Month 2 statement is imported")

        t1_col3.metric("Statement Period Average", inr(hist_cons))
        if hist_tot is not None:
            t1_col3.caption(f"Statement total debits avg: {inr(hist_tot)}")

        # Tier 2: Statistical Baseline Benchmark
        st.markdown("##### 2️⃣ Tier 2: Statistical Baseline Benchmark (Empirical Baseline Models)")
        t2_col1, t2_col2, t2_col3 = st.columns(3)
        t2_col1.metric("Persistence Benchmark", inr(base_bk.get("persistence_baseline", latest_cons)), delta="Last Observed Rate", delta_color="off")
        t2_col2.metric("Statement Average Benchmark", inr(base_bk.get("statement_average_spending", hist_cons)), delta="Mean Over Statement", delta_color="off")
        days_span = base_bk.get("days_recorded")
        t2_col3.metric("Observation Period Window", f"{days_span} Days" if days_span else "Full Month", delta="Recorded Span", delta_color="off")

        if base_bk.get("partial_month_notice"):
            st.warning(f"⚠️ **Partial Recording Period Advisory:** {base_bk['partial_month_notice']}")

        # Tier 3: Model Forecast vs Recommended Budget Planning Value
        st.markdown("##### 3️⃣ Tier 3: Model Forecast vs Recommended Budget Planning Value")
        t3_col1, t3_col2, t3_col3 = st.columns(3)
        if pred.get("production_fallback_applied"):
            t3_col1.metric("Recommended Planning Value", inr(pred.get("recommended_expense")), delta="Baseline Persistence Applied", delta_color="normal")
            t3_col2.metric("Raw Tree Prediction", inr(pred.get("raw_ml_prediction")), delta=f"Divergent (+{pred.get('divergence_pct', 0)}%)", delta_color="inverse")
            t3_col3.metric("Empirical Validation Decision", "Fallback Preferred", delta="Baseline Outperforms ML", delta_color="off")
            st.warning(
                f"⚠️ **ML Divergence Advisory & Production Fallback Active:** "
                f"Raw Random Forest tree projection ({inr(pred.get('raw_ml_prediction'))}) diverges by {pred.get('divergence_pct', 0)}% "
                f"from observed reference month consumption ({inr(latest_cons)}). "
                f"{pred.get('fallback_reason')}"
            )
        elif is_prov:
            t3_col1.metric("Recommended Planning Value", inr(display_exp), delta="Provisional Baseline", delta_color="off")
            t3_col2.metric("Raw Tree Prediction", "N/A (1 Month)", delta="ML Unavailable", delta_color="off")
            t3_col3.metric("Empirical Validation Decision", "Provisional Reference", delta="Awaiting Month 2", delta_color="off")
        else:
            t3_col1.metric("Recommended Planning Value", inr(display_exp), delta="ML Model In-Line", delta_color="normal")
            t3_col2.metric("Raw Tree Prediction", inr(pred.get("raw_ml_prediction")), delta="Tree Regressor", delta_color="normal")
            t3_col3.metric("Empirical Validation Decision", "Experimental (N=7)", delta="Under-sample Warning", delta_color="off")

        m_info = pred.get("model_training_info")
        if m_info and not is_prov:
            with st.expander("ℹ️ Machine Learning Model & Training Validation Details", expanded=False):
                t1, t2, t3 = st.columns(3)
                t1.metric("Model Architecture", m_info.get("model_name", "RandomForestRegressor"))
                t2.metric("Engineered Features", f"{m_info.get('feature_count', 11)} Features")
                t3.metric("Training Samples", f"{m_info.get('training_samples', 'n/a')} Monthly Pairs")
                st.caption(
                    f"**Training Period:** {m_info.get('training_period', 'Database history')} | "
                    f"**Validation Status:** {m_info.get('validation_status', 'Evaluated')} | "
                    f"**Model MAE:** ₹{m_info.get('walk_forward_model_mae', 0):,.2f} vs **Baseline MAE:** ₹{m_info.get('walk_forward_median_mae', 0):,.2f}"
                )
                st.caption(
                    "💡 **Training vs Prediction Isolation:** The Random Forest model was trained on historical SQLite "
                    "monthly pairs (2025-10 to 2026-09). The features for *this* prediction are supplied strictly by the "
                    "transactions extracted from your selected statement upload, preventing data leakage across providers."
                )

        if pred.get("limitations"):
            st.caption(f"ℹ️ **Limitations:** {pred.get('limitations')}")

        for warn in pred.get("warnings") or []:
            if warn != pred_impact.get("warning_message"):
                st.warning(warn)
    except api_client.ApiError as exc:
        st.warning(f"Prediction engine note: {exc}")

# ---------------------------------------------------------------------------
# 8. Predictive Budget Risk Assessment
# ---------------------------------------------------------------------------
st.markdown("---")
st.markdown("### 🛡️ Predictive Budget Risk Assessment")

if month_count >= 1 and 'pred_impact' in locals() and pred_impact:
    is_prov_pred = pred.get("is_provisional", False) if isinstance(pred, dict) else False
    if is_prov_pred:
        risk_level = "Baseline Reference (ML Unavailable)"
        risk_badge = "⚪ ML Unavailable"
        risk_reason = (
            "Predictive ML risk assessment requires at least 2 distinct calendar months of statement history. "
            "Displaying single-month observed baseline comparison against your budget limit."
        )
    else:
        risk_level = pred_impact.get("risk_level", "Provisional")
        risk_badge = pred_impact.get("risk_badge", "⚪ Provisional")
        risk_reason = pred_impact.get("risk_reason", "")
    exp_gap = pred_impact.get("expected_budget_gap", 0.0)
    risk_method = pred_impact.get("risk_methodology", "")

    r1, r2, r3 = st.columns([1.5, 1.5, 2])
    r1.metric("Predicted Spending Risk", risk_level, delta=risk_badge, delta_color="off")
    r2.metric(
        "Expected Budget Gap",
        inr(exp_gap),
        delta=f"-{inr(exp_gap)}" if exp_gap > 0 else "Balanced",
        delta_color="inverse" if exp_gap > 0 else "normal",
    )
    r3.metric(
        "Predicted Budget Utilization",
        f"{pred_impact.get('predicted_utilization_pct', 0):.1f}%"
        if pred_impact.get("predicted_utilization_pct") is not None
        else "n/a",
    )

    if pred_impact.get("is_over_budget"):
        st.error(f"🚨 **High Risk Alert:** {risk_reason}")
    elif risk_level == "Medium Risk":
        st.warning(f"⚠️ **Medium Risk Warning:** {risk_reason}")
    elif risk_level == "Low Risk":
        st.success(f"✅ **Low Risk Confirmation:** {risk_reason}")
    else:
        st.info(f"ℹ️ **Assessment:** {risk_reason}")

    st.caption(f"**Risk Methodology:** {risk_method}")
else:
    st.info("ℹ️ Predictive risk assessment requires at least 1 month of transactions and a configured monthly budget.")

# ---------------------------------------------------------------------------
# 9. Consumption Analytics & Category Breakdown
# ---------------------------------------------------------------------------
st.markdown("---")
st.markdown("### 📊 Consumption Analytics & Category Breakdown")
c1, c2, c3 = st.columns(3)
with c1:
    chart_donut(summary.get("category_totals", {}))
with c2:
    chart_bar(summary.get("category_totals", {}))
with c3:
    chart_monthly(summary.get("monthly_trend", {}))

# ---------------------------------------------------------------------------
# 10. Category Insights & Actionable Spending Guidance
# ---------------------------------------------------------------------------
st.markdown("---")
st.markdown("### 💡 Category Insights & Actionable Spending Guidance")
cat_insights = summary.get("category_insights") or {}
guidance = summary.get("spending_guidance") or {}

ci1, ci2 = st.columns(2)
with ci1:
    h_cat = cat_insights.get("highest_category") or "None"
    h_amt = cat_insights.get("highest_amount", 0)
    h_pct = cat_insights.get("highest_pct", 0)
    st.info(f"🏆 **Highest Spending Category:** **{h_cat}** ({inr(h_amt)}, {h_pct}% of consumption)")

with ci2:
    hd_cat = cat_insights.get("highest_discretionary_category") or "None"
    hd_amt = cat_insights.get("highest_discretionary_amount", 0)
    st.info(f"🛍️ **Top Discretionary Category:** **{hd_cat}** ({inr(hd_amt)})")

cat_rows = cat_insights.get("categories") or []
if cat_rows:
    table_data = []
    comp_m = cat_insights.get("comparison_month")
    for cr in cat_rows:
        row_dict = {
            "Category": cr["category"],
            "Amount": inr(cr["amount"]),
            "Share (%)": f"{cr['pct_of_consumption']}%",
            "Classification": "Discretionary" if cr["is_discretionary"] else "Essential",
        }
        if comp_m and cr.get("prev_amount") is not None:
            row_dict[f"Prior ({comp_m})"] = inr(cr["prev_amount"])
            chg = cr.get("mom_change", 0)
            row_dict["MoM Change"] = f"{'+' if chg > 0 else ''}{inr(chg)}"
            row_dict["Trend"] = "📈 Increased" if chg > 0 else ("📉 Decreased" if chg < 0 else "— Steady")
        table_data.append(row_dict)
    st.dataframe(pd.DataFrame(table_data), use_container_width=True)

st.markdown("#### 💡 Actionable Spending Guidance & Budget Optimization")

tab_curr_guidance, tab_fore_guidance = st.tabs([
    "📅 View A: Current-Month Guidance",
    "🔮 View B: Next-Month Forecast Optimization",
])

with tab_curr_guidance:
    t_budget_current = tracker.get("monthly_budget")
    st.caption(
        f"Evaluates actual consumption for **{tracker.get('target_month') or 'selected month'}** "
        f"against your monthly budget limit of **{inr(t_budget_current) if t_budget_current else 'Not Set'}**."
    )
    req_red = guidance.get("required_reduction", guidance.get("amount_to_reduce", 0.0))
    pot_sav = guidance.get("combined_potential_savings", 0.0)
    rem_gap = guidance.get("remaining_gap", 0.0)
    cov_pct = guidance.get("savings_coverage_pct")
    cov_label = guidance.get("savings_coverage_label")

    if t_budget_current is None:
        cov_display = "Not applicable"
        cov_delta = "Budget Not Set"
        cov_delta_color = "off"
    elif req_red == 0:
        cov_display = "Not applicable"
        cov_delta = guidance.get("reduction_status") or "No reduction required — within budget"
        cov_delta_color = "normal"
    elif cov_pct is not None:
        cov_display = f"{cov_pct:.1f}%"
        cov_delta = "Fully covered" if rem_gap == 0 else f"{cov_pct:.1f}% coverage"
        cov_delta_color = "normal" if rem_gap == 0 else "off"
    else:
        cov_display = cov_label or "Not applicable"
        cov_delta = None
        cov_delta_color = "off"

    g_col1, g_col2, g_col3, g_col4 = st.columns(4)
    g_col1.metric(
        "Required Spending Reduction",
        inr(req_red) if t_budget_current is not None else "n/a",
        delta="Within Budget" if (t_budget_current and req_red == 0) else (f"-{inr(req_red)}" if req_red > 0 else None),
        delta_color="normal" if req_red == 0 else "inverse",
        help="Amount current consumption spending exceeds the monthly budget.",
    )
    g_col2.metric(
        "Combined Potential Savings",
        inr(pot_sav) if t_budget_current is not None else "n/a",
        delta="No trims needed" if (t_budget_current and req_red == 0) else (f"+{inr(pot_sav)}" if pot_sav > 0 else None),
        delta_color="normal" if req_red == 0 else "off",
        help="Sum of suggested trims from discretionary categories in current period.",
    )
    g_col3.metric(
        "Remaining Budget Gap",
        inr(rem_gap) if t_budget_current is not None else "n/a",
        delta="Target Met" if (t_budget_current and rem_gap == 0) else (f"-{inr(rem_gap)}" if rem_gap > 0 else None),
        delta_color="normal" if rem_gap == 0 else "inverse",
        help="Remaining gap after potential discretionary savings.",
    )
    g_col4.metric(
        "Savings Coverage",
        cov_display,
        delta=cov_delta,
        delta_color=cov_delta_color,
        help="Percentage of required reduction covered by discretionary category optimizations.",
    )

    for sug in guidance.get("suggestions", []):
        st.markdown(f"- {sug}")

    red_targets = guidance.get("reduction_targets") or []
    if red_targets:
        st.markdown("##### Current Discretionary Optimization Targets")
        red_df = pd.DataFrame(
            [
                {
                    "Category": rt["category"],
                    "Current Spending": inr(rt["current_spend"]),
                    "Suggested Trim": f"{rt['reduction_pct']}%",
                    "Target Savings": inr(rt["target_reduction"]),
                    "Projected Spending": inr(rt["projected_spend"]),
                    "Rationale": rt["rationale"],
                }
                for rt in red_targets
            ]
        )
        st.table(red_df)
    st.caption(guidance.get("disclaimer", ""))

with tab_fore_guidance:
    fore_guidance = pred.get("forecast_guidance") if isinstance(pred, dict) else {}
    target_fore_month = pred.get("predicted_for_month") if isinstance(pred, dict) else "Next Month"
    t_budget_fore = pred.get("monthly_budget") if isinstance(pred, dict) else None
    st.caption(
        f"Specifically addresses the upcoming forecast gap for **{target_fore_month}** "
        f"by identifying discretionary spending categories that can be trimmed before the month begins."
    )

    f_gap = fore_guidance.get("target_gap", 0.0)
    f_sav = fore_guidance.get("combined_potential_savings", 0.0)
    f_rem = fore_guidance.get("remaining_gap", 0.0)
    f_cov = fore_guidance.get("savings_coverage_pct")
    f_cov_label = fore_guidance.get("savings_coverage_label")

    if t_budget_fore is None:
        f_cov_display = "Not applicable"
        f_cov_delta = "Budget Not Set"
        f_cov_delta_color = "off"
    elif f_gap == 0:
        f_cov_display = "Not applicable"
        f_cov_delta = fore_guidance.get("reduction_status") or "No reduction required — within budget"
        f_cov_delta_color = "normal"
    elif f_cov is not None:
        f_cov_display = f"{f_cov:.1f}%"
        f_cov_delta = "Fully covered" if f_rem == 0 else f"{f_cov:.1f}% coverage"
        f_cov_delta_color = "normal" if f_rem == 0 else "off"
    else:
        f_cov_display = f_cov_label or "Not applicable"
        f_cov_delta = None
        f_cov_delta_color = "off"

    fg_col1, fg_col2, fg_col3, fg_col4 = st.columns(4)
    fg_col1.metric(
        "Forecast Budget Gap",
        inr(f_gap) if t_budget_fore is not None else "n/a",
        delta="Balanced" if (t_budget_fore and f_gap == 0) else (f"-{inr(f_gap)}" if f_gap > 0 else None),
        delta_color="normal" if f_gap == 0 else "inverse",
        help="Expected spending above your monthly budget for the upcoming month.",
    )
    fg_col2.metric(
        "Combined Potential Savings",
        inr(f_sav) if t_budget_fore is not None else "n/a",
        delta="No trims needed" if (t_budget_fore and f_gap == 0) else (f"+{inr(f_sav)}" if f_sav > 0 else None),
        delta_color="normal" if f_gap == 0 else "off",
        help="Projected savings from discretionary trims on non-essential categories.",
    )
    fg_col3.metric(
        "Remaining Uncovered Gap",
        inr(f_rem) if t_budget_fore is not None else "n/a",
        delta="Closed" if (t_budget_fore and f_rem == 0) else (f"-{inr(f_rem)}" if f_rem > 0 else None),
        delta_color="normal" if f_rem == 0 else "inverse",
        help="Portion of the forecast budget gap remaining after discretionary trims.",
    )
    fg_col4.metric(
        "Gap Coverage",
        f_cov_display,
        delta=f_cov_delta,
        delta_color=f_cov_delta_color,
        help="Percentage of the forecast gap resolved by proposed discretionary category optimizations.",
    )

    for sug in fore_guidance.get("suggestions", []):
        st.markdown(f"- {sug}")

    f_targets = fore_guidance.get("reduction_targets") or []
    if f_targets:
        st.markdown(f"##### Proposed Discretionary Trims for {target_fore_month}")
        fore_df = pd.DataFrame(
            [
                {
                    "Category": rt["category"],
                    "Reference Spending": inr(rt["current_spend"]),
                    "Proposed Trim": f"{rt['reduction_pct']}%",
                    "Target Savings": inr(rt["target_reduction"]),
                    "Projected Spending": inr(rt["projected_spend"]),
                    "Rationale": rt["rationale"],
                }
                for rt in f_targets
            ]
        )
        st.table(fore_df)
    st.caption(fore_guidance.get("disclaimer", "Illustrative recommendations only; essential living expenses are preserved."))

# ---------------------------------------------------------------------------
# 11. Transaction History, Search, Filters & Category Corrections
# ---------------------------------------------------------------------------
st.markdown("---")
st.markdown("### 🔍 Transaction History & Category Management")

col_sync, col_search = st.columns([1, 2])
with col_sync:
    if st.button("🔄 Re-apply Categorization Rules"):
        try:
            res = api_client.recategorize_transactions(token)
            st.success(f"Recategorization complete: {res.get('updated', 0)} of {res.get('total', 0)} transactions updated.")
            st.rerun()
        except api_client.ApiError as exc:
            st.error(str(exc))

with col_search:
    search_text = st.text_input("Search transactions (merchant, UPI ref, notes)", value="", key="txn_search")

col_f1, col_f2, col_f3 = st.columns(3)
with col_f1:
    filter_category = st.selectbox("Filter Category", ["All categories"] + sorted(list(set(MANUAL_ENTRY_CATEGORIES))), key="txn_cat_filter")
with col_f2:
    filter_direction = st.selectbox("Filter Direction", ["All directions", "debit", "credit"], key="txn_dir_filter")
with col_f3:
    prov_filter_opts = ["All providers", "google_pay", "phonepe", "csv", "manual"]
    default_p_idx = 0
    if provider_filter_code and provider_filter_code in prov_filter_opts:
        default_p_idx = prov_filter_opts.index(provider_filter_code)
    filter_provider = st.selectbox(
        "Filter Provider",
        prov_filter_opts,
        index=default_p_idx,
        key=f"txn_prov_filter_{provider_filter_code}",
    )

list_kwargs = {}
if start_date_filter:
    list_kwargs["start_date"] = start_date_filter
if end_date_filter:
    list_kwargs["end_date"] = end_date_filter
if selected_import_id:
    list_kwargs["import_id"] = selected_import_id

if filter_category != "All categories":
    list_kwargs["category"] = filter_category
if filter_direction != "All directions":
    list_kwargs["direction"] = filter_direction
if filter_provider != "All providers":
    list_kwargs["provider"] = filter_provider
elif provider_filter_code:
    list_kwargs["provider"] = provider_filter_code
if search_text.strip():
    list_kwargs["search"] = search_text.strip()

try:
    txns = api_client.list_transactions(token, **list_kwargs)
except api_client.ApiError as exc:
    st.error(str(exc))
    txns = []

if not txns:
    st.info("No transactions found matching the selected period and filters.")
else:
    df_txns = pd.DataFrame(txns)
    st.dataframe(df_txns, use_container_width=True)

    st.markdown("#### ✏️ Correct or Reclassify a Transaction Category")
    st.caption("Corrections are permanently stored in SQLite and automatically applied to all future imports from this merchant.")

    txn_options = {
        f"ID {row['id']} | {row['txn_date']} | {row['merchant']} | ₹{row['amount']} | {row['category']}": row
        for row in txns
    }
    choice = st.selectbox("Select Transaction to Modify", list(txn_options.keys()))
    row = txn_options[choice]
    cats = list(MANUAL_ENTRY_CATEGORIES)
    current = row.get("category")
    idx = cats.index(current) if current in cats else 0
    new_cat = st.selectbox("Assign New Category", cats, index=idx)

    col_corr1, col_corr2 = st.columns(2)
    with col_corr1:
        if st.button("Save Category Correction", type="primary"):
            api_client.update_category(token, int(row["id"]), str(row["merchant"]), new_cat)
            st.success(f"Updated '{row['merchant']}' to '{new_cat}' and updated matching records.")
            st.rerun()

    with col_corr2:
        del_id = st.number_input("Transaction ID to Delete", min_value=1, step=1, value=int(row["id"]))
        confirm_del = st.checkbox(f"Confirm permanent deletion of Transaction #{del_id}", key=f"confirm_del_{row['id']}")
        if st.button("Delete Transaction"):
            if not confirm_del:
                st.warning("Please check the confirmation box before deleting.")
            else:
                try:
                    api_client.delete_transaction(token, int(del_id))
                    st.success(f"Deleted transaction #{del_id} and refreshed dashboard.")
                    st.rerun()
                except api_client.ApiError as exc:
                    st.error(str(exc))
