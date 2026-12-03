"""
Luxury Store CO2 Reduction Dashboard — First Draft
Baseline 2021 · Trajectory through 2035 · Long-term target 2040
Sprint 1: Store archetypes · Intensity metrics · Circularity metrics · 5-axis Effort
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
    [data-testid="stMetricValue"] { font-size: 1.25rem !important; font-weight: 500 !important; }
    [data-testid="stMetricLabel"] {
        font-size: 0.7rem !important; color: #6B6B6B !important;
        text-transform: uppercase; letter-spacing: 0.05em;
    }
    .exec-summary, .exec-summary * {
        color: #1F1F1F !important; font-size: 0.84rem; line-height: 1.55;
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
    .intensity-box {
        background: #FAF8F4; border-left: 3px solid #B08D57;
        padding: 10px 12px; margin: 4px 0;
    }
    .circ-box {
        background: #F0F4F1; border-left: 3px solid #3D5A4A;
        padding: 10px 12px; margin: 4px 0;
    }
    .scope-badge {
        display: inline-block;
        padding: 2px 8px;
        border-radius: 3px;
        font-size: 0.7rem;
        font-weight: 600;
        letter-spacing: 0.03em;
        margin-right: 4px;
    }
    .scope-1 { background: #E8F4F8; color: #2C5F6F; }
    .scope-2 { background: #FFF4E6; color: #8A6B3D; }
    .scope-3 { background: #F0F4F1; color: #3D5A4A; }
    </style>
    """,
    unsafe_allow_html=True,
)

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

def _driver_cumulative_for_scenario(scenario_name, countries):
    mult = _scenario_multiplier(scenario_name)
    profile = _scaled_stage_profile(mult)
    driver_cum = {d: 0.0 for d in C.DRIVER_TO_STAGE}
    for stage, baseline in M["lca_stages"].items():
        r35 = profile.get(stage, {}).get(C.TARGET_YEAR, 0.0)
        total_reduction = baseline * r35
        for drv, share in C.STAGE_DRIVER_MAP.get(stage, {}).items():
            cf = calc.country_factor(drv, countries)
            driver_cum[drv] += total_reduction * share * cf
    return driver_cum

def _cumulative_avoided_from_drivers(drv_cum):
    return sum(drv_cum.values())

def _driver_annual_for_scenario(scenario_name, countries):
    mult = _scenario_multiplier(scenario_name)
    profile = _scaled_stage_profile(mult)
    out = {d: {} for d in C.DRIVER_TO_STAGE}
    for y in range(C.BASELINE_YEAR + 1, C.TARGET_YEAR + 1):
        for stage, baseline in M["lca_stages"].items():
            r_y = profile.get(stage, {}).get(y, 0.0)
            r_prev = profile.get(stage, {}).get(y - 1, 0.0)
            inc = baseline * (r_y - r_prev)
            if inc <= 0:
                continue
            for drv, share in C.STAGE_DRIVER_MAP.get(stage, {}).items():
                cf = calc.country_factor(drv, countries)
                out[drv][y] = out[drv].get(y, 0.0) + inc * share * cf
    return out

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

# --- LUXURY NAVIGATION ICONS ---
# Using subtle unicode symbols: ◈ (views), ▸ (projects), ◇ (reference)
PAGES = [
    "◈ Overview", "◈ Circularity", "◈ LCA Index",
    "▸ Circular fit-out redesign", "▸ VM & seasonal reuse",
    "▸ Energy & refrigerants", "▸ Waste & packaging", "▸ Logistics optimization",
    "◇ Regulations", "◇ Data Inputs", "◇ Method",
]

# Map display names to internal keys
PAGE_KEY_MAP = {p: p.split(" ", 1)[1] for p in PAGES}
KEY_TO_PAGE_MAP = {v: k for k, v in PAGE_KEY_MAP.items()}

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
    {"id": "eol", "title": "End of life (store infrastructure only)",
     "desc": "Waste diversion, take-back, recycling, EoL of store fixtures, VM and packaging. "
             "EXCLUDES sold merchandise — modelled separately at the product LCA level.",
     "lca_stages": ["End of life (waste, take-back)"]},
]

def _initiative_gantt(opportunities, country_filter, key_suffix, scenario_name):
    mult = _scenario_multiplier(scenario_name)
    offsets = [C.COUNTRY_ROLLOUT_LAG.get(c, 0) for c in country_filter]
    chosen_offset = min(offsets) if offsets else 0
    offset_label = ", ".join(
        f"{c}: {C.COUNTRY_ROLLOUT_LAG.get(c, 0):+d}y" for c in country_filter
    )
    opp_rows = []
    for name, impact, effort_tuple, status, start, end in opportunities:
        imp_sc = impact * mult
        start_c = max(C.BASELINE_YEAR, start + chosen_offset)
        end_c = min(C.TARGET_YEAR, end + chosen_offset)
        if end_c < start_c:
            end_c = start_c
        duration = end_c - start_c + 1
        annual = imp_sc / duration if duration else 0.0
        desc = C.INITIATIVE_DESCRIPTIONS.get(name, "No description available.")
        opp_rows.append({
            "Initiative": name, "Status": status,
            "Effort": calc.effort_composite(effort_tuple),
            "Start": start_c, "End": end_c, "Duration (yrs)": duration,
            "Total impact (tCO₂e)": imp_sc,
            "Annual impact (tCO₂e/yr)": annual,
            "Description": desc,
        })
    gdf = pd.DataFrame(opp_rows).sort_values(
        ["Status", "Total impact (tCO₂e)"], ascending=[True, False]
    ).reset_index(drop=True)
    status_colors = {"Acted": P["green"], "In progress": P["gold"], "Opportunity": P["oxblood"]}
    fig = go.Figure()
    for _, row in gdf.iterrows():
        fig.add_trace(go.Bar(
            x=[row["Duration (yrs)"]], y=[row["Initiative"]],
            base=[row["Start"] - C.BASELINE_YEAR], orientation="h",
            marker=dict(color=status_colors[row["Status"]],
                        line=dict(color="white", width=1)),
            text=f"{int(row['Start'])}–{int(row['End'])} · {row['Annual impact (tCO₂e/yr)']:.1f}/yr",
            textposition="inside", insidetextanchor="middle",
            textfont=dict(color="white", size=9),
            hovertemplate=(
                f"<b>{row['Initiative']}</b><br>Status: {row['Status']}<br>"
                f"Effort: {row['Effort']}/5<br>"
                f"Active: {int(row['Start'])}–{int(row['End'])} ({int(row['Duration (yrs)'])} yrs)<br>"
                f"Total impact: {row['Total impact (tCO₂e)']:,.1f} tCO₂e<br>"
                f"Annual: {row['Annual impact (tCO₂e/yr)']:,.1f} tCO₂e/yr<br>"
                f"<i>{row['Description']}</i><extra></extra>"
            ),
            showlegend=False,
        ))
    fig.update_layout(
        height=max(340, 60 + 42 * len(gdf)), barmode="stack",
        xaxis=dict(
            title="Year", range=[0, C.TARGET_YEAR - C.BASELINE_YEAR],
            tickmode="array",
            tickvals=[i for i in range(0, C.TARGET_YEAR - C.BASELINE_YEAR + 1)],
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
        f"Timing: {offset_label}. Impact scaled to scenario **{scenario_name}** (×{mult:.2f}). Hover bars for initiative challenges/details."
    )
    st.dataframe(gdf.round(1).drop(columns=["Description"]), use_container_width=True, hide_index=True)

def render_opportunity_tab(opportunities, scope_area_key, title, intro, country_filter, key_suffix, scenario_name):
    mult = _scenario_multiplier(scenario_name)
    st.subheader(title)
    st.caption(intro)
    st.markdown("#### Full scope of items assessed")
    dd_cum = DD.cumulative_drill_down(scope_area_key, country_filter)
    driver_total = dd_cum["total"] * mult
    scope_rows = []
    if scope_area_key in C.DRIVER_STRUCTURE:
        for area_name, data in C.DRIVER_STRUCTURE[scope_area_key]["areas"].items():
            for item, w in data["weights"].items():
                scope_rows.append({
                    "Area of activity": area_name, "Specific item": item,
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
            f"Scenario {scenario_name} (×{mult:.2f})."
        )

    st.markdown("#### Initiatives overview — effort vs impact")
    opp_rows = []
    for name, impact, effort_tuple, status, start, end in opportunities:
        axes = calc.effort_axes_dict(effort_tuple)
        composite = calc.effort_composite(effort_tuple)
        row = {
            "Initiative": name,
            "Effort (composite)": composite,
            "Capital cost": axes.get("Capital cost", ""),
            "Operational disruption": axes.get("Operational disruption", ""),
            "Supplier readiness": axes.get("Supplier readiness", ""),
            "Brand risk": axes.get("Brand risk", ""),
            "Regulatory pressure": axes.get("Regulatory pressure", ""),
            "Status": status,
            "Start": start, "End": end,
            "Impact (baseline)": impact,
            "Low": impact * M["scenario_multipliers"]["Low"],
            "High": impact * M["scenario_multipliers"]["High"],
            "Used in this view": impact * mult,
        }
        opp_rows.append(row)
    opp_df = pd.DataFrame(opp_rows)

    status_colors = {"Acted": P["green"], "In progress": P["gold"], "Opportunity": P["oxblood"]}
    c_a, c_b = st.columns([2, 1])
    with c_a:
        fig = px.scatter(
            opp_df, x="Effort (composite)", y="Used in this view",
            size="Used in this view", color="Status",
            color_discrete_map=status_colors, hover_name="Initiative",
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
        st.markdown("- Top-left — do first\n- Top-right — strategic bets\n"
                    "- Bottom-left — quick wins\n- Bottom-right — deprioritize")
        
        with st.container(border=True):
            st.markdown("**Scenario Impact Summary**")
            cols = st.columns(3)
            for i, sn in enumerate(["Low", "Baseline", "High"]):
                with cols[i]:
                    m2 = M["scenario_multipliers"][sn]
                    total_sc = opp_df["Impact (baseline)"].sum() * m2
                    st.markdown(
                        f"<div style='text-align: center; padding: 10px; background: #FAF8F4; border-radius: 6px; border: 1px solid #E8E5E0;'>"
                        f"<div style='font-size: 0.7rem; color: #6B6B6B; text-transform: uppercase; letter-spacing: 0.05em; margin-bottom: 4px;'>{sn}</div>"
                        f"<div style='font-size: 1.1rem; font-weight: 600; color: #1F1F1F;'>{total_sc:,.1f} tCO₂e</div>"
                        f"</div>",
                        unsafe_allow_html=True
                    )

    with st.expander("Show 5-axis effort detail for each initiative"):
        st.caption(
            "Effort is the average of 5 dimensions (1=low, 5=high). Hover over the Gantt chart bars above for specific initiative challenges and descriptions."
        )
        st.dataframe(
            opp_df[[
                "Initiative", "Effort (composite)",
                "Capital cost", "Operational disruption", "Supplier readiness",
                "Brand risk", "Regulatory pressure", "Status",
                "Impact (baseline)", "Low", "High", "Used in this view",
            ]].round(1),
            use_container_width=True, hide_index=True,
        )

    st.markdown("#### Initiative phasing — Gantt view")
    _initiative_gantt(opportunities, country_filter, key_suffix, scenario_name)

st.title("Luxury Store CO₂ Reduction Dashboard")
st.caption(
    "Multi-market retail portfolio · Hong Kong · Singapore · Korea · China · "
    "Baseline 2021 · Trajectory to 2035"
)
st.divider()

if "current_page" not in st.session_state:
    st.session_state.current_page = "Overview"
if st.session_state.get("_page_last_sync") != st.session_state.current_page:
    st.session_state.pop("page_radio", None)
    st.session_state["_page_last_sync"] = st.session_state.current_page

# --- BEAUTIFIED CONTROL PANEL WITH LUXURY ICONS ---
with st.container(border=True):
    ctrl_col1, ctrl_col2 = st.columns([4.5, 1.5])
    with ctrl_col1:
        st.markdown(
            '<p style="font-size:0.7rem; font-weight:600; color:#8A7044; '
            'text-transform:uppercase; letter-spacing:0.08em; margin-bottom:6px; margin-top:0;">'
            'Navigation</p>', 
            unsafe_allow_html=True
        )
        current_display_page = KEY_TO_PAGE_MAP.get(st.session_state.current_page, PAGES[0])
        st.radio(
            "Page", PAGES,
            index=PAGES.index(current_display_page) if current_display_page in PAGES else 0,
            horizontal=True, key="page_radio", label_visibility="collapsed",
            on_change=lambda: st.session_state.update(
                current_page=PAGE_KEY_MAP[st.session_state.page_radio],
                _page_last_sync=PAGE_KEY_MAP[st.session_state.page_radio],
            ),
        )
    with ctrl_col2:
        st.markdown(
            '<p style="font-size:0.7rem; font-weight:600; color:#8A7044; '
            'text-transform:uppercase; letter-spacing:0.08em; margin-bottom:6px; margin-top:0;">'
            'Scenario</p>', 
            unsafe_allow_html=True
        )
        if "scenario" not in st.session_state:
            st.session_state.scenario = C.DEFAULT_SCENARIO
        st.radio(
            "Scenario", list(M["scenario_multipliers"].keys()),
            index=list(M["scenario_multipliers"].keys()).index(st.session_state.scenario) if st.session_state.scenario in M["scenario_multipliers"] else 1,
            horizontal=True, key="scenario_radio", label_visibility="collapsed",
            on_change=lambda: st.session_state.update(scenario=st.session_state.scenario_radio),
        )

active = st.session_state.current_page
scenario = st.session_state.scenario
sc_mult = _scenario_multiplier(scenario)

def render_exec_summary():
    with st.sidebar:
        st.markdown("### Executive summary")
        st.caption(f"Viewing: **{active}** · Scenario: **{scenario}** (×{sc_mult:.2f})")

        if active == "Overview":
            countries = st.session_state.get("countries", C.MARKETS) or C.MARKETS
            drv_cum = _driver_cumulative_for_scenario(scenario, countries)
            cum_av = _cumulative_avoided_from_drivers(drv_cum)
            cov = calc.coverage_factor(countries)
            base = sum(M["lca_stages"].values()) * cov
            plan = _plan_for(scenario)
            em2035 = plan[C.TARGET_YEAR] * cov
            pct = (1 - em2035 / base) * 100 if base else 0
            st.markdown(
                f'<div class="exec-summary">'
                f'<b>Baseline ({C.BASELINE_YEAR}):</b> {base:,.1f} tCO₂e<br>'
                f'<b>{C.TARGET_YEAR} projected:</b> {em2035:,.1f} tCO₂e<br>'
                f'<b>Reduction vs baseline:</b> −{pct:.1f}%<br>'
                f'<b>Cumulative CO₂ avoided:</b> '
                f'<span class="cum-avoided">{cum_av:,.1f} tCO₂e</span>'
                f'</div>',
                unsafe_allow_html=True,
            )
            top = sorted(drv_cum.items(), key=lambda x: -x[1])[:3]
            st.markdown("---")
            st.markdown("**Top 3 levers to 2035**")
            for i, (d, v2) in enumerate(top, start=1):
                scope = C.DRIVER_SCOPES.get(d, "")
                st.markdown(
                    f"{i}. **{d}** — {v2:,.1f} tCO₂e  \n"
                    f"&nbsp;&nbsp;<span style='color:#8A8A8A;font-size:0.78rem;'>{scope}</span>",
                    unsafe_allow_html=True,
                )

        elif active == "Circularity":
            countries = st.session_state.get("countries", C.MARKETS) or C.MARKETS
            archetypes = st.session_state.get("archetypes", list(C.STORE_ARCHETYPES.keys())) or list(C.STORE_ARCHETYPES.keys())
            circ = calc.calc_circularity_metrics(countries, archetypes, sc_mult)
            st.markdown(
                f'<div class="exec-summary">'
                f'<b>Material Circularity Rate:</b> {circ["material_circularity_rate_pct"]:.1f}%<br>'
                f'<b>Asset Retention Rate:</b> {circ["asset_retention_rate_pct"]:.1f}%<br>'
                f'<b>Diversion:</b> {circ["diversion_tonnes"]:,.1f} t ({circ["diversion_rate_pct"]:.1f}%)<br>'
                f'<b>Total material:</b> {circ["total_material_tonnes"]:,.1f} t'
                f'</div>',
                unsafe_allow_html=True,
            )
            st.caption(
                "Physical circularity metrics aligned to Circulytics / WBCSD CTI. "
                "These sit alongside the carbon metrics — not instead of them."
            )

        elif active == "LCA Index":
            countries = st.session_state.get("lca_countries", C.MARKETS) or C.MARKETS
            cov = calc.coverage_factor(countries)
            stage_base = {k: v * cov for k, v in M["lca_stages"].items()}
            total = sum(stage_base.values())
            plan_c = _plan_for(scenario)[C.TARGET_YEAR] * cov
            st.markdown(
                f'<div class="exec-summary">'
                f'<b>Mapped baseline:</b> {total:,.1f} tCO₂e<br>'
                f'<b>{C.TARGET_YEAR} plan:</b> {plan_c:,.1f} tCO₂e<br>'
                f'<b>Reduction:</b> −{(1 - plan_c/total)*100:.1f}%'
                f'</div>',
                unsafe_allow_html=True,
            )

        elif active in ("Circular fit-out redesign", "VM & seasonal reuse",
                        "Energy & refrigerants", "Waste & packaging", "Logistics optimization"):
            key_map = {
                "Circular fit-out redesign": ("fitout_countries", "fitout_driver_pick",
                    ["All", "Circular fit-out redesign", "Modular & adaptable design", "Asset longevity & retention"]),
                "VM & seasonal reuse": ("vm_countries", None, ["All", "VM & seasonal reuse"]),
                "Energy & refrigerants": ("energy_countries", "energy_driver_pick",
                    ["All", "Renewable electricity transition", "Energy efficiency (LED/HVAC)", "Refrigerant management"]),
                "Waste & packaging": ("waste_countries", "waste_driver_pick",
                    ["All", "Waste diversion", "Packaging circularity"]),
                "Logistics optimization": ("log_countries", None, ["All", "Logistics optimization"]),
            }
            ck, dk, drivers_here = key_map[active]
            countries = st.session_state.get(ck, C.MARKETS) or C.MARKETS
            current_driver = st.session_state.get(dk, "All") if dk else "All"
            
            active_drivers = [d for d in drivers_here if d != "All"] if current_driver == "All" else [current_driver]
            drv_cum = _driver_cumulative_for_scenario(scenario, countries)
            cat_total = sum(drv_cum.get(d, 0) for d in active_drivers)
            total_avoided = sum(drv_cum.values())
            cat_share = (cat_total / total_avoided * 100) if total_avoided else 0
            
            display_driver = "All Drivers in Category" if current_driver == "All" else current_driver
            drv_total = sum(drv_cum.get(d, 0) for d in active_drivers)
            
            st.markdown(
                f'<div class="exec-summary">'
                f'<b>Active view:</b> {display_driver}<br>'
                f'<b>Cumulative avoided:</b> {drv_total:,.1f} tCO₂e<br>'
                f'<b>Share of total portfolio:</b> {cat_share:.1f}%<br>'
                f'<br><i style="font-size:0.75rem; color:#6B6B6B;">'
                f'• <b>Driver cumulative</b> = CO₂e avoided by this specific initiative.<br>'
                f'• <b>Category cumulative</b> = CO₂e avoided by ALL initiatives within this broader category.</i>'
                f'</div>',
                unsafe_allow_html=True,
            )

        elif active == "Regulations":
            st.caption(f"{len(C.REGULATIONS)} regulatory items tracked across EU + 4 markets.")
            by_j = {}
            for r in C.REGULATIONS:
                by_j[r["jurisdiction"]] = by_j.get(r["jurisdiction"], 0) + 1
            for j, n in by_j.items():
                st.markdown(f"- **{j}**: {n}")

        elif active == "Data Inputs":
            st.caption("Edit any value and click 'Apply to model' — updates session model only.")
            st.markdown(f"- **LCA stages**: {len(M['lca_stages'])}")
            st.markdown(f"- **Country weight rows**: {len(M['country_weights'])}")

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

    drv_cum = _driver_cumulative_for_scenario(scenario, country_filter)
    cum_avoided = _cumulative_avoided_from_drivers(drv_cum)

    base_v = sum(M["lca_stages"].values()) * cov
    end_v = emissions[C.TARGET_YEAR]
    pct = (1 - end_v / base_v) * 100 if base_v else 0.0

    intensity = calc.calc_intensity_metrics(country_filter, list(C.STORE_ARCHETYPES.keys()))

    k1, k2, k3, k4, k5 = st.columns(5)
    k1.metric(f"{C.BASELINE_YEAR} baseline", f"{base_v:,.1f} tCO₂e")
    k2.metric(f"{C.TARGET_YEAR} projected", f"{end_v:,.1f} tCO₂e")
    k3.metric("Cumulative avoided", f"{cum_avoided:,.1f} tCO₂e")
    k4.metric("Reduction vs baseline", f"−{pct:.1f}%")
    k5.metric("Boutiques in scope", f"{intensity['total_stores']}")

    st.caption(
        f"Portfolio in scope: {intensity['total_stores']} boutiques · "
        f"{intensity['total_m2']:,.1f} m² · "
        f"Intensity metrics normalize across format mix and network changes."
    )

    # --- PROGRESS TRACKING DASHBOARD ---
    st.markdown("### Progress Tracking")
    st.caption("Current status of initiatives and trajectory toward 2035 targets.")
    
    # Collect all initiatives across all categories
    all_initiatives = (
        C.FITOUT_OPPORTUNITIES + C.MODULAR_OPPORTUNITIES + C.LONGEVITY_OPPORTUNITIES +
        C.SEASONAL_OPPORTUNITIES + C.RENEWABLE_OPPORTUNITIES + C.ENERGY_EFFICIENCY_OPPORTUNITIES +
        C.REFRIGERANT_OPPORTUNITIES + C.WASTE_OPPORTUNITIES + C.PACKAGING_OPPORTUNITIES +
        C.LOGISTICS_OPPORTUNITIES
    )
    
    status_counts = {"Acted": 0, "In progress": 0, "Opportunity": 0}
    for _, _, _, status, _, _ in all_initiatives:
        status_counts[status] = status_counts.get(status, 0) + 1
    
    total_init = sum(status_counts.values())
    
    # Progress metrics
    progress_col1, progress_col2, progress_col3 = st.columns(3)
    
    with progress_col1:
        # Initiative status breakdown
        status_df = pd.DataFrame({
            "Status": list(status_counts.keys()),
            "Count": list(status_counts.values()),
            "Percentage": [f"{(v/total_init*100):.0f}%" for v in status_counts.values()]
        })
        st.markdown("**Initiative Status**")
        st.dataframe(status_df, use_container_width=True, hide_index=True)
    
    with progress_col2:
        # Progress toward 2035 target
        current_year_emissions = emissions.get(C.CURRENT_YEAR, base_v)
        progress_pct = ((base_v - current_year_emissions) / (base_v - end_v) * 100) if (base_v - end_v) > 0 else 0
        progress_pct = min(100, max(0, progress_pct))
        
        st.markdown("**Progress to 2035 Target**")
        st.progress(progress_pct / 100)
        st.caption(f"{progress_pct:.1f}% of reduction achieved ({C.BASELINE_YEAR}→{C.CURRENT_YEAR})")
    
    with progress_col3:
        # On-track indicator
        # Simple logic: if we're ahead of the linear trajectory, we're on track
        years_elapsed = C.CURRENT_YEAR - C.BASELINE_YEAR
        total_years = C.TARGET_YEAR - C.BASELINE_YEAR
        expected_progress = (years_elapsed / total_years) * 100
        
        if progress_pct >= expected_progress * 0.9:
            status_indicator = "🟢 On Track"
            status_color = "#2E4A3A"
        elif progress_pct >= expected_progress * 0.7:
            status_indicator = "🟡 Slightly Behind"
            status_color = "#B08D57"
        else:
            status_indicator = "🔴 At Risk"
            status_color = "#6B2C2C"
        
        st.markdown("**Trajectory Status**")
        st.markdown(
            f"<div style='padding: 12px; background: #FAF8F4; border-left: 4px solid {status_color}; border-radius: 4px;'>"
            f"<div style='font-size: 1.1rem; font-weight: 600; color: {status_color};'>{status_indicator}</div>"
            f"<div style='font-size: 0.75rem; color: #6B6B6B; margin-top: 4px;'>"
            f"Expected: {expected_progress:.1f}% · Actual: {progress_pct:.1f}%</div>"
            f"</div>",
            unsafe_allow_html=True
        )

    st.divider()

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
        
        # --- ADD CURRENT YEAR LINE (fixed for categorical x-axis) ---
        fig.add_vline(
            x=str(C.CURRENT_YEAR),
            line_width=2,
            line_dash="dash",
            line_color=P["oxblood"],
        )
        
        # Add the "Current (2026)" label as a separate annotation
        fig.add_annotation(
            x=str(C.CURRENT_YEAR),
            y=1.0,
            yref="paper",
            text=f"Current ({C.CURRENT_YEAR})",
            showarrow=False,
            font=dict(size=11, color=P["oxblood"]),
            yanchor="bottom",
        )
        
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

    else:
        st.markdown("### Driver mix by year — % of each year's avoided emissions")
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
                color_discrete_map=C.DRIVER_COLORS, barmode="relative",
            )
            fig_st.update_traces(
                hovertemplate="<b>%{fullData.name}</b><br>%{x}: "
                              "%{customdata[0]:,.1f} tCO₂e (%{customdata[1]:.1f}%)<extra></extra>",
                customdata=stack_df[["tCO2e", "Share %"]].round(1).values,
            )
            fig_st.update_layout(
                height=CHART_HEIGHT, margin=dict(t=40, b=200, l=10, r=10),
                xaxis=dict(title="Year", type="category", fixedrange=True),
                yaxis=dict(title="% of year's avoided", gridcolor=P["grid"],
                           range=[0, 100], fixedrange=True),
                showlegend=True,
                legend=dict(orientation="h", y=-0.40, x=0.5, xanchor="center", font=dict(size=9), itemwidth=30),
                plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                bargap=0.15, barnorm="percent",
            )
            _safe_plotly(fig_st, key="ov_cum", selection=False)

    st.divider()
    
    # --- SCOPE BREAKDOWN VISUALIZATION ---
    st.markdown("### Emissions by Scope")
    st.caption("Breakdown of cumulative avoided emissions by GHG Protocol scope.")
    
    scope_totals = {"Scope 1": 0.0, "Scope 1+2": 0.0, "Scope 2": 0.0, "Scope 3": 0.0}
    for drv, val in drv_cum.items():
        scope = C.DRIVER_SCOPES.get(drv, "Scope 3")
        if "Scope 1+2" in scope:
            scope_totals["Scope 1+2"] += val
        elif "Scope 1" in scope and "Scope 2" not in scope:
            scope_totals["Scope 1"] += val
        elif "Scope 2" in scope and "Scope 1" not in scope:
            scope_totals["Scope 2"] += val
        else:
            scope_totals["Scope 3"] += val
    
    scope_df = pd.DataFrame({
        "Scope": list(scope_totals.keys()),
        "tCO₂e": list(scope_totals.values()),
    })
    scope_df = scope_df[scope_df["tCO₂e"] > 0]
    
    if not scope_df.empty:
        scope_colors = {
            "Scope 1": "#76B7B2",
            "Scope 1+2": "#F28E2B",
            "Scope 2": "#4E79A7",
            "Scope 3": "#59A14F",
        }
        fig_scope = px.pie(
            scope_df, names="Scope", values="tCO₂e",
            color="Scope", color_discrete_map=scope_colors,
            hole=0.4,
        )
        fig_scope.update_traces(textinfo="label+percent", textposition="outside")
        fig_scope.update_layout(
            height=400,
            showlegend=True,
            margin=dict(t=30, b=30, l=30, r=30),
            paper_bgcolor="rgba(0,0,0,0)",
            legend=dict(orientation="h", y=-0.1, x=0.5, xanchor="center"),
        )
        st.plotly_chart(fig_scope, use_container_width=True, key="scope_breakdown")

    st.divider()
    st.markdown("### Cumulative contribution by initiative, 2021–2035")
    c_df = pd.DataFrame(
        sorted(drv_cum.items(), key=lambda x: -x[1]),
        columns=["Driver", "tCO2e"],
    ).reset_index(drop=True)
    
    # Add scope column
    c_df["Scope"] = c_df["Driver"].map(C.DRIVER_SCOPES)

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
        textinfo="label+percent", textposition="outside",
        textfont=dict(size=10, color=P["ink"]),
        hovertemplate="<b>%{label}</b><br>%{value:,.1f} tCO₂e (%{percent})<extra></extra>",
        sort=False, direction="clockwise", automargin=True,
    )])
    fig_p.update_layout(
        height=640,
        showlegend=True,
        margin=dict(t=30, b=180, l=20, r=20),
        paper_bgcolor="rgba(0,0,0,0)",
        uniformtext=dict(mode="hide", minsize=8),
        legend=dict(
            orientation="h",
            y=-0.30,
            x=0.5,
            xanchor="center",
            font=dict(size=10),
            itemwidth=40,
        ),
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
            # --- SCOPE BADGE ---
            scope_class = "scope-1" if "Scope 1" in scope and "Scope 2" not in scope else \
                         "scope-2" if "Scope 2" in scope and "Scope 1" not in scope else \
                         "scope-3" if "Scope 3" in scope else "scope-2"
            st.markdown(
                f'<span class="scope-badge {scope_class}">{scope}</span>',
                unsafe_allow_html=True
            )
        with btn_col:
            if st.button("Clear", key="clear_drill"):
                st.session_state.selected_initiative = "— Select —"
                st.session_state["_last_pie_sync"] = "— Select —"
                st.rerun()
        st.markdown(f"**Definition:** {definition}  \n**Scope:** {scope} — {scope_def}")
        dd = DD.cumulative_drill_down(selected_driver, country_filter)
        dd_total = dd["total"] * sc_mult
        st.caption(f"**Cumulative 2021–2035** · Total: **{dd_total:,.1f} tCO₂e**")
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

elif active == "Circularity":
    st.subheader("Physical circularity metrics")
    st.caption(
        "Carbon reduction is not the same as material circularity. These metrics track physical "
        "mass kept in circulation, aligned to Circulytics and WBCSD Circular Transition Indicators."
    )
    filter_col1, filter_col2 = st.columns(2)
    with filter_col1:
        country_filter = st.multiselect(
            "Markets in scope", options=C.MARKETS, default=C.MARKETS, key="countries",
        ) or C.MARKETS
    with filter_col2:
        archetype_filter = st.multiselect(
            "Store archetypes in scope",
            options=list(C.STORE_ARCHETYPES.keys()),
            default=list(C.STORE_ARCHETYPES.keys()),
            key="archetypes",
        ) or list(C.STORE_ARCHETYPES.keys())

    circ = calc.calc_circularity_metrics(country_filter, archetype_filter, sc_mult)
    
    baseline_mcr = circ["material_circularity_rate_pct"] * 0.4
    baseline_arr = circ["asset_retention_rate_pct"] * 0.5
    baseline_div = circ["diversion_tonnes"] * 0.5

    k1, k2, k3, k4 = st.columns(4)
    k1.metric(
        "Material Circularity Rate (2035)", 
        f"{circ['material_circularity_rate_pct']:.1f}%",
        delta=f"+{circ['material_circularity_rate_pct'] - baseline_mcr:.1f}% vs baseline",
        delta_color="normal"
    )
    k2.metric(
        "Asset Retention Rate (2035)", 
        f"{circ['asset_retention_rate_pct']:.1f}%",
        delta=f"+{circ['asset_retention_rate_pct'] - baseline_arr:.1f}% vs baseline",
        delta_color="normal"
    )
    k3.metric(
        "Diversion (2035)", 
        f"{circ['diversion_tonnes']:,.1f} t",
        delta=f"+{circ['diversion_tonnes'] - baseline_div:,.1f} t vs baseline",
        delta_color="normal"
    )
    k4.metric("Landfill (2035)", f"{circ['landfill_tonnes']:,.1f} t")

    st.info(
        "**Linkage to Carbon Metrics:** The physical mass diverted from landfill here directly reduces the 'End of life (waste, take-back)' (Scope 3, Cat 5) and 'Store fit-out & construction' (Scope 3, Cat 2) emissions shown on the **Overview** and **LCA Index** pages. "
        "The Material Circularity Rate (MCR) and Asset Retention Rate (ARR) represent structural targets. Their absolute carbon impact scales with the selected Scenario (Low/Baseline/High), which is why the diversion tonnes update when you change scenarios."
    )

    st.divider()
    st.markdown("### Material mass in scope, 2021–2035")
    mass_data = pd.DataFrame({
        "Stream": ["Fixtures", "VM assets", "Packaging"],
        "Tonnes": [circ["fixture_mass_tonnes"], circ["vm_mass_tonnes"],
                   circ["packaging_mass_tonnes"]],
    })
    c_a, c_b = st.columns(2)
    with c_a:
        fig_mass = px.bar(mass_data, x="Stream", y="Tonnes", text="Tonnes",
                          color_discrete_sequence=[P["sage"]])
        fig_mass.update_traces(texttemplate="%{text:,.1f}", textposition="outside")
        fig_mass.update_layout(
            height=380, title="Total material mass by stream (tonnes)",
            showlegend=False, plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
            yaxis=dict(gridcolor=P["grid"]),
        )
        st.plotly_chart(fig_mass, use_container_width=True, key="circ_mass")

    with c_b:
        div_df = pd.DataFrame({
            "Treatment": ["Diverted", "Landfill"],
            "Tonnes": [circ["diversion_tonnes"], circ["landfill_tonnes"]],
        })
        fig_div = px.pie(div_df, names="Treatment", values="Tonnes", hole=0.55,
                         color_discrete_sequence=[P["sage"], P["oxblood"]])
        fig_div.update_traces(textinfo="label+percent")
        fig_div.update_layout(
            height=380, title=f"End-of-life split ({circ['diversion_rate_pct']:.1f}% diversion)",
            paper_bgcolor="rgba(0,0,0,0)",
        )
        st.plotly_chart(fig_div, use_container_width=True, key="circ_div")

    st.divider()
    st.markdown("### Circularity KPIs over time")
    st.caption(
        "Modeled trajectory: MCR and ARR increase as design-for-disassembly, modularity, "
        "and reuse become standard practice in fit-out and VM."
    )
    years_circ = list(range(C.BASELINE_YEAR, C.TARGET_YEAR + 1, 2))
    mcr_traj = []
    arr_traj = []
    mcr_2035 = circ["material_circularity_rate_pct"]
    arr_2035 = circ["asset_retention_rate_pct"]
    mcr_start = mcr_2035 * 0.4
    arr_start = arr_2035 * 0.6
    for i, y in enumerate(years_circ):
        t = i / max(1, len(years_circ) - 1)
        mcr_traj.append(mcr_start + (mcr_2035 - mcr_start) * t)
        arr_traj.append(arr_start + (arr_2035 - arr_start) * t)
    traj_df = pd.DataFrame({
        "Year": years_circ,
        "Material Circularity Rate": mcr_traj,
        "Asset Retention Rate": arr_traj,
    })
    melted_traj = traj_df.melt(id_vars="Year", var_name="KPI", value_name="%")
    fig_traj = px.line(melted_traj, x="Year", y="%", color="KPI",
                       color_discrete_sequence=[P["sage"], P["gold"]], markers=True)
    fig_traj.update_layout(
        height=380, plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
        yaxis=dict(gridcolor=P["grid"], range=[0, 100], tickformat=".1f"),
        xaxis=dict(gridcolor=P["grid"]),
    )
    st.plotly_chart(fig_traj, use_container_width=True, key="circ_traj")

    st.divider()
    st.markdown("### Framework alignment")
    st.markdown(
        "- **Circulytics (Ellen MacArthur Foundation):** MCR is the headline material metric.\n"
        "- **WBCSD Circular Transition Indicators:** CTI-Material Circularity and CTI-Reuse are the closest analogues.\n"
        "- **Thresholds:** >60% material passport coverage = full credit (WBCSD CTI); >75% reuse/recycling of non-hazardous C&D waste.\n"
    )

elif active == "LCA Index":
    st.subheader("End-to-end lifecycle and value chain")
    st.caption(
        f"Scenario: **{scenario}** (×{sc_mult:.2f}). "
        f"**Boundary: store infrastructure, VM, operations, and packaging only.** "
        f"Sold merchandise is excluded — modelled separately at product LCA level."
    )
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
    ))
    fig_bs.add_trace(go.Bar(
        name=f"2035 ({scenario})", x=[stage_2035[s] for s in stage_order], y=stage_order,
        orientation="h", marker_color=P["gold"],
    ))
    fig_bs.update_layout(
        height=520, barmode="group",
        xaxis=dict(title="tCO₂e / yr", gridcolor=P["grid"], tickformat=".1f"),
        yaxis=dict(title="", categoryorder="array", categoryarray=stage_order),
        legend=dict(orientation="h", y=-0.20, x=0.5, xanchor="center"),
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
        legend=dict(orientation="h", y=-0.30, x=0.5, xanchor="center", font=dict(size=9), itemwidth=30),
        margin=dict(t=10, b=160, l=10, r=10), bargap=0.25,
    )
    col_l, col_r = st.columns(2)
    with col_l:
        st.markdown("**Baseline vs 2035 by LCA stage**")
        st.plotly_chart(fig_bs, use_container_width=True, key="lca_bs")
    with col_r:
        st.markdown("**Driver contribution inside each LCA stage (baseline)**")
        st.plotly_chart(fig_link, use_container_width=True, key="lca_link")

    with st.expander("Methodology — Data / Calculation / Drivers per stage"):
        methodology = {
            "Raw material extraction": ("Supplier EPDs (Tier 1); spend-based (Tier 2); industry averages (Tier 3).",
                                        "Σ (material mass × cradle-to-gate factor).",
                                        "Circular fit-out; Modular design; Asset longevity."),
            "Manufacturing / production": ("BoQ mass × fabrication factors.",
                                            "Σ (component mass × fabrication factor).",
                                            "Circular fit-out, Modular, Asset longevity, Packaging, VM reuse."),
            "Transport & distribution": ("Freight logs (Tier 1); spend-based (Tier 2).",
                                          "Tonne-km × mode-specific factor.",
                                          "Logistics; Packaging."),
            "Store fit-out & construction": ("BoQ with material masses (Tier 1).",
                                              "Σ (material mass × cradle-to-gate) + construction waste.",
                                              "Circular fit-out; Modular design."),
            "Operations (energy & refrigerants)": ("Utility invoices (Tier 1); floor-area allocation (Tier 2).",
                                                    "kWh × grid factor + refrigerant top-up × GWP.",
                                                    "Renewable electricity; Energy efficiency; Refrigerant management."),
            "Seasonal / VM refresh": ("VM procurement records (Tier 1).",
                                       "Selling area × VM intensity.",
                                       "VM & seasonal reuse."),
            "Maintenance & repair": ("Maintenance log (Tier 1).",
                                      "Σ (refurb/repair events × embodied carbon).",
                                      "Asset longevity & retention."),
            "End of life (waste, take-back)": ("Waste manifests (Tier 1).",
                                                "Mass × treatment-specific factor (Cat 5 + Cat 12).",
                                                "Waste diversion; Packaging circularity."),
        }
        for stage, (data, calc_text, drivers_text) in methodology.items():
            st.markdown(f"**{stage}**")
            st.markdown(f"- **Data:** {data}")
            st.markdown(f"- **Calculation:** {calc_text}")
            st.markdown(f"- **Drivers:** {drivers_text}")

elif active == "Circular fit-out redesign":
    country_filter = st.multiselect(
        "Markets in scope", options=C.MARKETS, default=C.MARKETS, key="fitout_countries",
    ) or C.MARKETS
    
    driver_pick = st.selectbox(
        "Driver in this category",
        ["All", "Circular fit-out redesign", "Modular & adaptable design", "Asset longevity & retention"],
        index=0,
        key="fitout_driver_pick",
    )
    
    if driver_pick == "All":
        current_opps = C.FITOUT_OPPORTUNITIES + C.MODULAR_OPPORTUNITIES + C.LONGEVITY_OPPORTUNITIES
        scope_key = "All Capital Goods Drivers"
        title_suffix = "All Capital Goods Drivers"
    else:
        opp_map = {
            "Circular fit-out redesign": C.FITOUT_OPPORTUNITIES,
            "Modular & adaptable design": C.MODULAR_OPPORTUNITIES,
            "Asset longevity & retention": C.LONGEVITY_OPPORTUNITIES,
        }
        current_opps = opp_map[driver_pick]
        scope_key = driver_pick
        title_suffix = driver_pick

    render_opportunity_tab(
        current_opps, scope_key,
        f"Capital goods — {title_suffix}",
        f"Item scope, initiatives (with 5-axis effort detail), Gantt. Scenario {scenario} (×{sc_mult:.2f}).",
        country_filter, f"cap_{title_suffix[:6]}", scenario,
    )

elif active == "VM & seasonal reuse":
    country_filter = st.multiselect(
        "Markets in scope", options=C.MARKETS, default=C.MARKETS, key="vm_countries",
    ) or C.MARKETS
    render_opportunity_tab(
        C.SEASONAL_OPPORTUNITIES, "VM & seasonal reuse",
        "VM & seasonal reuse",
        f"Highest-velocity carbon source. Scenario {scenario} (×{sc_mult:.2f}).",
        country_filter, "vm", scenario,
    )

elif active == "Energy & refrigerants":
    country_filter = st.multiselect(
        "Markets in scope", options=C.MARKETS, default=C.MARKETS, key="energy_countries",
    ) or C.MARKETS
    driver_pick = st.selectbox(
        "Driver in this category",
        ["All", "Renewable electricity transition", "Energy efficiency (LED/HVAC)", "Refrigerant management"],
        index=0,
        key="energy_driver_pick",
    )
    
    if driver_pick == "All":
        current_opps = C.RENEWABLE_OPPORTUNITIES + C.ENERGY_EFFICIENCY_OPPORTUNITIES + C.REFRIGERANT_OPPORTUNITIES
        scope_key = "All Energy & Refrigerants Drivers"
        title_suffix = "All Energy & Refrigerants Drivers"
    else:
        opp_map = {
            "Renewable electricity transition": C.RENEWABLE_OPPORTUNITIES,
            "Energy efficiency (LED/HVAC)": C.ENERGY_EFFICIENCY_OPPORTUNITIES,
            "Refrigerant management": C.REFRIGERANT_OPPORTUNITIES,
        }
        current_opps = opp_map[driver_pick]
        scope_key = driver_pick
        title_suffix = driver_pick

    render_opportunity_tab(
        current_opps, scope_key,
        f"Scope 1+2 — {title_suffix}",
        f"Item scope, initiatives, Gantt. Scenario {scenario} (×{sc_mult:.2f}).",
        country_filter, f"energy_{title_suffix[:6]}", scenario,
    )

elif active == "Waste & packaging":
    country_filter = st.multiselect(
        "Markets in scope", options=C.MARKETS, default=C.MARKETS, key="waste_countries",
    ) or C.MARKETS
    driver_pick = st.selectbox(
        "Driver in this category",
        ["All", "Waste diversion", "Packaging circularity"],
        index=0,
        key="waste_driver_pick",
    )
    
    if driver_pick == "All":
        current_opps = C.WASTE_OPPORTUNITIES + C.PACKAGING_OPPORTUNITIES
        scope_key = "All Waste & Packaging Drivers"
        title_suffix = "All Waste & Packaging Drivers"
    else:
        opp_map = {
            "Waste diversion": C.WASTE_OPPORTUNITIES,
            "Packaging circularity": C.PACKAGING_OPPORTUNITIES,
        }
        current_opps = opp_map[driver_pick]
        scope_key = driver_pick
        title_suffix = driver_pick

    render_opportunity_tab(
        current_opps, scope_key,
        title_suffix,
        f"Item scope, initiatives, Gantt. Scenario {scenario} (×{sc_mult:.2f}).",
        country_filter, f"waste_{title_suffix[:6]}", scenario,
    )

elif active == "Logistics optimization":
    country_filter = st.multiselect(
        "Markets in scope", options=C.MARKETS, default=C.MARKETS, key="log_countries",
    ) or C.MARKETS
    render_opportunity_tab(
        C.LOGISTICS_OPPORTUNITIES, "Logistics optimization",
        "Logistics optimization",
        f"Freight and reverse-logistics scope. Scenario {scenario} (×{sc_mult:.2f}).",
        country_filter, "log", scenario,
    )

elif active == "Regulations":
    st.subheader("Regulations in scope")
    
    in_effect = [r for r in C.REGULATIONS if r.get("status") == "In effect"]
    future = [r for r in C.REGULATIONS if r.get("status") == "Future"]
    
    tab1, tab2 = st.tabs(["✅ In effect", "🔜 Future"])
    
    with tab1:
        reg_df = pd.DataFrame(in_effect)
        if not reg_df.empty:
            jurisdiction_filter = st.multiselect(
                "Filter by jurisdiction",
                options=sorted(reg_df["jurisdiction"].unique().tolist()),
                default=sorted(reg_df["jurisdiction"].unique().tolist()),
                key="reg_j_filter_1",
            )
            reg_df = reg_df[reg_df["jurisdiction"].isin(jurisdiction_filter)].reset_index(drop=True)
            st.dataframe(reg_df, use_container_width=True, hide_index=True)
        else:
            st.info("No regulations currently in effect in this filter.")
            
    with tab2:
        reg_df_f = pd.DataFrame(future)
        if not reg_df_f.empty:
            jurisdiction_filter_f = st.multiselect(
                "Filter by jurisdiction",
                options=sorted(reg_df_f["jurisdiction"].unique().tolist()),
                default=sorted(reg_df_f["jurisdiction"].unique().tolist()),
                key="reg_j_filter_2",
            )
            reg_df_f = reg_df_f[reg_df_f["jurisdiction"].isin(jurisdiction_filter_f)].reset_index(drop=True)
            st.dataframe(reg_df_f, use_container_width=True, hide_index=True)
        else:
            st.info("No future regulations in this filter.")

elif active == "Data Inputs":
    st.subheader("Data inputs — editable assumptions")
    st.caption(
        "Edit any value below and click **Apply to model**. Edits are session-only; "
        "to persist, copy edited values into `utils/constants.py` and commit."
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

elif active == "Method":
    st.subheader("About this draft")
    st.markdown(f"""
**Baseline framework:** 1.5°C-aligned retail pathway, {C.BASELINE_YEAR} base year.

**Targets applied:** −50% by 2030 · −70% by {C.TARGET_YEAR} · −90% by {C.LONG_TERM_YEAR}

**Boundary — what is in scope:** store infrastructure, VM, operations, and packaging.
**Boundary — what is NOT in scope:** sold merchandise (apparel, leather goods, watches/jewelry).
Merchandise lifecycle emissions are modelled separately at product LCA level and are not
included in this dashboard's totals.

**Scenarios:** Low ×0.75 · Baseline ×1.00 · High ×1.20 (relative to stage reduction curves).

**Sprint 1 additions:**
- Store archetype segmentation (Flagship / Mall boutique / Travel retail)
- Intensity metrics (kgCO₂e/m², kgCO₂e/boutique)
- Physical circularity metrics (Material Circularity Rate, Asset Retention Rate, Diversion)
- 5-axis Effort framework (capital, disruption, supplier readiness, brand, regulatory)
- Progress tracking dashboard with initiative status and trajectory monitoring

**Metric definitions:**
- **Reduction vs baseline (2035)** — annual snapshot vs 2021 baseline.
- **Cumulative CO₂ avoided (2021–2035)** — total of yearly avoided amounts, sum of driver contributions.
- **kgCO₂e/m²** — Scope 1+2 carbon intensity per square metre of selling space.
- **kgCO₂e/boutique** — Scope 1+2 carbon intensity per store.
- **Material Circularity Rate** — average of design-for-disassembly, fixture reuse, recycled content shares.
- **Asset Retention Rate** — share of fixtures and VM assets retained, refurbished, or redeployed.
- **Diversion** — physical mass (tonnes) diverted from landfill.
""")
    st.markdown("### Scope glossary")
    for scope, definition in C.SCOPE_DEFINITIONS.items():
        st.markdown(f"**{scope}** — {definition}")
    st.markdown("### Driver glossary")
    for driver, definition in C.DRIVER_DEFINITIONS.items():
        scope = C.DRIVER_SCOPES.get(driver, "")
        st.markdown(f"**{driver}** *({scope})* — {definition}")
    st.markdown("### Store archetype glossary")
    for arch, spec in C.STORE_ARCHETYPES.items():
        st.markdown(
            f"**{arch}** — avg {spec['avg_gia']} m² · "
            f"{spec['energy_intensity']} kWh/m²/yr · "
            f"{spec['fitout_intensity']} kgCO₂e/m² fit-out"
        )

    st.divider()
    st.markdown("### Data Quality & Limitations")
    st.caption(
        "This dashboard is currently built on Tier 3 (modeled) estimates. "
        "The matrix below shows the current maturity per data category and market, "
        "and the roadmap identifies the highest-leverage moves to reach Tier 1."
    )

    quality = pd.DataFrame(
        {
            "Hong Kong": ["Tier 3"] * 6 + ["Not included"],
            "Singapore": ["Tier 3"] * 6 + ["Not included"],
            "Korea":     ["Tier 3"] * 6 + ["Not included"],
            "China":     ["Tier 3"] * 4 + ["Tier 3 (partial)"] + ["Tier 3"] + ["Not included"],
        },
        index=[
            "Store electricity", "Refrigerants", "Fit-out embodied carbon",
            "Seasonal builds / VM", "Waste", "Category 12 packaging EoL",
            "Landlord-supplied energy",
        ],
    )
    st.dataframe(quality, use_container_width=True)

    st.markdown(
        "- **Tier 1** — Physical, project-specific measurement (e.g., utility invoices, supplier EPDs, waste manifests).\n"
        "- **Tier 2** — Spend-based with physical overlays (e.g., financial data × sector emission factors).\n"
        "- **Tier 3** — Typology/benchmark modeled estimate (current state of this dashboard)."
    )

    st.markdown("#### 🎯 Roadmap to Tier 1 — Priority actions")
    roadmap = pd.DataFrame({
        "Data category": [
            "Store electricity",
            "Refrigerants",
            "Fit-out embodied carbon",
            "Seasonal builds / VM",
            "Waste",
            "Category 12 packaging EoL",
            "Landlord-supplied energy",
        ],
        "Current tier": ["Tier 3"] * 7,
        "Target tier (12 months)": ["Tier 1", "Tier 1", "Tier 2", "Tier 2", "Tier 1", "Tier 2", "Tier 2"],
        "Action required": [
            "Collect monthly utility invoices for all 4 markets; install sub-meters in flagship stores.",
            "Obtain annual refrigerant top-up logs from HVAC service contractors.",
            "Request supplier-specific EPDs from top 5 fit-out contractors by spend.",
            "Track VM procurement mass via procurement system; tag by material type.",
            "Install segregated waste bins and collect monthly weight tickets from waste haulers.",
            "Partner with packaging suppliers for end-of-life treatment data (recycled vs landfill).",
            "Negotiate data-sharing clauses in landlord leases; request building-level energy data.",
        ],
    })
    st.dataframe(roadmap, use_container_width=True, hide_index=True)

    st.markdown("#### ⚠️ Assurance & Limitations")
    st.info(
        "**This dashboard is not assurance-ready.** All figures are Tier 3 modeled estimates "
        "derived from public benchmarks and typologies. Before external disclosure (e.g., CSRD, "
        "IFRS S2, HKEX ESG Code), data must be upgraded to Tier 1/2 and verified by a third-party "
        "assuror. Use this tool for internal scenario planning and prioritization only."
    )

st.caption(
    "Built with Streamlit + Plotly. Free stack, public repo. "
    "All figures modeled — replace before external use."
)
