"""
Luxury Store CO2 Reduction Dashboard — First Draft
Baseline 2021 · Trajectory through 2035 · Long-term target 2040
ALL FIGURES ARE TIER 3 MODELED ESTIMATES FROM PUBLIC BENCHMARKS.
"""
import copy
import streamlit as st
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
from utils import constants as C
from utils import calc
from utils import drilldown as DD

st.set_page_config(
    page_title="Luxury Store CO₂ Reduction Dashboard",
    layout="wide", initial_sidebar_state="expanded",
)

P = {
    "ink": "#1F1F1F", "gold": "#B08D57", "bronze": "#8A7044",
    "sage": "#3D5A4A", "green": "#2E4A3A", "grey": "#8A8A8A",
    "oxblood": "#6B2C2C", "grid": "#E8E5E0",
}
CHART_COLORS = [
    "#3D5A4A", "#B08D57", "#6B2C2C", "#8A7044", "#A67C3D",
    "#7A8B6F", "#5A4A3A", "#C7B59A", "#4A6B5A", "#A5504F",
]
CHART_HEIGHT = 480
CHART_MARGIN = dict(t=40, b=40, l=10, r=10)

st.markdown(
    """
    <style>
    html, body, [class*="css"] { font-family: "Helvetica Neue", Helvetica, Arial, sans-serif; }
    h1, h2, h3, h4 { font-weight: 400; letter-spacing: 0.01em; color: #1F1F1F; }
    [data-testid="stMetricValue"] { font-size: 1.35rem !important; font-weight: 500 !important; }
    [data-testid="stMetricLabel"] {
        font-size: 0.72rem !important; color: #6B6B6B !important;
        text-transform: uppercase; letter-spacing: 0.05em;
    }
    [data-testid="stMetricDelta"] { font-size: 0.8rem !important; }
    .exec-summary, .exec-summary * {
        color: #1F1F1F !important; font-size: 0.86rem; line-height: 1.6;
    }
    .exec-summary b { font-weight: 600; }
    .exec-summary .cum-avoided { color: #1F5673 !important; font-weight: 700; }
    .vc-stage {
        border: 1px solid #E8E5E0; padding: 14px;
        background: #FAF8F4; border-left: 4px solid #3D5A4A; height: 100%;
    }
    .vc-stage .title { font-size: 0.95rem; font-weight: 600; color: #1F1F1F; margin-bottom: 6px; }
    .vc-stage .desc { font-size: 0.78rem; color: #5A4A3A; margin-bottom: 8px; }
    .vc-stage .metric { font-size: 1.05rem; color: #1F1F1F; font-weight: 600; }
    .vc-stage .sub { font-size: 0.72rem; color: #6B6B6B; }
    .vc-stage .driver { font-size: 0.72rem; color: #5A4A3A; margin-top: 8px; }
    .recon-ok { color: #2E4A3A; font-weight: 700; }
    .recon-bad { color: #6B2C2C; font-weight: 700; }
    </style>
    """,
    unsafe_allow_html=True,
)


# ============================================================
# Model overlay
# ============================================================
def _init_model():
    if "model" not in st.session_state:
        st.session_state.model = {
            "lca_stages": copy.deepcopy(C.LCA_STAGES),
            "stage_profile": copy.deepcopy(C.STAGE_REDUCTION_PROFILE),
            "country_weights": copy.deepcopy(C.COUNTRY_WEIGHTS),
            "action_plans": copy.deepcopy(C.ACTION_PLANS),
            "scenario_multipliers": copy.deepcopy(C.SCENARIOS),
        }

_init_model()
M = st.session_state.model


def _rebuild_derived():
    lca = M["lca_stages"]
    prof = M["stage_profile"]
    plan = {}
    for y in range(C.BASELINE_YEAR, C.TARGET_YEAR + 1):
        remaining = 0.0
        for stage, baseline in lca.items():
            r = min(1.0, prof.get(stage, {}).get(y, 0.0))
            remaining += baseline * (1 - r)
        plan[y] = remaining
    C.PLAN_TRAJECTORY = plan
    out = {d: {} for d in C.DRIVER_TO_STAGE}
    for y in range(C.BASELINE_YEAR + 1, C.TARGET_YEAR + 1):
        for stage, baseline in lca.items():
            r_y = min(1.0, prof.get(stage, {}).get(y, 0.0))
            r_prev = min(1.0, prof.get(stage, {}).get(y - 1, 0.0))
            inc = baseline * (r_y - r_prev)
            if inc <= 0:
                continue
            for drv, share in C.STAGE_DRIVER_MAP.get(stage, {}).items():
                out[drv][y] = out[drv].get(y, 0.0) + inc * share
    C.INITIATIVES = out


def _scenario_multiplier(scenario_name):
    return M["scenario_multipliers"].get(scenario_name, 1.0)


def _scaled_stage_profile(mult):
    return {
        stage: {y: min(1.0, r * mult) for y, r in prof.items()}
        for stage, prof in M["stage_profile"].items()
    }


def _plan_for(scenario_name):
    mult = _scenario_multiplier(scenario_name)
    profile = _scaled_stage_profile(mult)
    plan = {}
    for y in range(C.BASELINE_YEAR, C.TARGET_YEAR + 1):
        remaining = 0.0
        for stage, baseline in M["lca_stages"].items():
            r = profile.get(stage, {}).get(y, 0.0)
            remaining += baseline * (1 - r)
        plan[y] = remaining
    return plan


def _driver_annual_for_scenario(scenario_name, countries):
    """Return {driver: {year: absolute avoided in that year}}.

    Avoided in year y = Σ over stages of (stage_baseline × r_y × driver_share × country_factor).
    This is the cumulative-relative-to-baseline view, NOT year-over-year increments.
    """
    mult = _scenario_multiplier(scenario_name)
    profile = _scaled_stage_profile(mult)
    out = {d: {} for d in C.DRIVER_TO_STAGE}
    for y in range(C.BASELINE_YEAR + 1, C.TARGET_YEAR + 1):
        for stage, baseline in M["lca_stages"].items():
            r_y = profile.get(stage, {}).get(y, 0.0)
            if r_y <= 0:
                continue
            for drv, share in C.STAGE_DRIVER_MAP.get(stage, {}).items():
                cf = calc.country_factor(drv, countries)
                out[drv][y] = out[drv].get(y, 0.0) + baseline * r_y * share * cf
    return out


def _yearly_totals(scenario_name, countries):
    """Return {year: total avoided that year} across all drivers."""
    annual = _driver_annual_for_scenario(scenario_name, countries)
    years = sorted({y for drv in annual for y in annual[drv]})
    return {y: sum(annual[d].get(y, 0.0) for d in annual) for y in years}


def _driver_cumulative_for_scenario(scenario_name, countries):
    """Cumulative avoided per driver — sum of yearly avoided amounts."""
    annual = _driver_annual_for_scenario(scenario_name, countries)
    return {d: sum(annual[d].values()) for d in annual}


def _cumulative_avoided(scenario_name, countries):
    return sum(_driver_cumulative_for_scenario(scenario_name, countries).values())


def _terminal_avoided(scenario_name, countries):
    """Snapshot avoided in the target year only (baseline − 2035 emissions)."""
    plan = _plan_for(scenario_name)
    cov = calc.coverage_factor(countries)
    base = sum(M["lca_stages"].values()) * cov
    end = plan[C.TARGET_YEAR] * cov
    return base - end


# ============================================================
# Plotly helpers
# ============================================================
def _get_selection(key):
    state = st.session_state.get(key)
    if state and isinstance(state, dict):
        sel = state.get("selection", {})
        if hasattr(sel, "get"):
            return sel.get("points", []) or []
    return []


def _clicked_value(event, key, field="x"):
    pts = _get_selection(key)
    if not pts and event is not None:
        try:
            sel = event.get("selection", {}) if isinstance(event, dict) else event.selection
            pts = sel.get("points", []) if hasattr(sel, "get") else []
        except Exception:
            pts = []
    if not pts:
        return None
    p = pts[0]
    return p.get(field) or p.get("label")


def _clicked_pie_driver(event, key, c_df):
    pts = _get_selection(key)
    if not pts and event is not None:
        try:
            sel = event.get("selection", {}) if isinstance(event, dict) else event.selection
            pts = sel.get("points", []) if hasattr(sel, "get") else []
        except Exception:
            pts = []
    if not pts:
        return None
    p = pts[0]
    cd = p.get("customdata")
    if isinstance(cd, (list, tuple)) and cd:
        cd = cd[0]
    if cd in C.INITIATIVES:
        return cd
    lbl = p.get("label")
    if lbl in C.INITIATIVES:
        return lbl
    for idx_key in ("point_number", "point_index"):
        idx = p.get(idx_key)
        if isinstance(idx, int) and 0 <= idx < len(c_df):
            try:
                lbl2 = c_df.iloc[idx]["Driver"]
                if lbl2 in C.INITIATIVES:
                    return lbl2
            except Exception:
                pass
    return None


def _safe_plotly(fig, key, selection=True):
    try:
        if selection:
            return st.plotly_chart(
                fig, key=key, use_container_width=True,
                on_select="rerun", selection_mode="points",
            )
        st.plotly_chart(fig, key=key, use_container_width=True)
        return None
    except TypeError:
        st.plotly_chart(fig, key=key, use_container_width=True)
        return None


# ============================================================
# Static footprint
# ============================================================
area = calc.calc_floor_area()
elec = calc.calc_electricity_mwh()
scope2 = calc.calc_scope2_location()
scope1 = calc.calc_scope1_refrigerant()
fitout = calc.calc_fitout_annualized()
fitout_full = calc.calc_fitout_full_renovation()
seasonal = calc.calc_seasonal()
avoided = calc.calc_avoided_emissions()
waste = calc.calc_waste_category5()

df = pd.DataFrame({
    "Market": C.MARKETS,
    "Boutiques": [C.STORE_COUNTS[m] for m in C.MARKETS],
    "Floor area (m²)": [area[m] for m in C.MARKETS],
    "Electricity (MWh)": [elec[m] for m in C.MARKETS],
    "Scope 2 (tCO2e)": [scope2[m] for m in C.MARKETS],
    "Scope 1 refrigerant (tCO2e)": [scope1[m] for m in C.MARKETS],
    "Fit-out annualized (tCO2e)": [fitout[m] for m in C.MARKETS],
    "Seasonal/VM (tCO2e)": [seasonal[m] for m in C.MARKETS],
    "Category 5 waste (tCO2e)": [waste[m] for m in C.MARKETS],
    "Avoided emissions (tCO2e)": [avoided[m] for m in C.MARKETS],
})
df["Scope 1+2 total"] = df["Scope 2 (tCO2e)"] + df["Scope 1 refrigerant (tCO2e)"]


VALUE_CHAIN = [
    {"id": "design", "title": "Design & specification",
     "desc": "Concept, fixture specification, material selection, DfD decisions before procurement.",
     "lca_stages": ["Raw material extraction"]},
    {"id": "production", "title": "Materials & production",
     "desc": "Upstream manufacturing of fixtures, furniture, mannequins, packaging.",
     "lca_stages": ["Manufacturing / production"]},
    {"id": "logistics", "title": "Logistics & installation",
     "desc": "Inbound freight, installation, transfers, reverse logistics.",
     "lca_stages": ["Transport & distribution"]},
    {"id": "operations", "title": "Store operations",
     "desc": "Electricity, refrigerants, seasonal refreshes, maintenance, fit-out installation.",
     "lca_stages": ["Operations (energy & refrigerants)", "Seasonal / VM refresh",
                    "Maintenance & repair", "Store fit-out & construction"]},
    {"id": "eol", "title": "End of life",
     "desc": "Waste diversion, take-back, recycling, EoL of sold products and packaging.",
     "lca_stages": ["End of life (waste, take-back)"]},
]


CATEGORY_DRIVERS = {
    "Circular fit-out redesign": [
        "Circular fit-out redesign", "Modular & adaptable design", "Asset longevity & retention",
    ],
    "VM & seasonal reuse": ["VM & seasonal reuse"],
    "Energy & refrigerants": [
        "Renewable electricity transition", "Energy efficiency (LED/HVAC)", "Refrigerant management",
    ],
    "Waste & packaging": ["Waste diversion", "Packaging circularity"],
    "Logistics optimization": ["Logistics optimization"],
}

CATEGORY_OPPS = {
    "Circular fit-out redesign": {
        "Circular fit-out redesign": C.FITOUT_OPPORTUNITIES,
        "Modular & adaptable design": C.MODULAR_OPPORTUNITIES,
        "Asset longevity & retention": C.LONGEVITY_OPPORTUNITIES,
    },
    "VM & seasonal reuse": {"VM & seasonal reuse": C.SEASONAL_OPPORTUNITIES},
    "Energy & refrigerants": {
        "Renewable electricity transition": C.RENEWABLE_OPPORTUNITIES,
        "Energy efficiency (LED/HVAC)": C.ENERGY_EFFICIENCY_OPPORTUNITIES,
        "Refrigerant management": C.REFRIGERANT_OPPORTUNITIES,
    },
    "Waste & packaging": {
        "Waste diversion": C.WASTE_OPPORTUNITIES,
        "Packaging circularity": C.PACKAGING_OPPORTUNITIES,
    },
    "Logistics optimization": {"Logistics optimization": C.LOGISTICS_OPPORTUNITIES},
}

CATEGORY_COUNTRY_KEYS = {
    "Circular fit-out redesign": ("fitout_countries", "fitout_driver_pick"),
    "VM & seasonal reuse": ("vm_countries", None),
    "Energy & refrigerants": ("energy_countries", "energy_driver_pick"),
    "Waste & packaging": ("waste_countries", "waste_driver_pick"),
    "Logistics optimization": ("log_countries", None),
}


# ============================================================
# Gantt + opportunity rendering
# ============================================================
def _initiative_gantt_combined(opp_map, drivers_here, country_filter, key_suffix, scenario_name):
    mult = _scenario_multiplier(scenario_name)
    offsets = [C.COUNTRY_ROLLOUT_LAG.get(c, 0) for c in country_filter]
    chosen_offset = min(offsets) if offsets else 0
    offset_label = ", ".join(
        f"{c}: {C.COUNTRY_ROLLOUT_LAG.get(c, 0):+d}y" for c in country_filter
    )
    rows = []
    for drv in drivers_here:
        for name, impact, effort, status, start, end in opp_map[drv]:
            imp_sc = impact * mult
            start_c = max(C.BASELINE_YEAR, start + chosen_offset)
            end_c = min(C.TARGET_YEAR, end + chosen_offset)
            if end_c < start_c:
                end_c = start_c
            duration = end_c - start_c + 1
            annual = imp_sc / duration if duration else 0.0
            rows.append({
                "Driver": drv, "Initiative": name, "Status": status, "Effort": effort,
                "Start": start_c, "End": end_c, "Duration (yrs)": duration,
                "Total impact (tCO₂e)": imp_sc,
                "Annual impact (tCO₂e/yr)": annual,
            })
    gdf = pd.DataFrame(rows).sort_values(
        ["Driver", "Status", "Total impact (tCO₂e)"], ascending=[True, True, False]
    ).reset_index(drop=True)
    status_colors = {"Acted": P["green"], "In progress": P["gold"], "Opportunity": P["oxblood"]}
    fig = go.Figure()
    for _, row in gdf.iterrows():
        fig.add_trace(go.Bar(
            x=[row["Duration (yrs)"]], y=[f"{row['Driver']} · {row['Initiative']}"],
            base=[row["Start"] - C.BASELINE_YEAR], orientation="h",
            marker=dict(color=status_colors[row["Status"]],
                        line=dict(color="white", width=1)),
            text=f"{int(row['Start'])}–{int(row['End'])} · {row['Annual impact (tCO₂e/yr)']:.1f}/yr",
            textposition="inside", insidetextanchor="middle",
            textfont=dict(color="white", size=9),
            hovertemplate=(
                f"<b>{row['Driver']}</b><br>{row['Initiative']}<br>"
                f"Status: {row['Status']}<br>Effort: {row['Effort']}/5<br>"
                f"Active: {int(row['Start'])}–{int(row['End'])} ({int(row['Duration (yrs)'])} yrs)<br>"
                f"Total impact: {row['Total impact (tCO₂e)']:,.1f} tCO₂e<br>"
                f"Annual: {row['Annual impact (tCO₂e/yr)']:,.1f} tCO₂e/yr<extra></extra>"
            ),
            showlegend=False,
        ))
    fig.update_layout(
        height=max(340, 80 + 42 * len(gdf)), barmode="stack",
        xaxis=dict(
            title="Year", range=[0, C.TARGET_YEAR - C.BASELINE_YEAR],
            tickmode="array",
            tickvals=[i for i in range(0, C.TARGET_YEAR - C.BASELINE_YEAR + 1)],
            ticktext=[str(C.BASELINE_YEAR + i) for i in range(0, C.TARGET_YEAR - C.BASELINE_YEAR + 1)],
            gridcolor=P["grid"],
        ),
        yaxis=dict(title="", categoryorder="array",
                   categoryarray=list(reversed([f"{r['Driver']} · {r['Initiative']}" for _, r in gdf.iterrows()]))),
        plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
        margin=dict(t=20, b=40, l=10, r=10),
    )
    st.plotly_chart(fig, use_container_width=True, key=f"gantt_{key_suffix}")
    st.caption(
        f"Timing: {offset_label}. Impact scaled to scenario **{scenario_name}** (×{mult:.2f}). "
        f"Showing all {len(drivers_here)} drivers in this category."
    )
    st.dataframe(gdf.round(1), use_container_width=True, hide_index=True)


def render_opportunity_tab(opp_map, drivers_here, title, intro, country_filter, key_suffix, scenario_name):
    mult = _scenario_multiplier(scenario_name)
    is_all = len(drivers_here) > 1

    st.subheader(title)
    st.caption(intro)

    # ---- Full scope of items assessed ----
    st.markdown("#### Full scope of items assessed")
    scope_rows = []
    driver_totals = {}
    for drv in drivers_here:
        dd = DD.cumulative_drill_down(drv, country_filter)
        driver_total = dd["total"] * mult
        driver_totals[drv] = driver_total
        if drv in C.DRIVER_STRUCTURE:
            for area_name, data in C.DRIVER_STRUCTURE[drv]["areas"].items():
                for item, w in data["weights"].items():
                    scope_rows.append({
                        "Driver": drv if is_all else "",
                        "Area of activity": area_name, "Specific item": item,
                        "tCO₂e": round(driver_total * w, 1),
                    })
    scope_df = pd.DataFrame(scope_rows)
    category_total = sum(driver_totals.values())

    if not scope_df.empty:
        filter_cols = st.columns([2, 2, 2])
        with filter_cols[0]:
            if is_all:
                drv_filter = st.selectbox(
                    "Filter by driver",
                    ["All"] + drivers_here,
                    key=f"drv_filter_{key_suffix}",
                )
            else:
                drv_filter = "All"
        with filter_cols[1]:
            area_filter = st.selectbox(
                "Filter by area of activity",
                ["All"] + sorted(scope_df["Area of activity"].unique().tolist()),
                key=f"area_filter_{key_suffix}",
            )
        with filter_cols[2]:
            sort_by = st.selectbox(
                "Sort by",
                ["tCO₂e (desc)", "tCO₂e (asc)", "Area of activity (A→Z)", "Specific item (A→Z)"],
                key=f"sort_{key_suffix}",
            )
        filtered = scope_df.copy()
        if is_all and drv_filter != "All":
            filtered = filtered[filtered["Driver"] == drv_filter]
        if area_filter != "All":
            filtered = filtered[filtered["Area of activity"] == area_filter]
        sort_map = {
            "tCO₂e (desc)": ("tCO₂e", False),
            "tCO₂e (asc)": ("tCO₂e", True),
            "Area of activity (A→Z)": ("Area of activity", True),
            "Specific item (A→Z)": ("Specific item", True),
        }
        col, asc = sort_map[sort_by]
        filtered = filtered.sort_values(col, ascending=asc).reset_index(drop=True)
        view_total = filtered["tCO₂e"].sum()
        filtered["Share %"] = (filtered["tCO₂e"] / view_total * 100).round(1) if view_total else 0.0
        st.dataframe(filtered, use_container_width=True, hide_index=True)
        st.caption(
            f"View total: {view_total:,.1f} tCO₂e · Share % relative to this view · "
            f"Scenario {scenario_name} (×{mult:.2f})"
        )

        if is_all:
            sub_by_drv = scope_df.groupby("Driver", as_index=False)["tCO₂e"].sum()
            sub_by_drv["Share of category %"] = (
                sub_by_drv["tCO₂e"] / category_total * 100
            ).round(1) if category_total else 0.0
            sub_by_drv = sub_by_drv.sort_values("tCO₂e", ascending=False).reset_index(drop=True)
            st.markdown("**Subtotals by driver**")
            st.dataframe(sub_by_drv.round(1), use_container_width=True, hide_index=True)

        area_sub = scope_df.groupby("Area of activity", as_index=False)["tCO₂e"].sum()
        area_sub["Share of category %"] = (
            area_sub["tCO₂e"] / category_total * 100
        ).round(1) if category_total else 0.0
        area_sub = area_sub.sort_values("tCO₂e", ascending=False).reset_index(drop=True)
        st.markdown("**Subtotals by area of activity**")
        st.dataframe(area_sub.round(1), use_container_width=True, hide_index=True)
        st.caption(f"Category total: {category_total:,.1f} tCO₂e")

    # ---- Effort vs impact ----
    st.markdown("#### Initiatives overview — effort vs impact")
    if is_all:
        rows = []
        for drv in drivers_here:
            for name, impact, effort, status, start, end in opp_map[drv]:
                rows.append({
                    "Driver": drv, "Initiative": name,
                    "Impact (tCO₂e by 2035, baseline scenario)": float(impact),
                    "Effort (1–5)": effort, "Status": status,
                })
        opp_df = pd.DataFrame(rows)
    else:
        drv = drivers_here[0]
        opp_df = pd.DataFrame(
            opp_map[drv],
            columns=["Initiative", "Impact (tCO₂e by 2035, baseline scenario)",
                     "Effort (1–5)", "Status", "Start", "End"],
        )
        opp_df["Impact (tCO₂e by 2035, baseline scenario)"] = opp_df[
            "Impact (tCO₂e by 2035, baseline scenario)"].astype(float)
        opp_df["Driver"] = drv
    opp_df["Used in this view"] = opp_df["Impact (tCO₂e by 2035, baseline scenario)"] * mult

    status_colors = {"Acted": P["green"], "In progress": P["gold"], "Opportunity": P["oxblood"]}
    c_a, c_b = st.columns([2, 1])
    with c_a:
        fig = px.scatter(
            opp_df, x="Effort (1–5)", y="Used in this view",
            size="Used in this view", color="Status",
            color_discrete_map=status_colors,
            hover_name="Initiative", hover_data=["Driver"],
            title=f"Effort vs reduction impact — scenario {scenario_name} (×{mult:.2f})",
        )
        fig.update_layout(
            height=460, plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
            xaxis=dict(gridcolor=P["grid"]),
            yaxis=dict(gridcolor=P["grid"], tickformat=".1f"),
        )
        fig.update_xaxes(range=[0, 5.5], tickmode="array", tickvals=[1, 2, 3, 4, 5])
        st.plotly_chart(fig, use_container_width=True, key=f"opp_scatter_{key_suffix}")
    with c_b:
        st.markdown("**Reading the matrix**")
        st.markdown(
            "- **Top-left** — do first\n- **Top-right** — strategic bets\n"
            "- **Bottom-left** — quick wins\n- **Bottom-right** — deprioritize"
        )
        for sn in ["Low", "Baseline", "High"]:
            m2 = M["scenario_multipliers"][sn]
            st.metric(
                sn,
                f"{opp_df['Impact (tCO₂e by 2035, baseline scenario)'].sum() * m2:,.1f} tCO₂e",
            )

    st.markdown("#### Initiative phasing — Gantt view")
    _initiative_gantt_combined(opp_map, drivers_here, country_filter, key_suffix, scenario_name)


# ============================================================
# Header + selectors
# ============================================================
st.title("Luxury Store CO₂ Reduction Dashboard")
st.caption(
    "Multi-market retail portfolio · Hong Kong · Singapore · Korea · China · "
    "Baseline 2021 · Trajectory to 2035"
)
st.divider()

PAGES = [
    "Overview", "LCA Index", "Circular fit-out redesign", "VM & seasonal reuse",
    "Energy & refrigerants", "Waste & packaging", "Logistics optimization",
    "Regulations", "Data Inputs", "Data Quality", "Method",
]

if "current_page" not in st.session_state:
    st.session_state.current_page = "Overview"
if st.session_state.get("_page_last_sync") != st.session_state.current_page:
    st.session_state.pop("page_radio", None)
    st.session_state["_page_last_sync"] = st.session_state.current_page

page_col, scenario_col = st.columns([3, 1])
with page_col:
    st.radio(
        "Page", PAGES,
        index=PAGES.index(st.session_state.current_page)
        if st.session_state.current_page in PAGES else 0,
        horizontal=True, key="page_radio", label_visibility="collapsed",
        on_change=lambda: st.session_state.update(
            current_page=st.session_state.page_radio,
            _page_last_sync=st.session_state.page_radio,
        ),
    )
with scenario_col:
    if "scenario" not in st.session_state:
        st.session_state.scenario = C.DEFAULT_SCENARIO
    st.radio(
        "Scenario", list(M["scenario_multipliers"].keys()),
        index=list(M["scenario_multipliers"].keys()).index(st.session_state.scenario)
        if st.session_state.scenario in M["scenario_multipliers"] else 1,
        horizontal=True, key="scenario_radio", label_visibility="collapsed",
        on_change=lambda: st.session_state.update(scenario=st.session_state.scenario_radio),
    )
active = st.session_state.current_page
scenario = st.session_state.scenario
sc_mult = _scenario_multiplier(scenario)
st.divider()


# ============================================================
# Exec summary
# ============================================================
def render_exec_summary():
    with st.sidebar:
        st.markdown("### Executive summary")
        st.caption(f"Viewing: **{active}** · Scenario: **{scenario}** (×{sc_mult:.2f})")

        if active == "Overview":
            countries = st.session_state.get("countries", C.MARKETS) or C.MARKETS
            cov = calc.coverage_factor(countries)
            base = sum(M["lca_stages"].values()) * cov
            plan = _plan_for(scenario)
            em2035 = plan[C.TARGET_YEAR] * cov
            terminal = base - em2035
            cumulative = _cumulative_avoided(scenario, countries)
            pct = (1 - em2035 / base) * 100 if base else 0

            st.markdown(
                f'<div class="exec-summary">'
                f'<b>Baseline ({C.BASELINE_YEAR}):</b> {base:,.1f} tCO₂e<br>'
                f'<b>{C.TARGET_YEAR} projected:</b> {em2035:,.1f} tCO₂e<br>'
                f'<b>Terminal avoided (2035 snapshot):</b> {terminal:,.1f} tCO₂e<br>'
                f'<b>Cumulative avoided (2021–2035):</b> '
                f'<span class="cum-avoided">{cumulative:,.1f} tCO₂e</span><br>'
                f'<b>Reduction vs baseline:</b> −{pct:.1f}%'
                f'</div>',
                unsafe_allow_html=True,
            )
            st.caption(
                "**Terminal** = baseline − 2035 emissions (snapshot reduction in 2035). "
                "**Cumulative** = sum of every year's avoided emissions 2021–2035."
            )
            drv_cum = _driver_cumulative_for_scenario(scenario, countries)
            top = sorted(drv_cum.items(), key=lambda x: -x[1])[:3]
            st.markdown("---")
            st.markdown("**Top 3 levers (cumulative)**")
            for i, (d, v2) in enumerate(top, start=1):
                scope = C.DRIVER_SCOPES.get(d, "")
                st.markdown(
                    f"{i}. **{d}** — {v2:,.1f} tCO₂e  \n"
                    f"&nbsp;&nbsp;<span style='color:#8A8A8A;font-size:0.78rem;'>{scope}</span>",
                    unsafe_allow_html=True,
                )

        elif active == "LCA Index":
            countries = st.session_state.get("lca_countries", C.MARKETS) or C.MARKETS
            cov = calc.coverage_factor(countries)
            total = sum(M["lca_stages"].values()) * cov
            plan_c = _plan_for(scenario)[C.TARGET_YEAR] * cov
            st.markdown(
                f'<div class="exec-summary">'
                f'<b>Mapped baseline:</b> {total:,.1f} tCO₂e<br>'
                f'<b>{C.TARGET_YEAR} plan:</b> {plan_c:,.1f} tCO₂e<br>'
                f'<b>Reduction vs baseline:</b> −{(1 - plan_c/total)*100:.1f}%'
                f'</div>',
                unsafe_allow_html=True,
            )

        elif active in CATEGORY_DRIVERS:
            ck, dk = CATEGORY_COUNTRY_KEYS[active]
            countries = st.session_state.get(ck, C.MARKETS) or C.MARKETS
            drivers_here = CATEGORY_DRIVERS[active]
            drv_cum = _driver_cumulative_for_scenario(scenario, countries)
            cat_total = sum(drv_cum.get(d, 0) for d in drivers_here)
            total_avoided = sum(drv_cum.values())
            cat_share = (cat_total / total_avoided * 100) if total_avoided else 0
            st.markdown(
                f'<div class="exec-summary">'
                f'<b>Category cumulative:</b> {cat_total:,.1f} tCO₂e<br>'
                f'<b>Category share of portfolio:</b> {cat_share:.1f}%<br>'
                f'<b>Drivers in category:</b> {len(drivers_here)}'
                f'</div>',
                unsafe_allow_html=True,
            )
            st.markdown("---")
            st.markdown("**Driver contributions**")
            for d in sorted(drivers_here, key=lambda x: -drv_cum.get(x, 0)):
                st.markdown(f"- **{d}**: {drv_cum.get(d, 0):,.1f} tCO₂e")

        elif active == "Regulations":
            st.caption(f"{len(C.REGULATIONS)} regulatory items tracked.")
            by_j = {}
            for r in C.REGULATIONS:
                by_j[r["jurisdiction"]] = by_j.get(r["jurisdiction"], 0) + 1
            for j, n in by_j.items():
                st.markdown(f"- **{j}**: {n}")

        elif active == "Data Inputs":
            st.caption("Edit any value and click 'Apply to model'.")
            st.markdown(f"- **LCA stages**: {len(M['lca_stages'])}")
            st.markdown(f"- **Country weight rows**: {len(M['country_weights'])}")

        elif active == "Data Quality":
            st.markdown(
                '<div class="exec-summary">'
                '<b>Current data tier:</b> Tier 3 (modeled)<br>'
                '<b>Categories tracked:</b> 7<br>'
                '<b>Markets covered:</b> 4'
                '</div>',
                unsafe_allow_html=True,
            )
        else:
            st.caption("Method tab documents boundary rules and methodology.")

        st.markdown("---")
        st.markdown("**Baseline framework**")
        st.caption(
            f"1.5°C-aligned retail pathway  \n"
            f"Base year {C.BASELINE_YEAR}  \n"
            f"−50% by 2030 · −70% by {C.TARGET_YEAR} · −90% by {C.LONG_TERM_YEAR}"
        )
        st.markdown("---")
        st.markdown("**Data status**")
        st.caption("All figures Tier 3 modeled. Not assurance-ready.")


render_exec_summary()


# ============================================================
# PAGE — OVERVIEW
# ============================================================
if active == "Overview":
    st.subheader("Absolute emissions trajectory, 2021–2035")
    st.caption(
        f"Scenario: **{scenario}** (×{sc_mult:.2f}). Chart sizes unified across views."
    )
    country_filter = st.multiselect(
        "Markets in scope", options=C.MARKETS, default=C.MARKETS, key="countries",
    ) or C.MARKETS

    cov = calc.coverage_factor(country_filter)
    plan = _plan_for(scenario)
    emissions = {y: plan[y] * cov for y in plan}
    years = sorted(emissions.keys())
    years_str = [str(y) for y in years]

    base_v = sum(M["lca_stages"].values()) * cov
    end_v = emissions[C.TARGET_YEAR]
    terminal = base_v - end_v
    cumulative = _cumulative_avoided(scenario, country_filter)
    pct = (1 - end_v / base_v) * 100 if base_v else 0.0

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric(f"{C.BASELINE_YEAR} baseline", f"{base_v:,.1f} tCO₂e")
    k2.metric(f"{C.TARGET_YEAR} projected", f"{end_v:,.1f} tCO₂e")
    k3.metric("Terminal avoided (2035)", f"{terminal:,.1f} tCO₂e")
    k4.metric("Cumulative avoided", f"{cumulative:,.1f} tCO₂e")
    k5.metric("Reduction vs baseline", f"−{pct:.1f}%")

    st.caption(
        "**Terminal** = baseline − 2035 emissions (the snapshot reduction in 2035). "
        "**Cumulative** = sum of every year's avoided emissions 2021–2035 (the integrated total). "
        "Cumulative is always larger than terminal because it accumulates every year's savings."
    )

    with st.expander("Show calculation — year-by-year avoided emissions"):
        yearly = _yearly_totals(scenario, country_filter)
        rows = []
        running = 0.0
        for y in sorted(yearly.keys()):
            running += yearly[y]
            rows.append({
                "Year": y,
                "Baseline (tCO₂e)": round(base_v, 1),
                "Avoided that year (tCO₂e)": round(yearly[y], 1),
                "Running cumulative (tCO₂e)": round(running, 1),
            })
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        st.caption(
            f"Sum of 'Avoided that year' across all years = **{running:,.1f} tCO₂e** "
            f"— this is the KPI 'Cumulative avoided'. "
            f"2035 avoided that year = **{yearly.get(C.TARGET_YEAR, 0):,.1f} tCO₂e** "
            f"— this is the KPI 'Terminal avoided'."
        )

    if "view_mode" not in st.session_state:
        st.session_state.view_mode = "trajectory"
    if "detail_year" not in st.session_state:
        st.session_state.detail_year = C.TARGET_YEAR
    if "selected_year" not in st.session_state:
        st.session_state.selected_year = C.TARGET_YEAR

    mode_labels = ["Trajectory", "Monthly detail", "Cumulative by driver"]
    mode_keys = ["trajectory", "detail", "cumulative"]

    if st.session_state.get("_view_sync") != st.session_state.view_mode:
        st.session_state.pop("view_widget", None)
        st.session_state["_view_sync"] = st.session_state.view_mode
    current_idx = (
        mode_keys.index(st.session_state.view_mode)
        if st.session_state.view_mode in mode_keys else 0
    )
    st.radio(
        "Chart view", mode_labels,
        index=current_idx, horizontal=True,
        key="view_widget", label_visibility="collapsed",
        on_change=lambda: st.session_state.update(
            view_mode=mode_keys[mode_labels.index(st.session_state.view_widget)],
            _view_sync=mode_keys[mode_labels.index(st.session_state.view_widget)],
        ),
    )

    if st.session_state.view_mode == "trajectory":
        fig = go.Figure()
        fig.add_trace(go.Bar(
            x=years_str, y=[emissions[y] for y in years],
            name="Projected annual emissions",
            marker_color=P["sage"], marker_line_color=P["green"], marker_line_width=0.5,
            hovertemplate="%{x}<br>%{y:,.1f} tCO₂e<br><i>Click for monthly detail</i><extra></extra>",
        ))
        fig.update_layout(
            height=CHART_HEIGHT, yaxis_title="tCO₂e / yr", xaxis_title="Year",
            bargap=0.20, margin=CHART_MARGIN, hovermode="x unified",
            plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
            yaxis=dict(gridcolor=P["grid"], tickformat=".1f", fixedrange=True),
            xaxis=dict(fixedrange=True), showlegend=False,
        )
        bar_event = _safe_plotly(fig, key="ov_bar")
        clicked_year = _clicked_value(bar_event, "ov_bar", field="x")
        try:
            clicked_year_int = int(clicked_year) if clicked_year is not None else None
        except (ValueError, TypeError):
            clicked_year_int = None
        if clicked_year_int and clicked_year_int in emissions:
            st.session_state.detail_year = clicked_year_int
            st.session_state.selected_year = clicked_year_int
            st.session_state.view_mode = "detail"
            st.rerun()

    elif st.session_state.view_mode == "detail":
        if st.session_state.get("_last_year_sync") != st.session_state.detail_year:
            st.session_state.pop("year_widget", None)
            st.session_state["_last_year_sync"] = st.session_state.detail_year
        st.radio(
            "Year", years,
            index=years.index(st.session_state.detail_year)
            if st.session_state.detail_year in years else 0,
            key="year_widget",
            on_change=lambda: st.session_state.update(
                detail_year=st.session_state.year_widget,
                selected_year=st.session_state.year_widget,
                _last_year_sync=st.session_state.year_widget,
            ),
            horizontal=True, label_visibility="collapsed",
        )
        detail_year = st.session_state.detail_year
        if detail_year == C.BASELINE_YEAR:
            st.info(f"{detail_year} is the baseline year — no reductions across months.")
        else:
            drv_annual = _driver_annual_for_scenario(scenario, country_filter)
            monthly = {}
            for drv, yearly in drv_annual.items():
                if detail_year not in yearly:
                    continue
                annual = yearly[detail_year]
                if annual <= 0:
                    continue
                pattern = C.MONTHLY_PATTERNS.get(drv, [1.0] * 12)
                total = sum(pattern) or 12.0
                monthly[drv] = [annual * p / total for p in pattern]
            if not monthly:
                st.info(f"No reductions modeled for {detail_year}.")
            else:
                rows = []
                for drv, vals in monthly.items():
                    for m_idx, v in enumerate(vals):
                        rows.append({"Month": C.MONTH_LABELS[m_idx], "Driver": drv, "tCO2e": v})
                m_df = pd.DataFrame(rows)
                fig_m = px.bar(
                    m_df, x="Month", y="tCO2e", color="Driver",
                    color_discrete_map=C.DRIVER_COLORS,
                    category_orders={"Month": C.MONTH_LABELS},
                )
                fig_m.update_layout(
                    height=CHART_HEIGHT, margin=CHART_MARGIN,
                    legend=dict(orientation="h", y=-0.20, x=0, font=dict(size=10)),
                    xaxis=dict(title="", fixedrange=True),
                    yaxis=dict(title="tCO₂e / month", gridcolor=P["grid"], tickformat=".1f", fixedrange=True),
                    plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                    bargap=0.20,
                )
                _safe_plotly(fig_m, key="ov_monthly", selection=False)

    else:  # 100% stacked by year
        st.markdown("### Driver mix by year — % of each year's avoided emissions")
        st.caption(
            "Each column is 100% of that year's avoided emissions, split by driver. "
            "Read across to see how the mix shifts from retrofit-heavy early to logistics/modular late."
        )
        drv_annual = _driver_annual_for_scenario(scenario, country_filter)
        stack_rows = []
        for y in years:
            total_y = sum(drv_annual.get(drv, {}).get(y, 0.0) for drv in C.INITIATIVES)
            if total_y <= 0:
                continue
            for drv in C.INITIATIVES:
                amt = drv_annual.get(drv, {}).get(y, 0.0)
                if amt <= 0:
                    continue
                stack_rows.append({
                    "Year": str(y),
                    "Driver": drv,
                    "tCO2e": amt,
                    "Share %": amt / total_y * 100,
                })
        if stack_rows:
            stack_df = pd.DataFrame(stack_rows)
            fig_st = px.bar(
                stack_df, x="Year", y="tCO2e", color="Driver",
                color_discrete_map=C.DRIVER_COLORS,
                barmode="relative",
            )
            fig_st.update_layout(
                height=CHART_HEIGHT + 40, margin=dict(t=40, b=140, l=10, r=10),
                xaxis=dict(title="Year", type="category", fixedrange=True),
                yaxis=dict(title="% of year's avoided emissions",
                           gridcolor=P["grid"], range=[0, 100], fixedrange=True, tickformat=".1f"),
                showlegend=True,
                legend=dict(orientation="h", y=-0.28, x=0, font=dict(size=9)),
                plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                bargap=0.15, barnorm="percent",
            )
            _safe_plotly(fig_st, key="ov_cum", selection=False)

            with st.expander("Show absolute values (tCO₂e per year, not %) instead"):
                fig_abs = px.bar(
                    stack_df, x="Year", y="tCO2e", color="Driver",
                    color_discrete_map=C.DRIVER_COLORS, barmode="stack",
                )
                fig_abs.update_layout(
                    height=420, margin=dict(t=20, b=120, l=10, r=10),
                    xaxis=dict(title="Year", type="category"),
                    yaxis=dict(title="tCO₂e / yr", gridcolor=P["grid"], tickformat=".1f"),
                    legend=dict(orientation="h", y=-0.25, x=0, font=dict(size=9)),
                    plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                )
                st.plotly_chart(fig_abs, use_container_width=True, key="ov_cum_abs")
        else:
            st.info("No annual reductions modeled for the selected scenario/markets.")

    # ---------------- Pie + reconciliation ----------------
    st.divider()
    st.markdown("### Cumulative contribution by initiative, 2021–2035")
    drv_cum = _driver_cumulative_for_scenario(scenario, country_filter)
    c_df = pd.DataFrame(
        sorted(drv_cum.items(), key=lambda x: -x[1]),
        columns=["Driver", "tCO2e"],
    ).reset_index(drop=True)
    driver_sum = c_df["tCO2e"].sum()

    rec_col1, rec_col2, rec_col3 = st.columns(3)
    rec_col1.metric("Sum of driver slices", f"{driver_sum:,.1f} tCO₂e")
    rec_col2.metric("KPI 'Cumulative avoided'", f"{cumulative:,.1f} tCO₂e")
    diff = driver_sum - cumulative
    if abs(diff) < 0.5:
        rec_col3.markdown(
            '<div class="recon-ok">✔ Reconciled<br>'
            '<span style="font-size:0.72rem;color:#5A4A3A;">'
            'Pie slices equal the KPI exactly.</span></div>',
            unsafe_allow_html=True,
        )
    else:
        rec_col3.markdown(
            f'<div class="recon-bad">✖ Differs by {diff:+,.1f} tCO₂e</div>',
            unsafe_allow_html=True,
        )

    if "selected_initiative" not in st.session_state:
        st.session_state.selected_initiative = "— Select —"
    if st.session_state.get("_last_pie_sync") != st.session_state.selected_initiative:
        st.session_state.pop("pie_select", None)
        st.session_state["_last_pie_sync"] = st.session_state.selected_initiative

    fig_p = go.Figure(data=[go.Pie(
        labels=c_df["Driver"].tolist(),
        values=c_df["tCO2e"].tolist(),
        hole=0.45,
        marker=dict(
            colors=[C.DRIVER_COLORS[d] for d in c_df["Driver"]],
            line=dict(color="white", width=2),
        ),
        customdata=c_df["Driver"].tolist(),
        textinfo="label+percent",
        textposition="outside",
        textfont=dict(size=10, color=P["ink"]),
        hovertemplate="<b>%{label}</b><br>%{value:,.1f} tCO₂e (%{percent})<extra></extra>",
        sort=False, direction="clockwise",
        automargin=True,
    )])
    fig_p.update_layout(
        height=720, showlegend=False,
        margin=dict(t=60, b=60, l=280, r=280),
        paper_bgcolor="rgba(0,0,0,0)",
        uniformtext=dict(mode="hide", minsize=9),
    )
    pie_event = _safe_plotly(fig_p, key="ov_pie")

    pie_selector_options = ["— Select —"] + c_df["Driver"].tolist()
    default_idx = (
        pie_selector_options.index(st.session_state.selected_initiative)
        if st.session_state.selected_initiative in pie_selector_options else 0
    )
    st.selectbox(
        "Or select a driver to drill down",
        pie_selector_options, index=default_idx, key="pie_select",
        on_change=lambda: st.session_state.update(
            selected_initiative=st.session_state.pie_select,
            _last_pie_sync=st.session_state.pie_select,
        ),
    )
    clicked_drv = _clicked_pie_driver(pie_event, "ov_pie", c_df)
    if clicked_drv in C.INITIATIVES and clicked_drv != st.session_state.selected_initiative:
        st.session_state.selected_initiative = clicked_drv
        st.rerun()

    selected_driver = st.session_state.selected_initiative
    if selected_driver in C.INITIATIVES:
        st.divider()
        scope = C.DRIVER_SCOPES.get(selected_driver, "")
        definition = C.DRIVER_DEFINITIONS.get(selected_driver, "")
        scope_def = C.SCOPE_DEFINITIONS.get(scope, "")
        title_col, btn_col = st.columns([6, 1])
        with title_col:
            st.markdown(f"### Drill-down · {selected_driver}")
        with btn_col:
            if st.button("Clear", key="clear_drill"):
                st.session_state.selected_initiative = "— Select —"
                st.session_state["_last_pie_sync"] = "— Select —"
                st.rerun()
        st.markdown(
            f"**Definition:** {definition}  \n"
            f"**Scope:** {scope} — {scope_def}"
        )
        dd = DD.cumulative_drill_down(selected_driver, country_filter)
        dd_total = dd["total"] * sc_mult
        st.caption(
            f"**Cumulative 2021–2035** · Total: **{dd_total:,.1f} tCO₂e** · "
            f"Scenario {scenario} (×{sc_mult:.2f})"
        )
        ap_weights = M["action_plans"].get(selected_driver, {})
        if ap_weights:
            st.markdown("#### Strategy attribution")
            ap_df = pd.DataFrame([
                {"Strategy": s, "tCO2e": dd_total * w, "Share %": w * 100.0}
                for s, w in ap_weights.items()
            ]).sort_values("tCO2e", ascending=True).reset_index(drop=True)
            fig_ap = px.bar(ap_df, x="tCO2e", y="Strategy", orientation="h")
            fig_ap.update_traces(
                text=ap_df["tCO2e"].round(1), texttemplate="%{text:,.1f}",
                textposition="outside",
                marker_color=C.DRIVER_COLORS.get(selected_driver, P["oxblood"]),
            )
            fig_ap.update_layout(
                height=max(240, 60 + 45 * len(ap_df)), showlegend=False,
                xaxis=dict(title="tCO₂e attributed", gridcolor=P["grid"], tickformat=".1f"),
                yaxis=dict(categoryorder="total ascending", title=""),
                plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                margin=dict(t=10, b=10, l=10, r=10),
            )
            st.plotly_chart(fig_ap, use_container_width=True, key="dd_action_plan")
    else:
        st.info("Click a slice of the pie (or use the selector above) to drill down.")


# ============================================================
# PAGE — LCA INDEX
# ============================================================
elif active == "LCA Index":
    st.subheader("End-to-end lifecycle and value chain")
    st.caption(f"Scenario: **{scenario}** (×{sc_mult:.2f}).")
    lca_countries = st.multiselect(
        "Markets in scope (LCA view)", options=C.MARKETS, default=C.MARKETS,
        key="lca_countries",
    ) or C.MARKETS
    cov = calc.coverage_factor(lca_countries)
    profile = _scaled_stage_profile(sc_mult)
    stage_base = {k: v * cov for k, v in M["lca_stages"].items()}
    total_base = sum(stage_base.values())
    stage_2035 = {}
    for stage, base in stage_base.items():
        r35 = profile.get(stage, {}).get(C.TARGET_YEAR, 0.0)
        stage_2035[stage] = base * (1 - r35)
    total_2035 = sum(stage_2035.values())

    st.markdown("### Step 1 — Five value-chain stages")
    ribbon_cols = st.columns(len(VALUE_CHAIN))
    for i, stage in enumerate(VALUE_CHAIN):
        stage_em = sum(stage_base.get(s, 0.0) for s in stage["lca_stages"])
        stage_pl = sum(stage_2035.get(s, 0.0) for s in stage["lca_stages"])
        red_pct = (1 - stage_pl / stage_em) * 100 if stage_em else 0.0
        lca_list = " + ".join(stage["lca_stages"])
        with ribbon_cols[i]:
            st.markdown(
                f'<div class="vc-stage">'
                f'<div class="title">{stage["title"]}</div>'
                f'<div class="desc">{stage["desc"]}</div>'
                f'<div class="metric">{stage_em:,.1f} tCO₂e</div>'
                f'<div class="sub">baseline · planned 2035: {stage_pl:,.1f} (−{red_pct:.1f}%)</div>'
                f'<div class="driver">Contains LCA stage(s):<br>· {lca_list}</div>'
                f'</div>',
                unsafe_allow_html=True,
            )
    st.caption(
        f"Stage baselines sum to **{total_base:,.1f} tCO₂e**. "
        f"Planned 2035 totals sum to **{total_2035:,.1f} tCO₂e**."
    )

    st.markdown("### Step 2 — LCA stages: baseline vs 2035 + driver contributions")
    stage_order = list(stage_base.keys())[::-1]
    fig_bs = go.Figure()
    fig_bs.add_trace(go.Bar(
        name="Baseline", x=[stage_base[s] for s in stage_order], y=stage_order,
        orientation="h", marker_color=P["sage"],
        hovertemplate="<b>%{y}</b><br>Baseline: %{x:,.1f}<extra></extra>",
    ))
    fig_bs.add_trace(go.Bar(
        name=f"2035 ({scenario})", x=[stage_2035[s] for s in stage_order], y=stage_order,
        orientation="h", marker_color=P["gold"],
        hovertemplate="<b>%{y}</b><br>2035: %{x:,.1f}<extra></extra>",
    ))
    fig_bs.update_layout(
        height=520, barmode="group",
        xaxis=dict(title="tCO₂e / yr", gridcolor=P["grid"], tickformat=".1f"),
        yaxis=dict(title="", categoryorder="array", categoryarray=stage_order),
        legend=dict(orientation="h", y=1.10, x=0),
        plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
        margin=dict(t=30, b=40, l=10, r=10),
    )
    link_rows = []
    for stage in stage_order:
        base_s = stage_base[stage]
        for drv, share in C.STAGE_DRIVER_MAP.get(stage, {}).items():
            link_rows.append({"LCA stage": stage, "Driver": drv, "tCO₂e": base_s * share})
    link_df = pd.DataFrame(link_rows)
    fig_link = px.bar(
        link_df, x="tCO₂e", y="LCA stage", color="Driver",
        orientation="h", color_discrete_map=C.DRIVER_COLORS, text_auto=".1f",
    )
    fig_link.update_layout(
        height=520,
        xaxis=dict(title="tCO₂e at baseline", gridcolor=P["grid"], tickformat=".1f"),
        yaxis=dict(title="", categoryorder="array", categoryarray=stage_order),
        plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", y=-0.15, x=0, font=dict(size=9)),
        margin=dict(t=10, b=90, l=10, r=10),
        bargap=0.25,
    )
    col_l, col_r = st.columns(2)
    with col_l:
        st.markdown("**Baseline vs 2035 by LCA stage**")
        st.plotly_chart(fig_bs, use_container_width=True, key="lca_bs")
    with col_r:
        st.markdown("**Driver contribution inside each LCA stage (baseline)**")
        st.plotly_chart(fig_link, use_container_width=True, key="lca_link")

    st.markdown("### Step 3 — Methodology (Data / Calculation / Drivers)")
    methodology = {
        "Raw material extraction": {
            "Data": "Supplier EPDs (Tier 1); spend-based (Tier 2); industry averages (Tier 3).",
            "Calculation": "Σ (material mass × cradle-to-gate factor).",
            "Drivers": "Circular fit-out; Modular design; Asset longevity.",
        },
        "Manufacturing / production": {
            "Data": "BoQ mass × fabrication factors.",
            "Calculation": "Σ (component mass × fabrication factor).",
            "Drivers": "Circular fit-out, Modular, Asset longevity, Packaging, VM reuse.",
        },
        "Transport & distribution": {
            "Data": "Freight logs (Tier 1); spend-based (Tier 2).",
            "Calculation": "Tonne-km × mode-specific factor.",
            "Drivers": "Logistics; Packaging.",
        },
        "Store fit-out & construction": {
            "Data": "BoQ with material masses (Tier 1).",
            "Calculation": "Σ (material mass × cradle-to-gate) + construction waste.",
            "Drivers": "Circular fit-out; Modular design.",
        },
        "Operations (energy & refrigerants)": {
            "Data": "Utility invoices (Tier 1); floor-area allocation (Tier 2).",
            "Calculation": "kWh × grid factor + refrigerant top-up × GWP.",
            "Drivers": "Renewable electricity; Energy efficiency; Refrigerant management.",
        },
        "Seasonal / VM refresh": {
            "Data": "VM procurement records (Tier 1).",
            "Calculation": "Selling area × VM intensity.",
            "Drivers": "VM & seasonal reuse.",
        },
        "Maintenance & repair": {
            "Data": "Maintenance log (Tier 1).",
            "Calculation": "Σ (refurb/repair events × embodied carbon).",
            "Drivers": "Asset longevity & retention.",
        },
        "End of life (waste, take-back)": {
            "Data": "Waste manifests (Tier 1).",
            "Calculation": "Mass × treatment-specific factor (Cat 5 + Cat 12).",
            "Drivers": "Waste diversion; Packaging circularity.",
        },
    }
    for stage, blocks in methodology.items():
        with st.expander(stage):
            st.markdown(f"**Data** — {blocks['Data']}")
            st.markdown(f"**Calculation** — {blocks['Calculation']}")
            st.markdown(f"**Drivers** — {blocks['Drivers']}")


# ============================================================
# PAGES — Multi-driver categories
# ============================================================
elif active in CATEGORY_DRIVERS:
    country_key, driver_key = CATEGORY_COUNTRY_KEYS[active]
    drivers_here = CATEGORY_DRIVERS[active]
    opp_map = CATEGORY_OPPS[active]

    country_filter = st.multiselect(
        "Markets in scope", options=C.MARKETS, default=C.MARKETS, key=country_key,
    ) or C.MARKETS

    if driver_key:
        driver_options = ["All drivers"] + drivers_here
        if driver_key not in st.session_state:
            st.session_state[driver_key] = "All drivers"
        if st.session_state[driver_key] not in driver_options:
            st.session_state[driver_key] = "All drivers"
        driver_pick = st.selectbox(
            "Drivers in this category", driver_options, key=driver_key,
        )
    else:
        driver_pick = drivers_here[0]

    if driver_pick == "All drivers":
        selected_drivers = drivers_here
        title = f"{active} — all drivers"
    else:
        selected_drivers = [driver_pick]
        title = f"{active} — {driver_pick}"

    render_opportunity_tab(
        opp_map, selected_drivers, title,
        f"Item scope, initiatives, Gantt. Scenario {scenario} (×{sc_mult:.2f}).",
        country_filter, f"{active[:6]}_{driver_pick[:6]}", scenario,
    )


# ============================================================
# PAGE — REGULATIONS
# ============================================================
elif active == "Regulations":
    st.subheader("Regulations in scope — EU + Hong Kong · Singapore · Korea · China")
    st.caption(
        "Regulations tracked below affect emissions reporting, material disclosure, "
        "and carbon cost exposure for operations in the four markets plus the EU."
    )
    reg_df = pd.DataFrame(C.REGULATIONS)
    jurisdiction_filter = st.multiselect(
        "Filter by jurisdiction",
        options=sorted(reg_df["jurisdiction"].unique().tolist()),
        default=sorted(reg_df["jurisdiction"].unique().tolist()),
        key="reg_j_filter",
    )
    reg_df = reg_df[reg_df["jurisdiction"].isin(jurisdiction_filter)].reset_index(drop=True)
    st.dataframe(reg_df, use_container_width=True, hide_index=True)
    st.caption(f"{len(reg_df)} regulatory items shown.")


# ============================================================
# PAGE — DATA INPUTS
# ============================================================
elif active == "Data Inputs":
    st.subheader("Data inputs — editable assumptions")
    st.caption(
        "Edit any value below and click **Apply to model** to update the dashboard "
        "in this session. Edits do not persist to GitHub."
    )
    st.markdown("### 1. LCA stage baselines (tCO₂e/yr)")
    lca_df = pd.DataFrame({
        "LCA stage": list(M["lca_stages"].keys()),
        "Baseline (tCO₂e)": [round(v, 1) for v in M["lca_stages"].values()],
    })
    edited_lca = st.data_editor(lca_df, num_rows="fixed", use_container_width=True, key="edit_lca")

    st.markdown("### 2. Stage reduction profile anchors (% abated)")
    anchor_rows = []
    for stage in M["lca_stages"]:
        prof = M["stage_profile"][stage]
        anchor_rows.append({
            "LCA stage": stage,
            "2025 abated (%)": round(prof.get(2025, 0.0) * 100, 1),
            "2030 abated (%)": round(prof.get(2030, 0.0) * 100, 1),
            "2035 abated (%)": round(prof.get(2035, 0.0) * 100, 1),
        })
    anchors_df = pd.DataFrame(anchor_rows)
    edited_anchors = st.data_editor(anchors_df, num_rows="fixed", use_container_width=True, key="edit_anchors")

    st.markdown("### 3. Country weights per driver")
    cw_rows = []
    for drv, weights in M["country_weights"].items():
        row = {"Driver": drv}
        for m in C.MARKETS:
            row[m] = weights.get(m, 0.0)
        cw_rows.append(row)
    cw_df = pd.DataFrame(cw_rows)
    edited_cw = st.data_editor(cw_df, num_rows="fixed", use_container_width=True, key="edit_cw")

    st.markdown("### 4. Scenario multipliers")
    sm_df = pd.DataFrame({
        "Scenario": list(M["scenario_multipliers"].keys()),
        "Multiplier": list(M["scenario_multipliers"].values()),
    })
    edited_sm = st.data_editor(sm_df, num_rows="fixed", use_container_width=True, key="edit_sm")

    if st.button("Apply to model", type="primary", key="apply_model"):
        new_lca = {row["LCA stage"]: float(row["Baseline (tCO₂e)"]) for _, row in edited_lca.iterrows()}
        M["lca_stages"] = new_lca
        C.LCA_STAGES = new_lca
        C.BASELINE_TOTAL_TCO2E = sum(new_lca.values())

        new_prof = {}
        for _, row in edited_anchors.iterrows():
            stage = row["LCA stage"]
            a25 = min(1.0, max(0.0, row["2025 abated (%)"] / 100.0))
            a30 = min(1.0, max(0.0, row["2030 abated (%)"] / 100.0))
            a35 = min(1.0, max(0.0, row["2035 abated (%)"] / 100.0))
            stage_prof = {}
            for y in range(C.BASELINE_YEAR + 1, C.TARGET_YEAR + 1):
                if y <= 2025:
                    t = (y - C.BASELINE_YEAR) / (2025 - C.BASELINE_YEAR)
                    stage_prof[y] = a25 * t
                elif y <= 2030:
                    t = (y - 2025) / (2030 - 2025)
                    stage_prof[y] = a25 + (a30 - a25) * t
                else:
                    t = (y - 2030) / (2035 - 2030)
                    stage_prof[y] = a30 + (a35 - a30) * t
            new_prof[stage] = stage_prof
        M["stage_profile"] = new_prof
        C.STAGE_REDUCTION_PROFILE = new_prof

        new_cw = {}
        for _, row in edited_cw.iterrows():
            new_cw[row["Driver"]] = {m: float(row[m]) for m in C.MARKETS}
        M["country_weights"] = new_cw
        C.COUNTRY_WEIGHTS = new_cw

        new_sm = {row["Scenario"]: float(row["Multiplier"]) for _, row in edited_sm.iterrows()}
        M["scenario_multipliers"] = new_sm
        C.SCENARIOS = new_sm

        _rebuild_derived()

        st.success("Model updated. All pages reflect new values on next rerun.")
        st.rerun()

    st.markdown("---")
    st.markdown("### Model snapshot")
    st.markdown(f"- LCA baseline total: **{sum(M['lca_stages'].values()):,.1f} tCO₂e**")
    st.markdown(f"- Plan 2035 (baseline): **{_plan_for('Baseline')[C.TARGET_YEAR]:,.1f} tCO₂e**")
    st.markdown(f"- Plan 2035 ({scenario}): **{_plan_for(scenario)[C.TARGET_YEAR]:,.1f} tCO₂e**")


# ============================================================
# PAGE — DATA QUALITY
# ============================================================
elif active == "Data Quality":
    st.subheader("Data-quality heat map")
    st.caption("Every cell is Tier 3 (modeled). Use this to sequence data collection.")
    quality = pd.DataFrame(
        {
            "Hong Kong": ["Tier 3", "Tier 3", "Tier 3", "Tier 3", "Tier 3", "Tier 3", "Not included"],
            "Singapore": ["Tier 3", "Tier 3", "Tier 3", "Tier 3", "Tier 3", "Tier 3", "Not included"],
            "Korea":     ["Tier 3", "Tier 3", "Tier 3", "Tier 3", "Tier 3", "Tier 3", "Not included"],
            "China":     ["Tier 3", "Tier 3", "Tier 3", "Tier 3 (partial)", "Tier 3", "Tier 3", "Not included"],
        },
        index=[
            "Store electricity", "Refrigerants", "Fit-out embodied carbon",
            "Seasonal builds / VM", "Waste", "Category 12 packaging EoL",
            "Landlord-supplied energy",
        ],
    )
    st.dataframe(quality, use_container_width=True)
    st.markdown(
        "- **Tier 1** — Physical, project-specific\n"
        "- **Tier 2** — Spend-based with physical overlays\n"
        "- **Tier 3** — Typology/benchmark modeled estimate"
    )


# ============================================================
# PAGE — METHOD
# ============================================================
elif active == "Method":
    st.subheader("About this draft")
    st.markdown(f"""
**Baseline framework:** 1.5°C-aligned retail pathway, {C.BASELINE_YEAR} base year.

**Targets applied:** −50% by 2030 · −70% by {C.TARGET_YEAR} · −90% by {C.LONG_TERM_YEAR}

**Scenarios:** Low ×0.75 · Baseline ×1.00 · High ×1.20 on each stage curve.

**Terminal vs Cumulative avoided:**
- **Terminal avoided** = baseline − emissions in 2035 (the snapshot reduction in 2035).
- **Cumulative avoided** = Σ (baseline − emissions[y]) across every year 2021–2035 (the integrated total).
- Cumulative is always larger than terminal because it accumulates every year's savings.

**Reconciliation:** the pie chart and the KPI "Cumulative avoided" both read from the
same function (`_driver_cumulative_for_scenario`). They cannot diverge.

**Charts (Overview):**
- **Trajectory** — annual emissions bars.
- **Monthly detail** — stacked bars by driver, single year.
- **Cumulative by driver** — 100% stacked bars: each year shows driver share of that year's avoided emissions.
""")
    st.markdown("### Scope glossary")
    for scope, definition in C.SCOPE_DEFINITIONS.items():
        st.markdown(f"**{scope}** — {definition}")
    st.markdown("### Driver glossary")
    for driver, definition in C.DRIVER_DEFINITIONS.items():
        scope = C.DRIVER_SCOPES.get(driver, "")
        st.markdown(f"**{driver}** *({scope})* — {definition}")


st.caption(
    "Built with Streamlit + Plotly. Free stack, public repo. "
    "All figures modeled — replace before external use."
)
