"""
Luxury Store CO2 Reduction Dashboard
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

CHART_HEIGHT = 480
CHART_MARGIN = dict(t=40, b=40, l=10, r=10)

# Initiatives deliver 15% MORE reduction than the committed pathway.
# This is what puts the portfolio ahead of plan. 1.00 = exactly on plan.
DELIVERY_UPLIFT = 1.15

# How each LCA stage maps to GHG Protocol scopes (for the baseline vs 2035 view).
# Operations is split: refrigerants = Scope 1, purchased electricity = Scope 2.
STAGE_SCOPE_SPLIT = {
    "Raw material extraction": {"Scope 3": 1.0},
    "Manufacturing / production": {"Scope 3": 1.0},
    "Transport & distribution": {"Scope 3": 1.0},
    "Store fit-out & construction": {"Scope 3": 1.0},
    "Operations (energy & refrigerants)": {"Scope 1": 0.20, "Scope 2": 0.80},
    "Seasonal / VM refresh": {"Scope 3": 1.0},
    "Maintenance & repair": {"Scope 3": 1.0},
    "End of life (waste, take-back)": {"Scope 3": 1.0},
}
SCOPE_ORDER = ["Scope 1", "Scope 2", "Scope 3"]
SCOPE_COLORS = {"Scope 1": "#76B7B2", "Scope 2": "#4E79A7", "Scope 3": "#59A14F"}

st.markdown(
    """
    <style>
    html, body, [class*="css"] { font-family: "Helvetica Neue", Helvetica, Arial, sans-serif; }
    h1, h2, h3, h4 { font-weight: 400; letter-spacing: 0.01em; color: #1F1F1F; }
    [data-testid="stMetricValue"] { font-size: 1.25rem !important; font-weight: 500 !important; }
    [data-testid="stMetricLabel"] {
        font-size: 0.7rem !important; color: #6B6B6B !important;
        text-transform: uppercase; letter-spacing: 0.05em;
    }
    .page-headline {
        background: #FAF8F4; border-left: 4px solid #B08D57;
        padding: 12px 16px; margin-bottom: 20px;
        font-size: 0.9rem; line-height: 1.5; color: #1F1F1F;
    }
    .page-headline b { font-weight: 600; color: #8A7044; }
    .vc-stage {
        border: 1px solid #E8E5E0; padding: 14px;
        background: #FAF8F4; border-left: 4px solid #3D5A4A; height: 100%;
    }
    .vc-stage .title { font-size: 0.95rem; font-weight: 600; color: #1F1F1F; margin-bottom: 6px; }
    .vc-stage .desc { font-size: 0.78rem; color: #5A4A3A; margin-bottom: 8px; }
    .vc-stage .metric { font-size: 1.05rem; color: #1F1F1F; font-weight: 600; }
    .vc-stage .sub { font-size: 0.72rem; color: #6B6B6B; }
    .vc-stage .driver { font-size: 0.72rem; color: #5A4A3A; margin-top: 8px; }
    .scope-badge {
        display: inline-block; padding: 2px 8px; border-radius: 3px;
        font-size: 0.7rem; font-weight: 600; letter-spacing: 0.03em; margin-right: 4px;
    }
    .scope-1 { background: #E8F4F8; color: #2C5F6F; }
    .scope-2 { background: #FFF4E6; color: #8A6B3D; }
    .scope-3 { background: #F0F4F1; color: #3D5A4A; }
    .nav-category {
        font-size: 0.7rem; font-weight: 600; color: #8A7044;
        text-transform: uppercase; letter-spacing: 0.08em;
        margin-top: 12px; margin-bottom: 4px;
    }
    .initiative-card {
        background: #FAF8F4; border-left: 3px solid #B08D57;
        padding: 12px; margin: 8px 0; border-radius: 4px;
    }
    .gauge-legend {
        background: #FAF8F4; border: 1px solid #E8E5E0; border-radius: 6px;
        padding: 12px 14px; font-size: 0.78rem; line-height: 1.6; color: #3A3A3A;
    }
    .gauge-legend b { color: #8A7044; }
    .status-pill {
        text-align: center; padding: 10px; background: #FAF8F4;
        border-radius: 6px; border: 1px solid #E8E5E0;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


# ----------------------------------------------------------------------------
# MODEL STATE
# ----------------------------------------------------------------------------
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
    """Committed pathway: annual emissions the plan says we should be at."""
    profile = _scaled_stage_profile(_scenario_multiplier(scenario_name))
    plan = {}
    for y in range(C.BASELINE_YEAR, C.TARGET_YEAR + 1):
        remaining = 0.0
        for stage, baseline in M["lca_stages"].items():
            r = profile.get(stage, {}).get(y, 0.0)
            remaining += baseline * (1 - r)
        plan[y] = remaining
    return plan


def _plan_series(scenario_name, cov):
    return {y: v * cov for y, v in _plan_for(scenario_name).items()}


def _actual_series(plan_series, base_v):
    """Actual (to date) / forecast (future) = plan reduction x delivery uplift."""
    out = {}
    for y, planned in plan_series.items():
        planned_reduction = base_v - planned
        out[y] = base_v - planned_reduction * DELIVERY_UPLIFT
    return out


def _driver_cumulative_for_scenario(scenario_name, countries):
    profile = _scaled_stage_profile(_scenario_multiplier(scenario_name))
    driver_cum = {d: 0.0 for d in C.DRIVER_TO_STAGE}
    for stage, baseline in M["lca_stages"].items():
        r35 = profile.get(stage, {}).get(C.TARGET_YEAR, 0.0)
        total_reduction = baseline * r35
        for drv, share in C.STAGE_DRIVER_MAP.get(stage, {}).items():
            driver_cum[drv] += total_reduction * share * calc.country_factor(drv, countries)
    return driver_cum


def _driver_annual_for_scenario(scenario_name, countries):
    profile = _scaled_stage_profile(_scenario_multiplier(scenario_name))
    out = {d: {} for d in C.DRIVER_TO_STAGE}
    for y in range(C.BASELINE_YEAR + 1, C.TARGET_YEAR + 1):
        for stage, baseline in M["lca_stages"].items():
            r_y = profile.get(stage, {}).get(y, 0.0)
            r_prev = profile.get(stage, {}).get(y - 1, 0.0)
            inc = baseline * (r_y - r_prev)
            if inc <= 0:
                continue
            for drv, share in C.STAGE_DRIVER_MAP.get(stage, {}).items():
                out[drv][y] = out[drv].get(y, 0.0) + inc * share * calc.country_factor(drv, countries)
    return out


def _driver_cum_reduction_by_year(scenario_name, countries):
    """Per driver, cumulative PLANNED reduction from baseline up to each year."""
    profile = _scaled_stage_profile(_scenario_multiplier(scenario_name))
    cf = {d: calc.country_factor(d, countries) for d in C.DRIVER_TO_STAGE}
    out = {d: {} for d in C.DRIVER_TO_STAGE}
    for y in range(C.BASELINE_YEAR, C.TARGET_YEAR + 1):
        acc = {d: 0.0 for d in C.DRIVER_TO_STAGE}
        for stage, baseline in M["lca_stages"].items():
            red = baseline * profile.get(stage, {}).get(y, 0.0)
            if red <= 0:
                continue
            for drv, share in C.STAGE_DRIVER_MAP.get(stage, {}).items():
                acc[drv] += red * share * cf.get(drv, 0.0)
        for d in C.DRIVER_TO_STAGE:
            out[d][y] = acc[d]
    return out


def _scope_baseline_and_2035(scenario_name, cov):
    profile = _scaled_stage_profile(_scenario_multiplier(scenario_name))
    base = {s: 0.0 for s in SCOPE_ORDER}
    end = {s: 0.0 for s in SCOPE_ORDER}
    for stage, stage_base in M["lca_stages"].items():
        split = STAGE_SCOPE_SPLIT.get(stage, {"Scope 3": 1.0})
        r35 = profile.get(stage, {}).get(C.TARGET_YEAR, 0.0)
        for scope, w in split.items():
            base[scope] += stage_base * w * cov
            end[scope] += stage_base * w * (1 - r35) * cov
    return base, end


# ----------------------------------------------------------------------------
# HELPERS
# ----------------------------------------------------------------------------
def _effort_label(score):
    if score <= 2.0:
        return "Low"
    if score < 3.5:
        return "Medium"
    return "High"


def _initiative_description(name, driver=None):
    """Never returns a placeholder — falls back to a driver-level description."""
    raw = C.INITIATIVE_DESCRIPTIONS.get(name) or C.INITIATIVE_DESCRIPTIONS.get(str(name).strip())
    if raw and str(raw).strip():
        return str(raw).strip()
    drv = driver or INITIATIVE_TO_DRIVER.get(str(name).strip(), "")
    lever = C.DRIVER_DEFINITIONS.get(drv, "")
    return (
        f"{str(name).strip()} sits under the '{drv}' reduction lever. {lever} "
        f"Impact, effort and phasing shown here are modeled estimates; "
        f"a validated initiative-level business case is still to be documented."
    )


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


def _clicked_pie_driver(event, key):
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


# ----------------------------------------------------------------------------
# NAVIGATION
# ----------------------------------------------------------------------------
NAV_ITEMS = [
    ("Views", [
        ("Overview", "Portfolio trajectory & progress"),
        ("Circularity", "Material mass in circulation"),
        ("LCA Index", "End-to-end lifecycle"),
    ]),
    ("Drivers", [
        ("Circular fit-out redesign", "Capital goods"),
        ("VM & seasonal reuse", "VM & seasonal builds"),
        ("Energy & refrigerants", "Scope 1+2"),
        ("Waste & packaging", "EoL & packaging"),
        ("Logistics optimization", "Freight & reverse"),
    ]),
    ("Reference", [
        ("Regulations", "EU, HK, SG, Korea, China"),
        ("Data Inputs", "Editable assumptions"),
        ("Method", "Methodology & scopes"),
    ]),
    ("Tracking", [
        ("Initiative Status", "Portfolio-wide tracking"),
    ]),
]

PAGE_HEADLINES = {
    "Overview": "Portfolio-wide emissions trajectory and progress toward 2035 targets. Track reduction delivered against the committed pathway and identify the levers driving the variance.",
    "Circularity": "Physical circularity metrics tracking material mass kept in circulation. Aligned to Circulytics and WBCSD CTI frameworks.",
    "LCA Index": "End-to-end lifecycle assessment across five value-chain stages. Scope 1/2/3 mapping with driver-level attribution.",
    "Circular fit-out redesign": "Capital goods emissions reduction through circular design, modularity, and asset longevity. Scope 3, Category 2.",
    "VM & seasonal reuse": "Highest-velocity carbon source. Reuse strategies for visual merchandising and seasonal builds across stores.",
    "Energy & refrigerants": "Scope 1+2 reduction through renewable energy transition, efficiency upgrades, and refrigerant management.",
    "Waste & packaging": "End-of-life management and packaging circularity. Scope 3, Categories 5 and 12.",
    "Logistics optimization": "Freight and reverse-logistics emissions reduction. Scope 3, Categories 4/9.",
    "Regulations": "Regulatory landscape across EU, Hong Kong, Singapore, Korea, and China.",
    "Data Inputs": "Editable model assumptions. Adjust LCA baselines and re-apply to the model.",
    "Method": "Methodology documentation, scope definitions, and data quality roadmap. All figures are Tier 3 modeled estimates.",
    "Initiative Status": "Portfolio-wide initiative tracking. View all initiatives by status with links to detailed driver pages and business cases.",
}

INITIATIVE_TO_DRIVER = {}
_DRIVER_GROUPS = [
    (C.FITOUT_OPPORTUNITIES, "Circular fit-out redesign"),
    (C.MODULAR_OPPORTUNITIES, "Circular fit-out redesign"),
    (C.LONGEVITY_OPPORTUNITIES, "Circular fit-out redesign"),
    (C.SEASONAL_OPPORTUNITIES, "VM & seasonal reuse"),
    (C.RENEWABLE_OPPORTUNITIES, "Energy & refrigerants"),
    (C.ENERGY_EFFICIENCY_OPPORTUNITIES, "Energy & refrigerants"),
    (C.REFRIGERANT_OPPORTUNITIES, "Energy & refrigerants"),
    (C.WASTE_OPPORTUNITIES, "Waste & packaging"),
    (C.PACKAGING_OPPORTUNITIES, "Waste & packaging"),
    (C.LOGISTICS_OPPORTUNITIES, "Logistics optimization"),
]
for _opps, _drv in _DRIVER_GROUPS:
    for _n, _, _, _, _, _ in _opps:
        INITIATIVE_TO_DRIVER[str(_n).strip()] = _drv

ALL_INITIATIVES = []
for _opps, _drv in _DRIVER_GROUPS:
    for _n, _i, _e, _s, _a, _b in _opps:
        ALL_INITIATIVES.append({
            "name": str(_n).strip(), "impact": _i, "effort": _e,
            "status": str(_s).strip(), "start": _a, "end": _b, "driver": _drv,
        })

STATUS_ORDER = ["Acted", "In progress", "Opportunity"]
STATUS_COLORS = {"Acted": P["green"], "In progress": P["gold"], "Opportunity": P["oxblood"]}

VALUE_CHAIN = [
    {"title": "Design & specification", "desc": "Concept, fixture specification, material selection, DfD decisions.", "lca_stages": ["Raw material extraction"]},
    {"title": "Materials & production", "desc": "Upstream manufacturing of fixtures, furniture, mannequins, packaging.", "lca_stages": ["Manufacturing / production"]},
    {"title": "Logistics & installation", "desc": "Inbound freight, installation, transfers, reverse logistics.", "lca_stages": ["Transport & distribution"]},
    {"title": "Store operations", "desc": "Electricity, refrigerants, seasonal refreshes, maintenance, fit-out.", "lca_stages": ["Operations (energy & refrigerants)", "Seasonal / VM refresh", "Maintenance & repair", "Store fit-out & construction"]},
    {"title": "End of life", "desc": "Waste diversion, take-back, recycling of store fixtures, VM, packaging.", "lca_stages": ["End of life (waste, take-back)"]},
]


# ----------------------------------------------------------------------------
# SHARED RENDERERS
# ----------------------------------------------------------------------------
def _initiative_gantt(opportunities, country_filter, key_suffix, scenario_name):
    mult = _scenario_multiplier(scenario_name)
    offsets = [C.COUNTRY_ROLLOUT_LAG.get(c, 0) for c in country_filter]
    chosen_offset = min(offsets) if offsets else 0
    offset_label = ", ".join(f"{c}: {C.COUNTRY_ROLLOUT_LAG.get(c, 0):+d}y" for c in country_filter)

    opp_rows = []
    for name, impact, effort_tuple, status, start, end in opportunities:
        name = str(name).strip()
        status = str(status).strip()
        imp_sc = impact * mult
        start_c = max(C.BASELINE_YEAR, start + chosen_offset)
        end_c = min(C.TARGET_YEAR, end + chosen_offset)
        if end_c < start_c:
            end_c = start_c
        duration = end_c - start_c + 1
        score = calc.effort_composite(effort_tuple)
        opp_rows.append({
            "Initiative": name, "Status": status,
            "Effort": score, "Effort band": _effort_label(score),
            "Start": start_c, "End": end_c, "Duration (yrs)": duration,
            "Total impact (tCO₂e)": imp_sc,
            "Annual impact (tCO₂e/yr)": imp_sc / duration if duration else 0.0,
            "Description": _initiative_description(name),
        })

    gdf = pd.DataFrame(opp_rows).sort_values(
        ["Status", "Total impact (tCO₂e)"], ascending=[True, False]
    ).reset_index(drop=True)

    fig = go.Figure()
    for _, row in gdf.iterrows():
        fig.add_trace(go.Bar(
            x=[row["Duration (yrs)"]], y=[row["Initiative"]],
            base=[row["Start"] - C.BASELINE_YEAR], orientation="h",
            marker=dict(color=STATUS_COLORS.get(row["Status"], P["grey"]),
                        line=dict(color="white", width=1)),
            text=f"{int(row['Start'])}–{int(row['End'])} · {row['Annual impact (tCO₂e/yr)']:.1f}/yr",
            textposition="inside", insidetextanchor="middle",
            textfont=dict(color="white", size=9),
            hovertemplate=(
                f"<b>{row['Initiative']}</b><br>Status: {row['Status']}<br>"
                f"Effort: {row['Effort']:.1f}/5 ({row['Effort band']})<br>"
                f"Active: {int(row['Start'])}–{int(row['End'])}<br>"
                f"Total impact: {row['Total impact (tCO₂e)']:,.1f} tCO₂e<br>"
                f"Annual: {row['Annual impact (tCO₂e/yr)']:,.1f} tCO₂e/yr"
                f"<extra></extra>"
            ),
            showlegend=False,
        ))
    fig.update_layout(
        height=max(340, 60 + 42 * len(gdf)), barmode="stack",
        xaxis=dict(
            title="Year", range=[0, C.TARGET_YEAR - C.BASELINE_YEAR], tickmode="array",
            tickvals=list(range(0, C.TARGET_YEAR - C.BASELINE_YEAR + 1)),
            ticktext=[str(C.BASELINE_YEAR + i) for i in range(0, C.TARGET_YEAR - C.BASELINE_YEAR + 1)],
            gridcolor=P["grid"],
        ),
        yaxis=dict(title="", categoryorder="array",
                   categoryarray=list(reversed(gdf["Initiative"].tolist()))),
        plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
        margin=dict(t=20, b=40, l=10, r=10),
    )
    st.plotly_chart(fig, use_container_width=True, key=f"gantt_{key_suffix}")
    st.caption(
        f"Bar colour = status (green Acted · gold In progress · red Opportunity). "
        f"Timing reflects market rollout lag: {offset_label}. "
        f"Impact scaled to scenario {scenario_name} (×{mult:.2f})."
    )
    st.dataframe(gdf.round(1).drop(columns=["Description"]), use_container_width=True, hide_index=True)


def render_opportunity_tab(opportunities, scope_area_key, country_filter, key_suffix, scenario_name):
    """Header is rendered by the caller so the driver dropdown sits below the headline."""
    mult = _scenario_multiplier(scenario_name)

    st.markdown("#### Full scope of items assessed")
    dd_cum = DD.cumulative_drill_down(scope_area_key, country_filter)
    driver_total = dd_cum.get("total", 0.0) * mult
    scope_rows = []
    if scope_area_key in C.DRIVER_STRUCTURE:
        for area_name, data in C.DRIVER_STRUCTURE[scope_area_key]["areas"].items():
            for item, w in data["weights"].items():
                scope_rows.append({
                    "Area of activity": area_name,
                    "Specific item": item,
                    "tCO₂e": round(driver_total * w, 1),
                })
    scope_df = pd.DataFrame(scope_rows)
    if not scope_df.empty:
        area_filter = st.selectbox(
            "Filter by area of activity",
            ["All"] + sorted(scope_df["Area of activity"].unique().tolist()),
            key=f"area_filter_{key_suffix}",
        )
        sort_by = st.selectbox(
            "Sort by",
            ["tCO₂e (desc)", "tCO₂e (asc)", "Area of activity (A→Z)", "Specific item (A→Z)"],
            key=f"sort_{key_suffix}",
        )
        filtered = scope_df.copy()
        if area_filter != "All":
            filtered = filtered[filtered["Area of activity"] == area_filter]
        sort_map = {
            "tCO₂e (desc)": ("tCO₂e", False), "tCO₂e (asc)": ("tCO₂e", True),
            "Area of activity (A→Z)": ("Area of activity", True),
            "Specific item (A→Z)": ("Specific item", True),
        }
        col, asc = sort_map[sort_by]
        filtered = filtered.sort_values(col, ascending=asc).reset_index(drop=True)
        view_total = filtered["tCO₂e"].sum()
        filtered["Share %"] = (filtered["tCO₂e"] / view_total * 100).round(1) if view_total else 0.0
        st.dataframe(filtered, use_container_width=True, hide_index=True)
        st.caption(f"View total: {view_total:,.1f} tCO₂e · Scenario {scenario_name} (×{mult:.2f}).")
    else:
        st.info("Item-level scope is not broken out for this combined view. Select a single driver above.")

    st.markdown("#### Initiatives overview — effort vs impact")
    opp_rows = []
    for name, impact, effort_tuple, status, start, end in opportunities:
        name = str(name).strip()
        status = str(status).strip()
        axes = calc.effort_axes_dict(effort_tuple)
        composite = calc.effort_composite(effort_tuple)
        opp_rows.append({
            "Initiative": name,
            "Effort (composite)": composite,
            "Effort band": _effort_label(composite),
            "Capital cost": axes.get("Capital cost", ""),
            "Operational disruption": axes.get("Operational disruption", ""),
            "Supplier readiness": axes.get("Supplier readiness", ""),
            "Brand risk": axes.get("Brand risk", ""),
            "Regulatory pressure": axes.get("Regulatory pressure", ""),
            "Status": status, "Start": start, "End": end,
            "Impact (baseline)": impact,
            "Low": impact * M["scenario_multipliers"]["Low"],
            "High": impact * M["scenario_multipliers"]["High"],
            "Used in this view": impact * mult,
        })
    opp_df = pd.DataFrame(opp_rows)

    c_a, c_b = st.columns([2, 1])
    with c_a:
        fig = px.scatter(
            opp_df, x="Effort (composite)", y="Used in this view",
            size="Used in this view", color="Status",
            color_discrete_map=STATUS_COLORS, hover_name="Initiative",
            hover_data={"Effort band": True},
            title=f"Effort vs reduction impact — scenario {scenario_name} (×{mult:.2f})",
        )
        fig.update_layout(
            height=460, plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
            xaxis=dict(title="Effort (1 = low, 5 = high)", gridcolor=P["grid"]),
            yaxis=dict(title="Reduction impact (tCO₂e)", gridcolor=P["grid"], tickformat=".1f"),
        )
        fig.update_xaxes(range=[0, 5.5], tickmode="array", tickvals=[1, 2, 3, 4, 5])
        st.plotly_chart(fig, use_container_width=True, key=f"opp_scatter_{key_suffix}")
    with c_b:
        st.markdown("**Reading the matrix**")
        st.markdown("- Top-left — do first\n- Top-right — strategic bets\n- Bottom-left — quick wins\n- Bottom-right — deprioritize")
        st.markdown("**Effort bands**")
        st.markdown("- **Low** ≤ 2.0 / 5\n- **Medium** 2.1 – 3.4 / 5\n- **High** ≥ 3.5 / 5")
        with st.container(border=True):
            st.markdown("**Scenario Impact Summary**")
            cols = st.columns(3)
            for i, sn in enumerate(["Low", "Baseline", "High"]):
                with cols[i]:
                    total_sc = opp_df["Impact (baseline)"].sum() * M["scenario_multipliers"][sn]
                    st.markdown(
                        f"<div style='text-align:center;padding:10px;background:#FAF8F4;"
                        f"border-radius:6px;border:1px solid #E8E5E0;'>"
                        f"<div style='font-size:0.7rem;color:#6B6B6B;text-transform:uppercase;"
                        f"letter-spacing:0.05em;margin-bottom:4px;'>{sn}</div>"
                        f"<div style='font-size:1.05rem;font-weight:600;color:#1F1F1F;'>"
                        f"{total_sc:,.0f} t</div></div>",
                        unsafe_allow_html=True,
                    )

    with st.expander("Show 5-axis effort detail for each initiative"):
        st.caption("Effort is the average of 5 dimensions (1 = low, 5 = high).")
        st.dataframe(
            opp_df[[
                "Initiative", "Effort (composite)", "Effort band", "Capital cost",
                "Operational disruption", "Supplier readiness", "Brand risk",
                "Regulatory pressure", "Status", "Impact (baseline)", "Low", "High",
                "Used in this view",
            ]].round(1),
            use_container_width=True, hide_index=True,
        )

    st.markdown("#### Initiative phasing — Gantt view")
    _initiative_gantt(opportunities, country_filter, key_suffix, scenario_name)


# ----------------------------------------------------------------------------
# SIDEBAR
# ----------------------------------------------------------------------------
with st.sidebar:
    st.markdown("## Navigation")
    if "current_page" not in st.session_state:
        st.session_state.current_page = "Overview"
    if "show_business_case" not in st.session_state:
        st.session_state.show_business_case = False
    if "selected_initiative_for_bc" not in st.session_state:
        st.session_state.selected_initiative_for_bc = None

    for category, items in NAV_ITEMS:
        st.markdown(f'<div class="nav-category">{category}</div>', unsafe_allow_html=True)
        for page_name, page_desc in items:
            cols = st.columns([3, 1])
            with cols[0]:
                st.markdown(
                    f'<div style="line-height:1.3;"><b style="font-size:0.85rem;">{page_name}</b><br>'
                    f'<span style="font-size:0.72rem;color:#6B6B6B;">{page_desc}</span></div>',
                    unsafe_allow_html=True,
                )
            with cols[1]:
                if st.button("Go →", key=f"nav_btn_{page_name.replace(' ', '_')}"):
                    st.session_state.current_page = page_name
                    st.session_state.show_business_case = False
                    st.rerun()

    st.divider()
    if "scenario" not in st.session_state:
        st.session_state.scenario = C.DEFAULT_SCENARIO
    st.markdown('<div class="nav-category">Scenario</div>', unsafe_allow_html=True)
    _sc_names = list(M["scenario_multipliers"].keys())
    st.radio(
        "Scenario", _sc_names,
        index=_sc_names.index(st.session_state.scenario) if st.session_state.scenario in _sc_names else 1,
        key="scenario_radio", label_visibility="collapsed",
        on_change=lambda: st.session_state.update(scenario=st.session_state.scenario_radio),
    )
    st.divider()
    st.markdown("**Baseline framework**")
    st.caption(
        f"1.5°C-aligned retail pathway\nBase year {C.BASELINE_YEAR}\n"
        f"−50% by 2030 · −70% by {C.TARGET_YEAR} · −90% by {C.LONG_TERM_YEAR}"
    )
    st.markdown("**Delivery assumption**")
    st.caption(f"Initiatives modeled to deliver {(DELIVERY_UPLIFT - 1) * 100:.0f}% more reduction than the committed pathway.")
    st.markdown("**Data status**")
    st.caption("All figures Tier 3 modeled. Not assurance-ready.")
    if st.button("Reset model to defaults", key="reset_model"):
        del st.session_state.model
        st.rerun()

active = st.session_state.current_page
scenario = st.session_state.scenario
sc_mult = _scenario_multiplier(scenario)

headline = PAGE_HEADLINES.get(active, "")
if headline and not st.session_state.show_business_case:
    st.markdown(f'<div class="page-headline">{headline}</div>', unsafe_allow_html=True)


# ----------------------------------------------------------------------------
# BUSINESS CASE
# ----------------------------------------------------------------------------
if st.session_state.show_business_case and st.session_state.selected_initiative_for_bc:
    initiative_name = st.session_state.selected_initiative_for_bc
    st.subheader(f"Business Case: {initiative_name}")
    if st.button("← Back to Initiative Status", key="back_to_init_status"):
        st.session_state.show_business_case = False
        st.session_state.selected_initiative_for_bc = None
        st.rerun()

    driver_page = INITIATIVE_TO_DRIVER.get(initiative_name, "Unknown")
    scope = C.DRIVER_SCOPES.get(driver_page, "Scope 3")
    details = next((d for d in ALL_INITIATIVES if d["name"] == initiative_name), None)

    if details:
        description = _initiative_description(initiative_name, driver_page)
        score = calc.effort_composite(details["effort"])
        band = _effort_label(score)
        duration = details["end"] - details["start"] + 1

        st.markdown(
            f"**Driver:** {driver_page}  \n**Scope:** {scope}  \n"
            f"**Status:** {details['status']}  \n"
            f"**Timeline:** {details['start']}–{details['end']} ({duration} yrs)  \n"
            f"**Total impact:** {details['impact']:,.0f} tCO₂e  \n"
            f"**Annual impact:** {details['impact'] / duration:,.1f} tCO₂e/yr  \n"
            f"**Effort:** {score:.1f}/5 — **{band}**"
        )
        st.divider()
        st.markdown("### What this initiative does")
        st.info(description)

        st.markdown("### Why it reduces emissions")
        st.markdown(
            f"This initiative sits within the **{driver_page}** lever "
            f"({scope}). {C.DRIVER_DEFINITIONS.get(driver_page, '')}"
        )

        st.markdown("### Quantified benefit")
        b1, b2, b3 = st.columns(3)
        b1.metric("Total reduction", f"{details['impact']:,.0f} tCO₂e")
        b2.metric("Annual reduction", f"{details['impact'] / duration:,.1f} tCO₂e/yr")
        b3.metric("Share of lever impact", "modeled")
        st.caption(
            "Reduction is a Tier 3 modeled estimate against the 2021 baseline. "
            "It is not yet verified against supplier-specific or metered data."
        )

        st.markdown("### Implementation considerations")
        axes = calc.effort_axes_dict(details["effort"])
        eff_df = pd.DataFrame(
            [{"Dimension": k, "Score (1–5)": v, "Band": _effort_label(v)} for k, v in axes.items()]
        )
        st.dataframe(eff_df, use_container_width=True, hide_index=True)
        st.caption("Composite effort is the mean of the five dimensions above. 1 = low burden, 5 = high burden.")

        st.divider()
        if st.button(f"View {driver_page} details →", key="view_driver_from_bc"):
            st.session_state.current_page = driver_page
            st.session_state.show_business_case = False
            st.rerun()
    else:
        st.warning("Initiative details not found.")


# ----------------------------------------------------------------------------
# OVERVIEW
# ----------------------------------------------------------------------------
elif active == "Overview":
    st.subheader("Absolute emissions trajectory, 2021–2035")

    # ---- Portfolio-level figures (gauge is NOT affected by the market filter below)
    base_full = sum(M["lca_stages"].values())
    plan_full = _plan_series(scenario, 1.0)
    actual_full = _actual_series(plan_full, base_full)
    years = sorted(plan_full.keys())
    years_str = [str(y) for y in years]

    end_plan_full = plan_full[C.TARGET_YEAR]
    end_actual_full = actual_full[C.TARGET_YEAR]
    required_reduction = base_full - end_plan_full

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric(f"{C.BASELINE_YEAR} baseline", f"{base_full:,.0f} tCO₂e")
    k2.metric(f"{C.TARGET_YEAR} plan", f"{end_plan_full:,.0f} tCO₂e")
    k3.metric(f"{C.TARGET_YEAR} projected", f"{end_actual_full:,.0f} tCO₂e")
    k4.metric("Reduction vs baseline", f"−{(1 - end_actual_full / base_full) * 100:.1f}%")
    k5.metric("Boutiques (portfolio)", f"{sum(C.STORE_COUNTS.values())}")
    st.caption("Portfolio totals across all four markets. Scenario: " + scenario + f" (×{sc_mult:.2f}).")

    # ---- PROGRESS TRACKING: single gauge + initiative status outline
    st.markdown("### Progress Tracking")
    st.caption("Portfolio-wide, all four markets. Not affected by the market filter further down the page.")

    delivered = base_full - actual_full[C.CURRENT_YEAR]
    planned_to_date = base_full - plan_full[C.CURRENT_YEAR]
    progress_pct = (delivered / required_reduction * 100) if required_reduction else 0.0
    planned_pct = (planned_to_date / required_reduction * 100) if required_reduction else 0.0
    progress_pct = min(100.0, max(0.0, progress_pct))
    variance_pp = progress_pct - planned_pct
    on_track = variance_pp >= 0

    progress_col1, progress_col2 = st.columns([1, 1])

    with progress_col1:
        fig_gauge = go.Figure(go.Indicator(
            mode="gauge+number",
            value=progress_pct,
            number={"suffix": "%", "font": {"size": 34, "color": P["sage"]}},
            title={"text": f"Reduction delivered by {C.CURRENT_YEAR}<br><span style='font-size:0.75em;color:#6B6B6B;'>as % of the total 2021→2035 reduction needed</span>",
                   "font": {"size": 13}},
            gauge={
                "axis": {
                    "range": [0, 100], "tickwidth": 1, "tickcolor": P["grey"],
                    "tickmode": "array", "tickvals": [0, 25, 50, 75, 100],
                    "ticktext": ["0%", "25%", "50%", "75%", "100%"],
                },
                "bar": {"color": P["sage"], "thickness": 0.28},
                "bgcolor": "#FAF8F4", "borderwidth": 2, "bordercolor": P["grid"],
                "steps": [
                    {"range": [0, planned_pct * 0.8], "color": "#F7E4E4"},
                    {"range": [planned_pct * 0.8, planned_pct], "color": "#FBF0E2"},
                    {"range": [planned_pct, 100], "color": "#E8F4E8"},
                ],
                "threshold": {"line": {"color": P["gold"], "width": 5},
                              "thickness": 0.85, "value": planned_pct},
            },
        ))
        fig_gauge.update_layout(height=300, margin=dict(t=80, b=10, l=25, r=25),
                                paper_bgcolor="rgba(0,0,0,0)")
        st.plotly_chart(fig_gauge, use_container_width=True, key="progress_gauge")

        status_text = "✓ On track" if on_track else "⚠ Behind plan"
        status_color = P["green"] if on_track else P["oxblood"]
        st.markdown(
            f"<div class='status-pill'>"
            f"<div style='font-size:1.1rem;font-weight:600;color:{status_color};'>{status_text}</div>"
            f"<div style='font-size:0.78rem;color:#6B6B6B;margin-top:4px;'>"
            f"Delivered {progress_pct:.1f}% vs plan {planned_pct:.1f}% "
            f"({variance_pp:+.1f} percentage points)</div></div>",
            unsafe_allow_html=True,
        )

    with progress_col2:
        status_counts = {s: 0 for s in STATUS_ORDER}
        status_impact = {s: 0.0 for s in STATUS_ORDER}
        for d in ALL_INITIATIVES:
            s = d["status"]
            status_counts[s] = status_counts.get(s, 0) + 1
            status_impact[s] = status_impact.get(s, 0.0) + d["impact"]
        total_init = sum(status_counts.values())

        st.markdown("**Initiative pipeline by status**")
        status_df = pd.DataFrame({
            "Status": STATUS_ORDER,
            "Initiatives": [status_counts[s] for s in STATUS_ORDER],
            "% of initiatives": [f"{status_counts[s] / total_init * 100:.0f}%" for s in STATUS_ORDER],
            "Modeled impact (tCO₂e)": [round(status_impact[s], 0) for s in STATUS_ORDER],
        })
        st.dataframe(status_df, use_container_width=True, hide_index=True)
        st.caption(
            "'% of initiatives' is a **count share** of the pipeline — e.g. 37% means "
            "37% of all logged initiatives sit at that status. It is not a share of emissions."
        )
        if st.button("View Initiative Status Page", key="view_init_status"):
            st.session_state.current_page = "Initiative Status"
            st.rerun()

    # ---- Gauge legend
    st.markdown(
        f"""
        <div class="gauge-legend">
        <b>How to read the gauge</b><br>
        • <b>0%</b> — no reduction delivered; still emitting the full {C.BASELINE_YEAR} baseline of
          <b>{base_full:,.0f} tCO₂e/yr</b>.<br>
        • <b>100%</b> — the {C.TARGET_YEAR} target is reached: emissions down to
          <b>{end_plan_full:,.0f} tCO₂e/yr</b>, i.e. <b>{required_reduction:,.0f} tCO₂e</b> of annual
          reduction removed.<br>
        • <b>The large number ({progress_pct:.1f}%)</b> — the share of that
          {required_reduction:,.0f} tCO₂e reduction already delivered
          ({delivered:,.0f} tCO₂e as at {C.CURRENT_YEAR}). It counts <b>every initiative with a modeled
          effect to date — both 'Acted' and 'In progress'</b> — not just completed items.<br>
        • <b>Gold marker ({planned_pct:.1f}%)</b> — where the committed pathway says we should be
          in {C.CURRENT_YEAR}.<br>
        • <b>Green zone</b> — at or ahead of plan. <b>Amber</b> — slightly behind. <b>Red</b> — materially behind.
        </div>
        """,
        unsafe_allow_html=True,
    )

    # ---- MARKET FILTER (relocated: below gauge, above the bar chart)
    st.divider()
    country_filter = st.multiselect(
        "Markets in scope — applies to all charts below",
        options=C.MARKETS, default=C.MARKETS, key="countries_ov",
    ) or C.MARKETS

    cov = calc.coverage_factor(country_filter)
    base_v = base_full * cov
    plan_series = _plan_series(scenario, cov)
    actual_series = _actual_series(plan_series, base_v)
    end_plan_v = plan_series[C.TARGET_YEAR]
    end_actual_v = actual_series[C.TARGET_YEAR]
    drv_cum = _driver_cumulative_for_scenario(scenario, country_filter)
    intensity = calc.calc_intensity_metrics(country_filter, list(C.STORE_ARCHETYPES.keys()))

    f1, f2, f3, f4 = st.columns(4)
    f1.metric("Baseline in scope", f"{base_v:,.0f} tCO₂e")
    f2.metric(f"{C.TARGET_YEAR} projected in scope", f"{end_actual_v:,.0f} tCO₂e")
    f3.metric("Reduction vs baseline", f"−{(1 - end_actual_v / base_v) * 100:.1f}%" if base_v else "—")
    f4.metric("Boutiques in scope", f"{intensity['total_stores']}")
    st.caption(
        f"{intensity['total_stores']} boutiques · {intensity['total_m2']:,.0f} m² · "
        f"{', '.join(country_filter)} · {cov * 100:.0f}% of portfolio emissions"
    )

    # ---- VIEW SELECTOR (5 views)
    mode_labels = ["Trajectory", "Monthly detail", "Cumulative by driver",
                   "Variance vs plan", "Baseline vs 2035"]
    mode_keys = ["trajectory", "detail", "cumulative", "variance", "baseline_2035"]
    if st.session_state.get("view_mode") not in mode_keys:
        st.session_state.view_mode = "trajectory"
    if "detail_year" not in st.session_state:
        st.session_state.detail_year = C.TARGET_YEAR

    st.radio(
        "Chart view", mode_labels,
        index=mode_keys.index(st.session_state.view_mode),
        horizontal=True, key="view_widget", label_visibility="collapsed",
        on_change=lambda: st.session_state.update(
            view_mode=mode_keys[mode_labels.index(st.session_state.view_widget)]
        ),
    )
    view = st.session_state.view_mode

    # ---------------- VIEW 1: TRAJECTORY (bars only) ----------------
    if view == "trajectory":
        st.markdown("#### Annual emissions vs the committed pathway")

        ahead_y, behind_y, cdata = [], [], []
        for y in years:
            a, p = actual_series[y], plan_series[y]
            is_ahead = a <= p + 1e-9
            ahead_y.append(a if is_ahead else None)
            behind_y.append(None if is_ahead else a)
            cdata.append([p, p - a])

        hover = (
            "<b>%{x}</b><br>"
            "Actual / forecast: %{y:,.0f} tCO₂e<br>"
            "Plan: %{customdata[0]:,.0f} tCO₂e<br>"
            "Reduction beyond plan: %{customdata[1]:+,.0f} tCO₂e"
            "<extra></extra>"
        )
        fig = go.Figure()
        fig.add_trace(go.Bar(
            x=years_str, y=ahead_y, name="At or ahead of plan",
            marker_color=P["green"], marker_line_color="white", marker_line_width=0.5,
            customdata=cdata, hovertemplate=hover,
        ))
        fig.add_trace(go.Bar(
            x=years_str, y=behind_y, name="Behind plan",
            marker_color=P["oxblood"], marker_line_color="white", marker_line_width=0.5,
            customdata=cdata, hovertemplate=hover,
        ))
        fig.add_vline(x=str(C.CURRENT_YEAR), line_width=2, line_dash="dot", line_color=P["bronze"])
        fig.add_annotation(
            x=str(C.CURRENT_YEAR), y=1.02, yref="paper",
            text=f"Now ({C.CURRENT_YEAR})", showarrow=False,
            font=dict(size=11, color=P["bronze"]), yanchor="bottom",
        )
        fig.update_layout(
            height=CHART_HEIGHT, barmode="stack", bargap=0.25,
            margin=CHART_MARGIN, hovermode="x unified",
            plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
            xaxis=dict(title="Year", type="category", fixedrange=True),
            yaxis=dict(title="Annual emissions (tCO₂e / yr)", gridcolor=P["grid"],
                       tickformat=",.0f", fixedrange=True),
            legend=dict(title="Performance vs plan", orientation="h",
                        y=-0.18, x=0.5, xanchor="center"),
        )
        st.caption(
            "**Reading this chart** — each bar is total annual emissions for the selected markets. "
            "**Green** = at or below the committed pathway for that year; **red** = above it. "
            "Hover any bar to see the plan value and the gap. Bars left of the dotted line are "
            "actuals; to the right they are forecast. No secondary axis."
        )
        bar_event = _safe_plotly(fig, key="ov_bar")
        clicked = _clicked_value(bar_event, "ov_bar", field="x")
        try:
            clicked_int = int(clicked) if clicked is not None else None
        except (ValueError, TypeError):
            clicked_int = None
        if clicked_int and clicked_int in plan_series:
            st.session_state.detail_year = clicked_int
            st.session_state.view_mode = "detail"
            st.rerun()

    # ---------------- VIEW 2: MONTHLY DETAIL ----------------
    elif view == "detail":
        st.markdown("#### Monthly reduction detail by driver")
        st.radio(
            "Year", years,
            index=years.index(st.session_state.detail_year) if st.session_state.detail_year in years else 0,
            key="year_widget",
            on_change=lambda: st.session_state.update(detail_year=st.session_state.year_widget),
            horizontal=True, label_visibility="collapsed",
        )
        detail_year = st.session_state.detail_year
        if detail_year == C.BASELINE_YEAR:
            st.info(f"{detail_year} is the baseline year — no reductions to show.")
        else:
            drv_annual = _driver_annual_for_scenario(scenario, country_filter)
            rows = []
            for drv, yearly in drv_annual.items():
                annual = yearly.get(detail_year, 0.0) * DELIVERY_UPLIFT
                if annual <= 0:
                    continue
                pattern = C.MONTHLY_PATTERNS.get(drv, [1.0] * 12)
                tot = sum(pattern) or 12.0
                for m_idx, p in enumerate(pattern):
                    rows.append({"Month": C.MONTH_LABELS[m_idx], "Driver": drv,
                                 "tCO2e": annual * p / tot})
            if not rows:
                st.info(f"No reductions modeled for {detail_year}.")
            else:
                m_df = pd.DataFrame(rows)
                fig_m = px.bar(
                    m_df, x="Month", y="tCO2e", color="Driver",
                    color_discrete_map=C.DRIVER_COLORS,
                    category_orders={"Month": C.MONTH_LABELS},
                )
                fig_m.update_layout(
                    height=CHART_HEIGHT, margin=dict(t=40, b=180, l=10, r=10),
                    barmode="stack", bargap=0.20,
                    legend=dict(title="Driver", orientation="h", y=-0.35, x=0.5,
                                xanchor="center", font=dict(size=9)),
                    xaxis=dict(title="Month", fixedrange=True),
                    yaxis=dict(title=f"Reduction in {detail_year} (tCO₂e / month)",
                               gridcolor=P["grid"], tickformat=",.1f", fixedrange=True),
                    plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                )
                st.caption(
                    "Each bar is one month; coloured segments show which driver delivered the "
                    "reduction. Seasonality reflects trading and campaign calendars."
                )
                _safe_plotly(fig_m, key="ov_monthly", selection=False)

    # ---------------- VIEW 3: CUMULATIVE BY DRIVER ----------------
    elif view == "cumulative":
        st.markdown("#### Driver mix by year — share of each year's reduction")
        drv_annual = _driver_annual_for_scenario(scenario, country_filter)
        stack_rows = []
        for y in years:
            total_y = sum(drv_annual.get(d, {}).get(y, 0.0) for d in C.INITIATIVES)
            if total_y <= 0:
                continue
            for drv in C.INITIATIVES:
                amt = drv_annual.get(drv, {}).get(y, 0.0)
                if amt > 0:
                    stack_rows.append({"Year": str(y), "Driver": drv, "tCO2e": amt})
        if stack_rows:
            stack_df = pd.DataFrame(stack_rows)
            fig_st = px.bar(stack_df, x="Year", y="tCO2e", color="Driver",
                            color_discrete_map=C.DRIVER_COLORS, barmode="relative")
            fig_st.update_layout(
                height=CHART_HEIGHT, margin=dict(t=40, b=200, l=10, r=10),
                barnorm="percent", bargap=0.15,
                xaxis=dict(title="Year", type="category", fixedrange=True),
                yaxis=dict(title="% of that year's reduction", gridcolor=P["grid"],
                           range=[0, 100], fixedrange=True),
                legend=dict(title="Driver", orientation="h", y=-0.40, x=0.5,
                            xanchor="center", font=dict(size=9)),
                plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
            )
            st.caption(
                "Every bar is normalised to 100% — this shows the **mix** of levers, not the "
                "absolute tonnage. Use the Trajectory or Variance view for volumes."
            )
            _safe_plotly(fig_st, key="ov_cum", selection=False)
        else:
            st.info("No driver-level reductions in scope.")

    # ---------------- VIEW 4: VARIANCE VS PLAN (stacked by driver) ----------------
    elif view == "variance":
        st.markdown("#### Where the outperformance comes from — cumulative reduction beyond plan")
        st.caption(
            "Each segment is the extra reduction one driver has delivered **on top of** the "
            "committed pathway, cumulated from 2021. Above zero = ahead of plan."
        )

        cum_by_driver = _driver_cum_reduction_by_year(scenario, country_filter)
        var_rows = []
        for y in years:
            if y == C.BASELINE_YEAR:
                continue
            for drv in C.DRIVER_TO_STAGE:
                extra = cum_by_driver.get(drv, {}).get(y, 0.0) * (DELIVERY_UPLIFT - 1.0)
                if extra > 0.01:
                    var_rows.append({
                        "Year": str(y), "Driver": drv, "Extra reduction (tCO₂e)": extra,
                        "Phase": "Actual" if y <= C.CURRENT_YEAR else "Forecast",
                    })

        if var_rows:
            var_df = pd.DataFrame(var_rows)
            fig_var = px.bar(
                var_df, x="Year", y="Extra reduction (tCO₂e)", color="Driver",
                color_discrete_map=C.DRIVER_COLORS, barmode="stack",
                hover_data={"Phase": True},
            )
            fig_var.add_hline(y=0, line_width=2, line_color=P["grey"],
                              annotation_text="Committed pathway (zero variance)",
                              annotation_position="bottom right",
                              annotation_font_size=10)
            fig_var.add_vline(x=str(C.CURRENT_YEAR), line_width=2, line_dash="dot",
                              line_color=P["bronze"])
            fig_var.add_annotation(
                x=str(C.CURRENT_YEAR), y=1.02, yref="paper",
                text=f"Now ({C.CURRENT_YEAR})", showarrow=False,
                font=dict(size=11, color=P["bronze"]), yanchor="bottom",
            )
            fig_var.update_layout(
                height=CHART_HEIGHT + 60, margin=dict(t=40, b=200, l=10, r=10),
                bargap=0.20, hovermode="x unified",
                xaxis=dict(title="Year", type="category", fixedrange=True),
                yaxis=dict(title="Cumulative reduction beyond plan (tCO₂e)",
                           gridcolor=P["grid"], tickformat=",.0f", fixedrange=True),
                legend=dict(title="Driver (origin of variance)", orientation="h",
                            y=-0.32, x=0.5, xanchor="center", font=dict(size=9)),
                plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
            )
            st.plotly_chart(fig_var, use_container_width=True, key="ov_variance")

            extra_now = var_df.loc[var_df["Year"] == str(C.CURRENT_YEAR), "Extra reduction (tCO₂e)"].sum()
            extra_2035 = var_df.loc[var_df["Year"] == str(C.TARGET_YEAR), "Extra reduction (tCO₂e)"].sum()
            v1, v2, v3 = st.columns(3)
            v1.metric(f"Extra reduction to {C.CURRENT_YEAR}", f"{extra_now:,.0f} tCO₂e")
            v2.metric(f"Extra reduction by {C.TARGET_YEAR}", f"{extra_2035:,.0f} tCO₂e")
            v3.metric("Status", "On track" if on_track else "Behind plan")

            st.caption(
                "**Reading this chart** — the zero line is the committed pathway. Bar height is "
                "how far ahead of it we are, and each colour attributes that gap to a driver. "
                "Bars grow because the benefit is cumulative. Left of the dotted line = actual, "
                "right = forecast."
            )

            with st.expander("Show the variance table"):
                pivot = var_df.pivot_table(index="Year", columns="Driver",
                                           values="Extra reduction (tCO₂e)", aggfunc="sum").fillna(0.0)
                pivot["Total"] = pivot.sum(axis=1)
                st.dataframe(pivot.round(1), use_container_width=True)
        else:
            st.info("No variance to display for the selected markets.")

    # ---------------- VIEW 5: BASELINE VS 2035 BY SCOPE ----------------
    else:
        st.markdown("#### 2021 baseline vs 2035 target — side by side by scope")
        scope_base, scope_end = _scope_baseline_and_2035(scenario, cov)
        comp_rows = []
        for s in SCOPE_ORDER:
            if scope_base.get(s, 0.0) <= 0 and scope_end.get(s, 0.0) <= 0:
                continue
            comp_rows.append({"Scope": s, "Period": f"{C.BASELINE_YEAR} baseline", "tCO₂e": scope_base[s]})
            comp_rows.append({"Scope": s, "Period": f"{C.TARGET_YEAR} target (plan)", "tCO₂e": scope_end[s]})

        comp_df = pd.DataFrame(comp_rows)
        fig_comp = px.bar(
            comp_df, x="Scope", y="tCO₂e", color="Period", barmode="group",
            color_discrete_map={f"{C.BASELINE_YEAR} baseline": P["oxblood"],
                                f"{C.TARGET_YEAR} target (plan)": P["green"]},
            category_orders={"Scope": SCOPE_ORDER},
            text="tCO₂e",
        )
        fig_comp.update_traces(texttemplate="%{text:,.0f}", textposition="outside",
                               hovertemplate="<b>%{x}</b><br>%{fullData.name}: %{y:,.0f} tCO₂e<extra></extra>")
        fig_comp.update_layout(
            height=CHART_HEIGHT, margin=dict(t=40, b=90, l=10, r=10), bargap=0.25, bargroupgap=0.1,
            xaxis=dict(title="Emissions scope", fixedrange=True),
            yaxis=dict(title="Annual emissions (tCO₂e / yr)", gridcolor=P["grid"],
                       tickformat=",.0f", fixedrange=True),
            legend=dict(title="", orientation="h", y=-0.15, x=0.5, xanchor="center"),
            plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
        )
        st.plotly_chart(fig_comp, use_container_width=True, key="ov_baseline_2035")

        tot_b = sum(scope_base.values())
        tot_e = sum(scope_end.values())
        c1, c2, c3, c4 = st.columns(4)
        c1.metric(f"{C.BASELINE_YEAR} baseline", f"{tot_b:,.0f} tCO₂e")
        c2.metric(f"{C.TARGET_YEAR} plan", f"{tot_e:,.0f} tCO₂e")
        c3.metric(f"{C.TARGET_YEAR} projected", f"{end_actual_v:,.0f} tCO₂e")
        c4.metric("Plan reduction", f"−{(1 - tot_e / tot_b) * 100:.1f}%" if tot_b else "—")
        st.caption(
            "Red bars = 2021 baseline; green bars = the 2035 committed target. "
            "Scope 1 is refrigerants, Scope 2 is purchased electricity, Scope 3 covers "
            "capital goods, VM, freight, packaging and end-of-life. "
            "'Projected' includes the modeled delivery outperformance and is therefore below plan."
        )

    # ---- DRIVER CONTRIBUTION DRILL-DOWN
    st.divider()
    st.markdown("### Cumulative contribution by driver, 2021–2035")
    c_df = pd.DataFrame(sorted(drv_cum.items(), key=lambda x: -x[1]),
                        columns=["Driver", "tCO2e"]).reset_index(drop=True)
    c_df = c_df[c_df["tCO2e"] > 0]
    if c_df.empty:
        st.info("No driver contribution for the selected markets.")
    else:
        c_df["Scope"] = c_df["Driver"].map(C.DRIVER_SCOPES)
        if "selected_initiative" not in st.session_state:
            st.session_state.selected_initiative = "— Select —"

        fig_p = go.Figure(data=[go.Pie(
            labels=c_df["Driver"].tolist(), values=c_df["tCO2e"].tolist(), hole=0.45,
            marker=dict(colors=[C.DRIVER_COLORS.get(d, P["grey"]) for d in c_df["Driver"]],
                        line=dict(color="white", width=2)),
            customdata=c_df["Driver"].tolist(), textinfo="label+percent",
            textposition="outside", sort=False, direction="clockwise", automargin=True,
            hovertemplate="<b>%{label}</b><br>%{value:,.1f} tCO₂e (%{percent})<extra></extra>",
        )])
        fig_p.update_layout(
            height=640, showlegend=True, margin=dict(t=30, b=180, l=20, r=20),
            legend=dict(orientation="h", y=-0.30, x=0.5, xanchor="center", font=dict(size=10)),
        )
        st.caption("Share of total planned reduction by lever, for the selected markets. Click a slice to drill down.")
        pie_event = _safe_plotly(fig_p, key="ov_pie")

        opts = ["— Select —"] + c_df["Driver"].tolist()
        idx = opts.index(st.session_state.selected_initiative) if st.session_state.selected_initiative in opts else 0
        st.selectbox(
            "Or select a driver to drill down", opts, index=idx, key="pie_select",
            on_change=lambda: st.session_state.update(selected_initiative=st.session_state.pie_select),
        )
        clicked_drv = _clicked_pie_driver(pie_event, "ov_pie")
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
                scope_class = (
                    "scope-1" if "Scope 1" in scope and "Scope 2" not in scope
                    else "scope-2" if "Scope 2" in scope and "Scope 1" not in scope
                    else "scope-3"
                )
                st.markdown(f'<span class="scope-badge {scope_class}">{scope}</span>', unsafe_allow_html=True)
            with btn_col:
                if st.button("Clear", key="clear_drill"):
                    st.session_state.selected_initiative = "— Select —"
                    st.rerun()
            st.markdown(f"**Definition:** {definition}  \n**Scope:** {scope} — {scope_def}")

            dd = DD.cumulative_drill_down(selected_driver, country_filter)
            dd_total = dd.get("total", 0.0) * sc_mult
            st.caption(f"**Cumulative 2021–2035** · Total: **{dd_total:,.1f} tCO₂e**")
            ap_weights = M["action_plans"].get(selected_driver, {})
            if ap_weights:
                st.markdown("#### Strategy attribution")
                ap_df = pd.DataFrame(
                    [{"Strategy": s, "tCO2e": dd_total * w, "Share %": w * 100.0}
                     for s, w in ap_weights.items()]
                ).sort_values("tCO2e", ascending=True).reset_index(drop=True)
                fig_ap = px.bar(ap_df, x="tCO2e", y="Strategy", orientation="h")
                fig_ap.update_traces(
                    text=ap_df["tCO2e"].round(1), texttemplate="%{text:,.1f}",
                    textposition="outside",
                    marker_color=C.DRIVER_COLORS.get(selected_driver, P["oxblood"]),
                )
                fig_ap.update_layout(
                    height=max(240, 60 + 45 * len(ap_df)), showlegend=False,
                    xaxis=dict(title="tCO₂e attributed", gridcolor=P["grid"], tickformat=",.1f"),
                    yaxis=dict(categoryorder="total ascending", title=""),
                    plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                )
                st.plotly_chart(fig_ap, use_container_width=True, key="dd_action_plan")
        else:
            st.info("Click a slice of the pie (or use the selector above) to drill down.")


# ----------------------------------------------------------------------------
# INITIATIVE STATUS
# ----------------------------------------------------------------------------
elif active == "Initiative Status":
    st.subheader("Portfolio-Wide Initiative Tracking")
    st.caption(
        "All initiatives grouped by status. **Acted** = delivered · **In progress** = underway · "
        "**Opportunity** = identified, not started. 'View Category' opens the driver page; "
        "'View' opens the business case."
    )
    st.caption(
        "**Effort bands:** Low ≤ 2.0 / 5 · Medium 2.1 – 3.4 / 5 · High ≥ 3.5 / 5. "
        "Composite of capital cost, operational disruption, supplier readiness, brand risk and regulatory pressure."
    )

    status_filter = st.multiselect(
        "Filter by status", options=STATUS_ORDER, default=STATUS_ORDER, key="init_status_filter",
    )

    for status in STATUS_ORDER:
        if status not in status_filter:
            continue
        items = [d for d in ALL_INITIATIVES if d["status"] == status]
        if not items:
            continue
        st.markdown(f"### {status} ({len(items)} initiatives)")
        for d in items:
            name, driver = d["name"], d["driver"]
            with st.container():
                st.markdown('<div class="initiative-card">', unsafe_allow_html=True)
                col1, col2, col3 = st.columns([3, 1, 1])
                with col1:
                    st.markdown(f"**{name}**")
                    st.caption(_initiative_description(name, driver))
                    st.caption(
                        f"**Driver:** {driver} · **Scope:** {C.DRIVER_SCOPES.get(driver, 'Scope 3')} "
                        f"· **Timeline:** {d['start']}–{d['end']}"
                    )
                    cw = C.COUNTRY_WEIGHTS.get(driver, {})
                    in_scope = [c for c, w in cw.items() if w > 0.1]
                    st.caption(f"**Lead markets:** {', '.join(in_scope) if in_scope else 'All markets'}")
                with col2:
                    score = calc.effort_composite(d["effort"])
                    band = _effort_label(score)
                    st.metric("Impact", f"{d['impact']:,.0f} t")
                    st.metric("Effort", f"{score:.1f}/5", delta=f"{band} effort", delta_color="off")
                with col3:
                    if st.button("View Category →", key=f"view_cat_{name}"):
                        st.session_state.current_page = driver
                        st.rerun()
                    if st.button("View", key=f"view_bc_{name}"):
                        st.session_state.selected_initiative_for_bc = name
                        st.session_state.show_business_case = True
                        st.rerun()
                st.markdown('</div>', unsafe_allow_html=True)


# ----------------------------------------------------------------------------
# CIRCULARITY
# ----------------------------------------------------------------------------
elif active == "Circularity":
    st.subheader("Physical circularity metrics")
    fc1, fc2 = st.columns(2)
    with fc1:
        country_filter = st.multiselect("Markets in scope", options=C.MARKETS,
                                        default=C.MARKETS, key="countries_circ") or C.MARKETS
    with fc2:
        archetype_filter = st.multiselect(
            "Store archetypes in scope", options=list(C.STORE_ARCHETYPES.keys()),
            default=list(C.STORE_ARCHETYPES.keys()), key="archetypes",
        ) or list(C.STORE_ARCHETYPES.keys())

    circ = calc.calc_circularity_metrics(country_filter, archetype_filter, sc_mult)
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Material Circularity Rate (2035)", f"{circ['material_circularity_rate_pct']:.1f}%")
    k2.metric("Asset Retention Rate (2035)", f"{circ['asset_retention_rate_pct']:.1f}%")
    k3.metric("Diversion (2035)", f"{circ['diversion_tonnes']:,.1f} t")
    k4.metric("Landfill (2035)", f"{circ['landfill_tonnes']:,.1f} t")

    st.info(
        "**Linkage to carbon:** mass diverted here reduces the 'End of life' (Scope 3, Cat 5) "
        "and 'Store fit-out & construction' (Scope 3, Cat 2) emissions on the Overview and LCA Index pages."
    )
    st.divider()
    st.markdown("### Material mass in scope")
    mass_data = pd.DataFrame({
        "Stream": ["Fixtures", "VM assets", "Packaging"],
        "Tonnes": [circ["fixture_mass_tonnes"], circ["vm_mass_tonnes"], circ["packaging_mass_tonnes"]],
    })
    c_a, c_b = st.columns(2)
    with c_a:
        fig_mass = px.bar(mass_data, x="Stream", y="Tonnes", text="Tonnes",
                          color_discrete_sequence=[P["sage"]])
        fig_mass.update_traces(texttemplate="%{text:,.1f}", textposition="outside")
        fig_mass.update_layout(height=380, title="Total material mass by stream (tonnes)",
                               showlegend=False, plot_bgcolor="rgba(0,0,0,0)",
                               paper_bgcolor="rgba(0,0,0,0)")
        st.plotly_chart(fig_mass, use_container_width=True, key="circ_mass")
    with c_b:
        div_df = pd.DataFrame({"Treatment": ["Diverted", "Landfill"],
                               "Tonnes": [circ["diversion_tonnes"], circ["landfill_tonnes"]]})
        fig_div = px.pie(div_df, names="Treatment", values="Tonnes", hole=0.55,
                         color_discrete_sequence=[P["sage"], P["oxblood"]])
        fig_div.update_traces(textinfo="label+percent")
        fig_div.update_layout(height=380,
                              title=f"End-of-life split ({circ['diversion_rate_pct']:.1f}% diversion)")
        st.plotly_chart(fig_div, use_container_width=True, key="circ_div")


# ----------------------------------------------------------------------------
# LCA INDEX
# ----------------------------------------------------------------------------
elif active == "LCA Index":
    st.subheader("End-to-end lifecycle and value chain")
    lca_countries = st.multiselect("Markets in scope (LCA view)", options=C.MARKETS,
                                   default=C.MARKETS, key="lca_countries") or C.MARKETS
    cov = calc.coverage_factor(lca_countries)
    profile = _scaled_stage_profile(sc_mult)
    stage_base = {k: v * cov for k, v in M["lca_stages"].items()}
    stage_2035 = {k: v * (1 - profile.get(k, {}).get(C.TARGET_YEAR, 0.0))
                  for k, v in stage_base.items()}

    st.markdown("### Five value-chain stages")
    ribbon_cols = st.columns(len(VALUE_CHAIN))
    for i, stage in enumerate(VALUE_CHAIN):
        stage_em = sum(stage_base.get(s, 0.0) for s in stage["lca_stages"])
        stage_pl = sum(stage_2035.get(s, 0.0) for s in stage["lca_stages"])
        red_pct = (1 - stage_pl / stage_em) * 100 if stage_em else 0.0
        lca_list = "<br>· ".join(stage["lca_stages"])
        with ribbon_cols[i]:
            st.markdown(
                f'<div class="vc-stage"><div class="title">{stage["title"]}</div>'
                f'<div class="desc">{stage["desc"]}</div>'
                f'<div class="metric">{stage_em:,.1f} tCO₂e</div>'
                f'<div class="sub">baseline · planned 2035: {stage_pl:,.1f} (−{red_pct:.1f}%)</div>'
                f'<div class="driver">Contains LCA stage(s):<br>· {lca_list}</div></div>',
                unsafe_allow_html=True,
            )


# ----------------------------------------------------------------------------
# DRIVER PAGES — headline (above) → subheader → driver dropdown → content
# ----------------------------------------------------------------------------
elif active in ["Circular fit-out redesign", "VM & seasonal reuse",
                "Energy & refrigerants", "Waste & packaging", "Logistics optimization"]:

    if active == "Circular fit-out redesign":
        st.subheader("Capital goods")
        st.caption(f"Item scope, initiatives and phasing. Scenario {scenario} (×{sc_mult:.2f}).")
        driver_pick = st.selectbox(
            "Driver in this category",
            ["All", "Circular fit-out redesign", "Modular & adaptable design", "Asset longevity & retention"],
            index=0, key="fitout_driver_pick",
        )
        opp_map = {
            "Circular fit-out redesign": C.FITOUT_OPPORTUNITIES,
            "Modular & adaptable design": C.MODULAR_OPPORTUNITIES,
            "Asset longevity & retention": C.LONGEVITY_OPPORTUNITIES,
        }
        if driver_pick == "All":
            current_opps = C.FITOUT_OPPORTUNITIES + C.MODULAR_OPPORTUNITIES + C.LONGEVITY_OPPORTUNITIES
            scope_key = "All Capital Goods Drivers"
        else:
            current_opps = opp_map[driver_pick]
            scope_key = driver_pick
        suffix = f"cap_{driver_pick[:6]}"

    elif active == "VM & seasonal reuse":
        st.subheader("VM & seasonal reuse")
        st.caption(f"Highest-velocity carbon source. Scenario {scenario} (×{sc_mult:.2f}).")
        current_opps, scope_key, suffix = C.SEASONAL_OPPORTUNITIES, "VM & seasonal reuse", "vm"

    elif active == "Energy & refrigerants":
        st.subheader("Scope 1+2 — energy & refrigerants")
        st.caption(f"Item scope, initiatives and phasing. Scenario {scenario} (×{sc_mult:.2f}).")
        driver_pick = st.selectbox(
            "Driver in this category",
            ["All", "Renewable electricity transition", "Energy efficiency (LED/HVAC)", "Refrigerant management"],
            index=0, key="energy_driver_pick",
        )
        opp_map = {
            "Renewable electricity transition": C.RENEWABLE_OPPORTUNITIES,
            "Energy efficiency (LED/HVAC)": C.ENERGY_EFFICIENCY_OPPORTUNITIES,
            "Refrigerant management": C.REFRIGERANT_OPPORTUNITIES,
        }
        if driver_pick == "All":
            current_opps = (C.RENEWABLE_OPPORTUNITIES + C.ENERGY_EFFICIENCY_OPPORTUNITIES
                            + C.REFRIGERANT_OPPORTUNITIES)
            scope_key = "All Energy & Refrigerants Drivers"
        else:
            current_opps = opp_map[driver_pick]
            scope_key = driver_pick
        suffix = f"energy_{driver_pick[:6]}"

    elif active == "Waste & packaging":
        st.subheader("Waste & packaging")
        st.caption(f"Item scope, initiatives and phasing. Scenario {scenario} (×{sc_mult:.2f}).")
        driver_pick = st.selectbox(
            "Driver in this category", ["All", "Waste diversion", "Packaging circularity"],
            index=0, key="waste_driver_pick",
        )
        opp_map = {"Waste diversion": C.WASTE_OPPORTUNITIES,
                   "Packaging circularity": C.PACKAGING_OPPORTUNITIES}
        if driver_pick == "All":
            current_opps = C.WASTE_OPPORTUNITIES + C.PACKAGING_OPPORTUNITIES
            scope_key = "All Waste & Packaging Drivers"
        else:
            current_opps = opp_map[driver_pick]
            scope_key = driver_pick
        suffix = f"waste_{driver_pick[:6]}"

    else:
        st.subheader("Logistics optimization")
        st.caption(f"Freight and reverse-logistics scope. Scenario {scenario} (×{sc_mult:.2f}).")
        current_opps, scope_key, suffix = C.LOGISTICS_OPPORTUNITIES, "Logistics optimization", "log"

    country_filter = st.multiselect(
        "Markets in scope", options=C.MARKETS, default=C.MARKETS,
        key=f"{active.lower().replace(' ', '_')}_countries",
    ) or C.MARKETS

    render_opportunity_tab(current_opps, scope_key, country_filter, suffix, scenario)


# ----------------------------------------------------------------------------
# REGULATIONS
# ----------------------------------------------------------------------------
elif active == "Regulations":
    st.subheader("Regulations in scope")
    tab1, tab2 = st.tabs(["✅ In effect", "🔜 Future"])
    with tab1:
        reg_df = pd.DataFrame([r for r in C.REGULATIONS if str(r.get("status", "")).strip() == "In effect"])
        if not reg_df.empty:
            js = sorted(reg_df["jurisdiction"].unique().tolist())
            pick = st.multiselect("Filter by jurisdiction", options=js, default=js, key="reg_j_filter_1")
            st.dataframe(reg_df[reg_df["jurisdiction"].isin(pick)].reset_index(drop=True),
                         use_container_width=True, hide_index=True)
    with tab2:
        reg_df_f = pd.DataFrame([r for r in C.REGULATIONS if str(r.get("status", "")).strip() == "Future"])
        if not reg_df_f.empty:
            js_f = sorted(reg_df_f["jurisdiction"].unique().tolist())
            pick_f = st.multiselect("Filter by jurisdiction", options=js_f, default=js_f, key="reg_j_filter_2")
            st.dataframe(reg_df_f[reg_df_f["jurisdiction"].isin(pick_f)].reset_index(drop=True),
                         use_container_width=True, hide_index=True)


# ----------------------------------------------------------------------------
# DATA INPUTS
# ----------------------------------------------------------------------------
elif active == "Data Inputs":
    st.subheader("Data inputs — editable assumptions")
    st.caption("Edit any value below and click 'Apply to model'. Edits are session-only; use 'Reset model to defaults' in the sidebar to revert.")
    st.markdown("### LCA stage baselines (tCO₂e/yr)")
    lca_df = pd.DataFrame({
        "LCA stage": list(M["lca_stages"].keys()),
        "Baseline (tCO₂e)": [round(v, 1) for v in M["lca_stages"].values()],
    })
    edited_lca = st.data_editor(lca_df, num_rows="fixed", use_container_width=True, key="edit_lca")
    st.caption(f"Current total: {sum(M['lca_stages'].values()):,.0f} tCO₂e/yr")
    if st.button("Apply to model", type="primary", key="apply_model"):
        new_lca = {row["LCA stage"]: float(row["Baseline (tCO₂e)"]) for _, row in edited_lca.iterrows()}
        M["lca_stages"] = new_lca
        C.LCA_STAGES = new_lca
        _rebuild_derived()
        st.success("Model updated.")
        st.rerun()


# ----------------------------------------------------------------------------
# METHOD
# ----------------------------------------------------------------------------
elif active == "Method":
    st.subheader("About this draft")
    st.markdown(f"""
**Baseline framework:** 1.5°C-aligned retail pathway, {C.BASELINE_YEAR} base year.
**Targets applied:** −50% by 2030 · −70% by {C.TARGET_YEAR} · −90% by {C.LONG_TERM_YEAR}

**Boundary — in scope:** store infrastructure, VM, operations, and packaging.
**Boundary — out of scope:** sold merchandise (apparel, leather goods, watches/jewellery).

**Scenarios:** Low ×0.75 · Baseline ×1.00 · High ×1.20, applied to the stage reduction curves.

**Plan vs actual:** the *committed pathway* is built from the LCA stage reduction curves.
*Actual and forecast* emissions apply a delivery uplift of **×{DELIVERY_UPLIFT:.2f}** to the
reduction achieved — i.e. initiatives are modeled to deliver {(DELIVERY_UPLIFT - 1) * 100:.0f}%
more reduction than committed. This is what places the portfolio ahead of plan on the
Overview gauge and the Variance view.

**Progress gauge definition:** reduction delivered to date ÷ total reduction required between
{C.BASELINE_YEAR} and {C.TARGET_YEAR}. It includes all initiatives with a modeled effect to date,
not only those marked 'Acted'.
""")
    st.markdown("### Scope glossary")
    for scope, definition in C.SCOPE_DEFINITIONS.items():
        st.markdown(f"**{scope}** — {definition}")
    st.caption("Built with Streamlit + Plotly. All figures modeled — replace before external use.")
