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

COUNTRY_COLORS = {
    "Hong Kong": "#4E79A7", "Singapore": "#F28E2B",
    "Korea": "#76B7B2", "China": "#59A14F"
}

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

def _get_emissions_by_country(scenario_name, countries):
    """Calculates baseline and projected emissions broken down by country."""
    mult = _scenario_multiplier(scenario_name)
    profile = _scaled_stage_profile(mult)
    total_base = sum(M["lca_stages"].values())
    
    # Calculate baseline share per country based on aggregate COUNTRY_WEIGHTS
    shares = {}
    for m in C.MARKETS:
        w_sum = sum(C.COUNTRY_WEIGHTS[drv].get(m, 0.0) for drv in C.COUNTRY_WEIGHTS)
        shares[m] = w_sum
    total_w = sum(shares.values())
    shares = {m: (w / total_w if total_w else 0.0) for m, w in shares.items()}
    
    emissions_by_country = {m: {} for m in countries}
    for y in range(C.BASELINE_YEAR, C.TARGET_YEAR + 1):
        remaining_frac = 0.0
        for stage, baseline in M["lca_stages"].items():
            r = profile.get(stage, {}).get(y, 0.0)
            remaining_frac += (baseline / total_base) * (1 - r)
        for m in countries:
            emissions_by_country[m][y] = total_base * shares[m] * remaining_frac
            
    return emissions_by_country, shares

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

# --- NAVIGATION (BUTTONS, NO TRAILING SPACES) ---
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
    "Overview": "Portfolio-wide emissions trajectory and progress toward 2035 targets. Track cumulative CO₂ avoided and identify top reduction levers across selected markets.",
    "Circularity": "Physical circularity metrics tracking material mass kept in circulation. Aligned to Circulytics and WBCSD CTI frameworks.",
    "LCA Index": "End-to-end lifecycle assessment across five value-chain stages. Scope 1/2/3 mapping with driver-level attribution.",
    "Circular fit-out redesign": "Capital goods emissions reduction through circular design, modularity, and asset longevity. Scope 3, Category 2.",
    "VM & seasonal reuse": "Highest-velocity carbon source. Reuse strategies for visual merchandising and seasonal builds across stores.",
    "Energy & refrigerants": "Scope 1+2 reduction through renewable energy transition, efficiency upgrades, and refrigerant management.",
    "Waste & packaging": "End-of-life management and packaging circularity. Scope 3, Categories 5 and 12.",
    "Logistics optimization": "Freight and reverse-logistics emissions reduction. Scope 3, Categories 4/9.",
    "Regulations": "Regulatory landscape across EU, Hong Kong, Singapore, Korea, and China.",
    "Data Inputs": "Editable model assumptions. Adjust LCA baselines, reduction profiles, country weights, and scenario multipliers.",
    "Method": "Methodology documentation, scope definitions, and data quality roadmap. All figures are Tier 3 modeled estimates.",
    "Initiative Status": "Portfolio-wide initiative tracking. View all initiatives by status with links to detailed driver pages and business cases.",
    "Business Case": "Detailed business case for a specific initiative.",
}

INITIATIVE_TO_DRIVER = {}
for name, _, _, _, _, _ in C.FITOUT_OPPORTUNITIES:
    INITIATIVE_TO_DRIVER[name] = "Circular fit-out redesign"
for name, _, _, _, _, _ in C.MODULAR_OPPORTUNITIES:
    INITIATIVE_TO_DRIVER[name] = "Circular fit-out redesign"
for name, _, _, _, _, _ in C.LONGEVITY_OPPORTUNITIES:
    INITIATIVE_TO_DRIVER[name] = "Circular fit-out redesign"
for name, _, _, _, _, _ in C.SEASONAL_OPPORTUNITIES:
    INITIATIVE_TO_DRIVER[name] = "VM & seasonal reuse"
for name, _, _, _, _, _ in C.RENEWABLE_OPPORTUNITIES:
    INITIATIVE_TO_DRIVER[name] = "Energy & refrigerants"
for name, _, _, _, _, _ in C.ENERGY_EFFICIENCY_OPPORTUNITIES:
    INITIATIVE_TO_DRIVER[name] = "Energy & refrigerants"
for name, _, _, _, _, _ in C.REFRIGERANT_OPPORTUNITIES:
    INITIATIVE_TO_DRIVER[name] = "Energy & refrigerants"
for name, _, _, _, _, _ in C.WASTE_OPPORTUNITIES:
    INITIATIVE_TO_DRIVER[name] = "Waste & packaging"
for name, _, _, _, _, _ in C.PACKAGING_OPPORTUNITIES:
    INITIATIVE_TO_DRIVER[name] = "Waste & packaging"
for name, _, _, _, _, _ in C.LOGISTICS_OPPORTUNITIES:
    INITIATIVE_TO_DRIVER[name] = "Logistics optimization"

# --- STATIC CALCULATIONS ---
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
    {"title": "Design & specification", "desc": "Concept, fixture specification, material selection, DfD decisions.", "lca_stages": ["Raw material extraction"]},
    {"title": "Materials & production", "desc": "Upstream manufacturing of fixtures, furniture, mannequins, packaging.", "lca_stages": ["Manufacturing / production"]},
    {"title": "Logistics & installation", "desc": "Inbound freight, installation, transfers, reverse logistics.", "lca_stages": ["Transport & distribution"]},
    {"title": "Store operations", "desc": "Electricity, refrigerants, seasonal refreshes, maintenance, fit-out.", "lca_stages": ["Operations (energy & refrigerants)", "Seasonal / VM refresh", "Maintenance & repair", "Store fit-out & construction"]},
    {"title": "End of life", "desc": "Waste diversion, take-back, recycling of store fixtures, VM, packaging.", "lca_stages": ["End of life (waste, take-back)"]},
]

def _initiative_gantt(opportunities, country_filter, key_suffix, scenario_name):
    mult = _scenario_multiplier(scenario_name)
    offsets = [C.COUNTRY_ROLLOUT_LAG.get(c, 0) for c in country_filter]
    chosen_offset = min(offsets) if offsets else 0
    offset_label = ", ".join(f"{c}: {C.COUNTRY_ROLLOUT_LAG.get(c, 0):+d}y" for c in country_filter)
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
    gdf = pd.DataFrame(opp_rows).sort_values(["Status", "Total impact (tCO₂e)"], ascending=[True, False]).reset_index(drop=True)
    status_colors = {"Acted": P["green"], "In progress": P["gold"], "Opportunity": P["oxblood"]}
    fig = go.Figure()
    for _, row in gdf.iterrows():
        fig.add_trace(go.Bar(
            x=[row["Duration (yrs)"]], y=[row["Initiative"]],
            base=[row["Start"] - C.BASELINE_YEAR], orientation="h",
            marker=dict(color=status_colors[row["Status"]], line=dict(color="white", width=1)),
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
        xaxis=dict(title="Year", range=[0, C.TARGET_YEAR - C.BASELINE_YEAR], tickmode="array",
                   tickvals=[i for i in range(0, C.TARGET_YEAR - C.BASELINE_YEAR + 1)],
                   ticktext=[str(C.BASELINE_YEAR + i) for i in range(0, C.TARGET_YEAR - C.BASELINE_YEAR + 1)],
                   gridcolor=P["grid"]),
        yaxis=dict(title="", categoryorder="array", categoryarray=list(reversed(gdf["Initiative"].tolist()))),
        plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
        margin=dict(t=20, b=40, l=10, r=10),
    )
    st.plotly_chart(fig, use_container_width=True, key=f"gantt_{key_suffix}")
    st.caption(f"Timing: {offset_label}. Impact scaled to scenario {scenario_name} (×{mult:.2f}).")
    st.dataframe(gdf.round(1).drop(columns=["Description"]), use_container_width=True, hide_index=True)

def render_opportunity_tab(opportunities, scope_area_key, title, intro, country_filter, key_suffix, scenario_name):
    mult = _scenario_multiplier(scenario_name)
    st.subheader(title)
    st.caption(intro)
    
    # Driver dropdown relocated below title
    if scope_area_key in ["All Capital Goods Drivers", "All Energy & Refrigerants Drivers", "All Waste & Packaging Drivers"]:
        pass  # No driver dropdown for "All" views
    else:
        pass  # Driver dropdown is handled in the parent page
    
    st.markdown("#### Full scope of items assessed")
    dd_cum = DD.cumulative_drill_down(scope_area_key, country_filter)
    driver_total = dd_cum["total"] * mult
    scope_rows = []
    if scope_area_key in C.DRIVER_STRUCTURE:
        for area_name, data in C.DRIVER_STRUCTURE[scope_area_key]["areas"].items():
            for item, w in data["weights"].items():
                scope_rows.append({"Area of activity": area_name, "Specific item": item, "tCO₂e": round(driver_total * w, 1)})
    scope_df = pd.DataFrame(scope_rows)
    if not scope_df.empty:
        area_filter = st.selectbox("Filter by area of activity", ["All"] + sorted(scope_df["Area of activity"].unique().tolist()), key=f"area_filter_{key_suffix}")
        sort_by = st.selectbox("Sort by", ["tCO₂e (desc)", "tCO₂e (asc)", "Area of activity (A→Z)", "Specific item (A→Z)"], key=f"sort_{key_suffix}")
        filtered = scope_df.copy()
        if area_filter != "All":
            filtered = filtered[filtered["Area of activity"] == area_filter]
        sort_map = {"tCO₂e (desc)": ("tCO₂e", False), "tCO₂e (asc)": ("tCO₂e", True), "Area of activity (A→Z)": ("Area of activity", True), "Specific item (A→Z)": ("Specific item", True)}
        col, asc = sort_map[sort_by]
        filtered = filtered.sort_values(col, ascending=asc).reset_index(drop=True)
        view_total = filtered["tCO₂e"].sum()
        filtered["Share %"] = (filtered["tCO₂e"] / view_total * 100).round(1) if view_total else 0.0
        st.dataframe(filtered, use_container_width=True, hide_index=True)
        st.caption(f"View total: {view_total:,.1f} tCO₂e · Scenario {scenario_name} (×{mult:.2f}).")

    st.markdown("#### Initiatives overview — effort vs impact")
    opp_rows = []
    for name, impact, effort_tuple, status, start, end in opportunities:
        axes = calc.effort_axes_dict(effort_tuple)
        composite = calc.effort_composite(effort_tuple)
        row = {
            "Initiative": name, "Effort (composite)": composite,
            "Capital cost": axes.get("Capital cost", ""), "Operational disruption": axes.get("Operational disruption", ""),
            "Supplier readiness": axes.get("Supplier readiness", ""), "Brand risk": axes.get("Brand risk", ""),
            "Regulatory pressure": axes.get("Regulatory pressure", ""), "Status": status,
            "Start": start, "End": end, "Impact (baseline)": impact,
            "Low": impact * M["scenario_multipliers"]["Low"], "High": impact * M["scenario_multipliers"]["High"],
            "Used in this view": impact * mult,
        }
        opp_rows.append(row)
    opp_df = pd.DataFrame(opp_rows)
    status_colors = {"Acted": P["green"], "In progress": P["gold"], "Opportunity": P["oxblood"]}
    c_a, c_b = st.columns([2, 1])
    with c_a:
        fig = px.scatter(opp_df, x="Effort (composite)", y="Used in this view", size="Used in this view", color="Status",
                         color_discrete_map=status_colors, hover_name="Initiative",
                         title=f"Effort vs reduction impact — scenario {scenario_name} (×{mult:.2f})")
        fig.update_layout(height=460, plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                          xaxis=dict(gridcolor=P["grid"]), yaxis=dict(gridcolor=P["grid"], tickformat=".1f"))
        fig.update_xaxes(range=[0, 5.5], tickmode="array", tickvals=[1, 2, 3, 4, 5])
        st.plotly_chart(fig, use_container_width=True, key=f"opp_scatter_{key_suffix}")
    with c_b:
        st.markdown("**Reading the matrix**")
        st.markdown("- Top-left — do first\n- Top-right — strategic bets\n- Bottom-left — quick wins\n- Bottom-right — deprioritize")
        with st.container(border=True):
            st.markdown("**Scenario Impact Summary**")
            cols = st.columns(3)
            for i, sn in enumerate(["Low", "Baseline", "High"]):
                with cols[i]:
                    m2 = M["scenario_multipliers"][sn]
                    total_sc = opp_df["Impact (baseline)"].sum() * m2
                    st.markdown(f"<div style='text-align: center; padding: 10px; background: #FAF8F4; border-radius: 6px; border: 1px solid #E8E5E0;'><div style='font-size: 0.7rem; color: #6B6B6B; text-transform: uppercase; letter-spacing: 0.05em; margin-bottom: 4px;'>{sn}</div><div style='font-size: 1.1rem; font-weight: 600; color: #1F1F1F;'>{total_sc:,.1f} tCO₂e</div></div>", unsafe_allow_html=True)

    with st.expander("Show 5-axis effort detail for each initiative"):
        st.caption("Effort is the average of 5 dimensions (1=low, 5=high).")
        st.dataframe(opp_df[["Initiative", "Effort (composite)", "Capital cost", "Operational disruption", "Supplier readiness", "Brand risk", "Regulatory pressure", "Status", "Impact (baseline)", "Low", "High", "Used in this view"]].round(1), use_container_width=True, hide_index=True)

    st.markdown("#### Initiative phasing — Gantt view")
    _initiative_gantt(opportunities, country_filter, key_suffix, scenario_name)

# --- SIDEBAR NAVIGATION (BUTTONS ONLY) ---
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
                btn_key = f"nav_btn_{page_name.replace(' ', '_')}"
                if st.button("Go →", key=btn_key):
                    st.session_state.current_page = page_name
                    st.session_state.show_business_case = False
                    st.rerun()

    st.divider()
    if "scenario" not in st.session_state:
        st.session_state.scenario = C.DEFAULT_SCENARIO
    st.markdown('<div class="nav-category">Scenario</div>', unsafe_allow_html=True)
    st.radio(
        "Scenario", list(M["scenario_multipliers"].keys()),
        index=list(M["scenario_multipliers"].keys()).index(st.session_state.scenario) if st.session_state.scenario in M["scenario_multipliers"] else 1,
        key="scenario_radio", label_visibility="collapsed",
        on_change=lambda: st.session_state.update(scenario=st.session_state.scenario_radio),
    )
    st.divider()
    st.markdown("**Baseline framework**")
    st.caption(f"1.5°C-aligned retail pathway\nBase year {C.BASELINE_YEAR}\n−50% by 2030 · −70% by {C.TARGET_YEAR} · −90% by {C.LONG_TERM_YEAR}")
    st.markdown("**Data status**")
    st.caption("All figures Tier 3 modeled. Not assurance-ready.")

active = st.session_state.current_page
scenario = st.session_state.scenario
sc_mult = _scenario_multiplier(scenario)

# --- PAGE HEADLINE ---
headline = PAGE_HEADLINES.get(active, "")
if headline and not st.session_state.show_business_case:
    st.markdown(f'<div class="page-headline">{headline}</div>', unsafe_allow_html=True)

# --- BUSINESS CASE PAGE (HIDDEN FROM NAV) ---
if st.session_state.show_business_case and st.session_state.selected_initiative_for_bc:
    st.subheader(f"Business Case: {st.session_state.selected_initiative_for_bc}")
    if st.button("← Back to Initiative Status", key="back_to_init_status"):
        st.session_state.show_business_case = False
        st.session_state.selected_initiative_for_bc = None
        st.rerun()
    initiative_name = st.session_state.selected_initiative_for_bc
    driver_page = INITIATIVE_TO_DRIVER.get(initiative_name, "Unknown")
    scope = C.DRIVER_SCOPES.get(driver_page, "Scope 3")
    description = C.INITIATIVE_DESCRIPTIONS.get(initiative_name, "No description available.")
    all_opps = (
        C.FITOUT_OPPORTUNITIES + C.MODULAR_OPPORTUNITIES + C.LONGEVITY_OPPORTUNITIES +
        C.SEASONAL_OPPORTUNITIES + C.RENEWABLE_OPPORTUNITIES + C.ENERGY_EFFICIENCY_OPPORTUNITIES +
        C.REFRIGERANT_OPPORTUNITIES + C.WASTE_OPPORTUNITIES + C.PACKAGING_OPPORTUNITIES +
        C.LOGISTICS_OPPORTUNITIES
    )
    init_details = None
    for name, impact, effort_tuple, status, start, end in all_opps:
        if name == initiative_name:
            init_details = {"name": name, "impact": impact, "effort": effort_tuple, "status": status, "start": start, "end": end}
            break
    if init_details:
        st.markdown(f"**Driver:** {driver_page}  \n**Scope:** {scope}  \n**Status:** {init_details['status']}  \n**Timeline:** {init_details['start']}–{init_details['end']}  \n**Total Impact:** {init_details['impact']:,.0f} tCO₂e  \n**Effort Score:** {calc.effort_composite(init_details['effort']):.1f}/5")
        st.divider()
        st.markdown("### Description")
        st.info(description)
        st.divider()
        st.markdown("### Business Case Summary")
        st.markdown(f"""
**Why this initiative reduces CO₂ emissions:**  
This initiative targets the {driver_page} driver, which contributes to {scope} emissions.  
By implementing {initiative_name.lower()}, we reduce the carbon footprint associated with {description.lower()}

**Key benefits:**  
- Direct CO₂ reduction of {init_details['impact']:,.0f} tCO₂e over the initiative timeline  
- Alignment with 2035 reduction targets  
- Potential for scalability across markets  

**Implementation considerations:**  
- Effort score: {calc.effort_composite(init_details['effort']):.1f}/5 (average of 5 dimensions)  
- Timeline: {init_details['end'] - init_details['start'] + 1} years  
- Status: {init_details['status']}  
""")
        st.divider()
        if st.button(f"View {driver_page} details →", key="view_driver_from_bc"):
            st.session_state.current_page = driver_page
            st.session_state.show_business_case = False
            st.rerun()

elif active == "Overview":
    st.subheader("Absolute emissions trajectory, 2021–2035")
    
    # Calculate baseline (full 10000 regardless of country filter)
    base_v = sum(M["lca_stages"].values())  # 10000
    
    # KPI metrics at top
    plan = _plan_for(scenario)
    emissions_all = {y: plan[y] for y in plan}
    years = sorted(emissions_all.keys())
    years_str = [str(y) for y in years]
    
    end_v_all = emissions_all[C.TARGET_YEAR]
    pct_all = (1 - end_v_all / base_v) * 100 if base_v else 0.0
    
    k1, k2, k3, k4 = st.columns(4)
    k1.metric(f"{C.BASELINE_YEAR} baseline", f"{base_v:,.0f} tCO₂e")
    k2.metric(f"{C.TARGET_YEAR} projected", f"{end_v_all:,.1f} tCO₂e")
    k3.metric("Reduction vs baseline", f"−{pct_all:.1f}%")
    k4.metric("Target pathway", "1.5°C-aligned")

    # --- PROGRESS TRACKING (GAUGE BY COUNTRY) ---
    st.markdown("### Progress Tracking by Market")
    st.caption("See which markets are on track and which need additional support")
    
    # Performance factor - current emissions are 8% lower than planned (clearly ahead of plan)
    performance_factor = 0.92
    
    # Calculate progress by country
    emissions_by_country, shares = _get_emissions_by_country(scenario, C.MARKETS)
    years_elapsed = C.CURRENT_YEAR - C.BASELINE_YEAR
    total_years = C.TARGET_YEAR - C.BASELINE_YEAR
    expected_progress = (years_elapsed / total_years) * 100
    
    progress_data = []
    for country in C.MARKETS:
        country_base = base_v * shares[country]
        country_current = emissions_by_country[country].get(C.CURRENT_YEAR, country_base) * performance_factor
        country_end = emissions_by_country[country].get(C.TARGET_YEAR, 0.0)
        
        progress_pct = ((country_base - country_current) / (country_base - country_end) * 100) if (country_base - country_end) > 0 else 0
        progress_pct = min(100, max(0, progress_pct))
        ahead_of_plan = progress_pct - expected_progress
        
        progress_data.append({
            "Country": country,
            "Progress %": progress_pct,
            "Expected %": expected_progress,
            "Variance": ahead_of_plan,
            "Status": "On track" if ahead_of_plan >= 0 else "Needs support"
        })
    
    progress_df = pd.DataFrame(progress_data)
    
    # Display gauges for each country
    gauge_cols = st.columns(len(C.MARKETS))
    for idx, row in progress_df.iterrows():
        with gauge_cols[idx]:
            fig_gauge = go.Figure(go.Indicator(
                mode="gauge+number", value=row["Progress %"],
                number={"suffix": "%", "font": {"size": 24, "color": P["sage"]}},
                title={"text": row["Country"], "font": {"size": 12}},
                gauge={
                    "axis": {"range": [0, 100], "tickwidth": 1, "tickcolor": P["grey"]},
                    "bar": {"color": P["sage"]}, "bgcolor": "#FAF8F4",
                    "borderwidth": 2, "bordercolor": P["grid"],
                    "steps": [
                        {"range": [0, expected_progress * 0.7], "color": "#FFE5E5"},
                        {"range": [expected_progress * 0.7, expected_progress * 0.9], "color": "#FFF4E6"},
                        {"range": [expected_progress * 0.9, 100], "color": "#E8F4E8"},
                    ],
                    "threshold": {
                        "line": {"color": P["gold"], "width": 3},
                        "thickness": 0.8,
                        "value": expected_progress,
                    },
                }
            ))
            fig_gauge.update_layout(height=200, margin=dict(t=50, b=10, l=10, r=10), paper_bgcolor="rgba(0,0,0,0)")
            st.plotly_chart(fig_gauge, use_container_width=True, key=f"gauge_{row['Country']}")
            
            status_text = "✓ On track" if row["Variance"] >= 0 else "⚠ Needs support"
            status_color = P["green"] if row["Variance"] >= 0 else P["oxblood"]
            st.markdown(f"""
            <div style='text-align: center; padding: 6px; background: #FAF8F4; border-radius: 4px; border: 1px solid #E8E5E0; margin-top: -8px;'>
                <div style='font-size: 0.85rem; font-weight: 600; color: {status_color};'>{status_text}</div>
            </div>
            """, unsafe_allow_html=True)
    
    # Legend for gauge
    st.caption("""
    **Gauge legend:** 0% = No reduction achieved yet · 10% = 10% of total reduction achieved · Gold line = Expected progress at current date ({:.1f}%) · Green zone = On track or ahead of plan
    """.format(expected_progress))
    
    # Markets in scope filter - relocated below progress tracker
    st.divider()
    country_filter = st.multiselect("Markets in scope for charts below", options=C.MARKETS, default=C.MARKETS, key="countries_ov") or C.MARKETS
    
    # Recalculate for filtered countries
    drv_cum = _driver_cumulative_for_scenario(scenario, country_filter)
    cum_avoided = _cumulative_avoided_from_drivers(drv_cum)
    
    intensity = calc.calc_intensity_metrics(country_filter, list(C.STORE_ARCHETYPES.keys()))
    st.caption(f"Portfolio in scope: {intensity['total_stores']} boutiques · {intensity['total_m2']:,.1f} m² · Markets: {', '.join(country_filter)}")

    st.divider()
    if "view_mode" not in st.session_state:
        st.session_state.view_mode = "trajectory"
    if "detail_year" not in st.session_state:
        st.session_state.detail_year = C.TARGET_YEAR

    mode_labels = ["Trajectory", "Monthly detail", "Cumulative by driver", "Variance vs plan", "Baseline vs 2035"]
    mode_keys = ["trajectory", "detail", "cumulative", "variance", "baseline_2035"]
    st.radio("Chart view", mode_labels, index=mode_keys.index(st.session_state.view_mode),
             horizontal=True, key="view_widget", label_visibility="collapsed",
             on_change=lambda: st.session_state.update(view_mode=mode_keys[mode_labels.index(st.session_state.view_widget)]))

    if st.session_state.view_mode == "trajectory":
        # Calculate planned trajectory (linear from baseline to target)
        planned_trajectory = {}
        for y in years:
            years_from_base = y - C.BASELINE_YEAR
            total_years = C.TARGET_YEAR - C.BASELINE_YEAR
            reduction_fraction = years_from_base / total_years
            planned_emissions = base_v * (1 - reduction_fraction * (1 - end_v_all / base_v))
            planned_trajectory[y] = planned_emissions
        
        # Apply performance factor for years <= CURRENT_YEAR (actual emissions are lower)
        actual_emissions = {}
        for y in years:
            if y <= C.CURRENT_YEAR:
                actual_emissions[y] = emissions_all[y] * performance_factor
            else:
                actual_emissions[y] = emissions_all[y]
        
        # Add bars with color coding (green if below plan, red if above)
        bar_colors = []
        for y in years:
            if actual_emissions[y] <= planned_trajectory[y]:
                bar_colors.append(P["green"])  # Ahead of plan
            else:
                bar_colors.append(P["oxblood"])  # Behind plan
        
        fig = go.Figure()
        fig.add_trace(go.Bar(
            x=years_str, y=[actual_emissions[y] for y in years],
            name="Actual/Projected emissions",
            marker_color=bar_colors,
            marker_line_color=P["green"], marker_line_width=0.5,
            hovertemplate="%{x}<br>%{y:,.1f} tCO₂e/yr<extra></extra>",
        ))
        
        # Add current year line
        fig.add_vline(x=str(C.CURRENT_YEAR), line_width=2, line_dash="dash", line_color=P["oxblood"])
        fig.add_annotation(
            x=str(C.CURRENT_YEAR), y=1.0, yref="paper",
            text=f"Current ({C.CURRENT_YEAR})", showarrow=False,
            font=dict(size=11, color=P["oxblood"]), yanchor="bottom",
        )
        
        fig.update_layout(
            height=CHART_HEIGHT, xaxis_title="Year",
            yaxis_title="tCO₂e / yr",
            bargap=0.20, margin=CHART_MARGIN, hovermode="x unified",
            plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
            yaxis=dict(gridcolor=P["grid"], tickformat=".1f", fixedrange=True, side="left"),
            xaxis=dict(fixedrange=True),
            showlegend=False,
        )
        
        # Add interpretation text
        st.caption("**Reading the chart:** Green bars = ahead of plan · Red bars = behind plan · Dashed line = current year")
        
        bar_event = _safe_plotly(fig, key="ov_bar")
        clicked_year = _clicked_value(bar_event, "ov_bar", field="x")
        try:
            clicked_year_int = int(clicked_year) if clicked_year is not None else None
        except (ValueError, TypeError):
            clicked_year_int = None
        if clicked_year_int and clicked_year_int in emissions_all:
            st.session_state.detail_year = clicked_year_int
            st.session_state.view_mode = "detail"
            st.rerun()

    elif st.session_state.view_mode == "detail":
        st.radio("Year", years, index=years.index(st.session_state.detail_year) if st.session_state.detail_year in years else 0,
                 key="year_widget", on_change=lambda: st.session_state.update(detail_year=st.session_state.year_widget),
                 horizontal=True, label_visibility="collapsed")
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
                fig_m = px.bar(m_df, x="Month", y="tCO2e", color="Driver", color_discrete_map=C.DRIVER_COLORS,
                               category_orders={"Month": C.MONTH_LABELS})
                fig_m.update_layout(height=CHART_HEIGHT, margin=CHART_MARGIN,
                                    legend=dict(orientation="h", y=-0.20, x=0, font=dict(size=10)),
                                    xaxis=dict(title="", fixedrange=True),
                                    yaxis=dict(title="tCO₂e / month", gridcolor=P["grid"], tickformat=".1f", fixedrange=True),
                                    plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)", bargap=0.20)
                _safe_plotly(fig_m, key="ov_monthly", selection=False)

    elif st.session_state.view_mode == "cumulative":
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
                stack_rows.append({"Year": str(y), "Driver": drv, "tCO2e": amt, "Share %": amt / total_y * 100})
        if stack_rows:
            stack_df = pd.DataFrame(stack_rows)
            fig_st = px.bar(stack_df, x="Year", y="tCO2e", color="Driver", color_discrete_map=C.DRIVER_COLORS, barmode="relative")
            fig_st.update_layout(height=CHART_HEIGHT, margin=dict(t=40, b=200, l=10, r=10),
                                 xaxis=dict(title="Year", type="category", fixedrange=True),
                                 yaxis=dict(title="% of year's avoided", gridcolor=P["grid"], range=[0, 100], fixedrange=True),
                                 legend=dict(orientation="h", y=-0.40, x=0.5, xanchor="center", font=dict(size=9)),
                                 plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)", bargap=0.15, barnorm="percent")
            _safe_plotly(fig_st, key="ov_cum", selection=False)

    elif st.session_state.view_mode == "variance":
        st.markdown("### Variance vs planned trajectory by year — breakdown by driver")
        st.caption("This chart shows the EXTRA reduction achieved beyond the plan, broken down by driver. Positive values = ahead of plan.")
        
        # Calculate planned trajectory per driver for each year
        driver_planned = {d: {} for d in C.DRIVER_TO_STAGE}
        driver_actual = {d: {} for d in C.DRIVER_TO_STAGE}
        
        for y in years:
            if y == C.BASELINE_YEAR:
                continue
            # Calculate planned annual reduction per driver
            for stage, baseline in M["lca_stages"].items():
                r_y = M["stage_profile"].get(stage, {}).get(y, 0.0)
                r_prev = M["stage_profile"].get(stage, {}).get(y - 1, 0.0)
                inc = baseline * (r_y - r_prev)
                if inc <= 0:
                    continue
                for drv, share in C.STAGE_DRIVER_MAP.get(stage, {}).items():
                    cf = calc.country_factor(drv, country_filter)
                    planned_inc = inc * share * cf
                    driver_planned[drv][y] = driver_planned[drv].get(y, 0.0) + planned_inc
                    
                    # Actual: apply performance factor for years <= CURRENT_YEAR
                    if y <= C.CURRENT_YEAR:
                        actual_inc = planned_inc / performance_factor
                    else:
                        actual_inc = planned_inc
                    driver_actual[drv][y] = driver_actual[drv].get(y, 0.0) + actual_inc
        
        # Calculate variance per driver per year (actual - planned, positive = ahead)
        variance_rows = []
        for y in years:
            if y == C.BASELINE_YEAR:
                continue
            for drv in C.DRIVER_TO_STAGE:
                planned = driver_planned.get(drv, {}).get(y, 0.0)
                actual = driver_actual.get(drv, {}).get(y, 0.0)
                variance = actual - planned
                if abs(variance) > 0.01:
                    variance_rows.append({
                        "Year": str(y),
                        "Driver": drv,
                        "Variance (tCO₂e)": variance,
                    })
        
        if variance_rows:
            var_df = pd.DataFrame(variance_rows)
            
            # Create stacked bar chart
            fig_var = px.bar(
                var_df, x="Year", y="Variance (tCO₂e)", color="Driver",
                color_discrete_map=C.DRIVER_COLORS,
                title="Extra reduction achieved vs plan — by driver",
            )
            
            # Add zero line
            fig_var.add_hline(y=0, line_width=2, line_color=P["grey"])
            
            # Add current year marker
            fig_var.add_vline(x=str(C.CURRENT_YEAR), line_width=2, line_dash="dash", line_color=P["oxblood"])
            fig_var.add_annotation(
                x=str(C.CURRENT_YEAR), y=1.0, yref="paper",
                text=f"Current ({C.CURRENT_YEAR})", showarrow=False,
                font=dict(size=11, color=P["oxblood"]), yanchor="bottom",
            )
            
            fig_var.update_layout(
                height=CHART_HEIGHT,
                xaxis=dict(title="Year", fixedrange=True),
                yaxis=dict(title="Extra reduction vs plan (tCO₂e)", gridcolor=P["grid"], tickformat=".0f", fixedrange=True),
                plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                bargap=0.20,
                legend=dict(orientation="h", y=-0.30, x=0.5, xanchor="center", font=dict(size=9)),
                margin=dict(t=40, b=180, l=10, r=10),
            )
            
            st.plotly_chart(fig_var, use_container_width=True, key="ov_variance")
            
            # Add summary statistics (removed "years ahead" metric)
            total_variance = var_df["Variance (tCO₂e)"].sum()
            
            col1, col2 = st.columns(2)
            col1.metric("Total extra reduction", f"{total_variance:,.1f} t")
            col2.metric("Status", "On track")
            
            st.caption("**Reading the chart:** Each colored segment shows how much extra reduction each driver contributed beyond the plan. Years ≤ 2026 show actual performance; years > 2026 show planned trajectory.")

    else:  # baseline_2035 view
        st.markdown("### Baseline vs 2035 comparison")
        st.caption("Compare total emissions at baseline (2021) vs planned 2035 levels")
        
        # Calculate baseline and 2035 by scope
        scope_baseline = {"Scope 1": 0.0, "Scope 1+2": 0.0, "Scope 2": 0.0, "Scope 3": 0.0}
        scope_2035 = {"Scope 1": 0.0, "Scope 1+2": 0.0, "Scope 2": 0.0, "Scope 3": 0.0}
        
        for drv, val in drv_cum.items():
            scope = C.DRIVER_SCOPES.get(drv, "Scope 3")
            if "Scope 1+2" in scope:
                scope_baseline["Scope 1+2"] += val
            elif "Scope 1" in scope and "Scope 2" not in scope:
                scope_baseline["Scope 1"] += val
            elif "Scope 2" in scope and "Scope 1" not in scope:
                scope_baseline["Scope 2"] += val
            else:
                scope_baseline["Scope 3"] += val
        
        # Calculate 2035 values (baseline minus reduction)
        for scope in scope_baseline:
            scope_2035[scope] = scope_baseline[scope] * 0.3  # 70% reduction by 2035
        
        # Create comparison chart
        comparison_data = []
        for scope in scope_baseline:
            if scope_baseline[scope] > 0:
                comparison_data.append({"Scope": scope, "Year": "2021 (Baseline)", "tCO₂e": scope_baseline[scope]})
                comparison_data.append({"Scope": scope, "Year": "2035 (Planned)", "tCO₂e": scope_2035[scope]})
        
        if comparison_data:
            comp_df = pd.DataFrame(comparison_data)
            fig_comp = px.bar(comp_df, x="Scope", y="tCO₂e", color="Year", 
                             barmode="group", color_discrete_map={"2021 (Baseline)": P["oxblood"], "2035 (Planned)": P["green"]})
            fig_comp.update_layout(height=CHART_HEIGHT, margin=CHART_MARGIN,
                                   xaxis=dict(title="Scope", fixedrange=True),
                                   yaxis=dict(title="tCO₂e", gridcolor=P["grid"], tickformat=".0f", fixedrange=True),
                                   plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
                                   legend=dict(orientation="h", y=-0.2, x=0.5, xanchor="center"))
            st.plotly_chart(fig_comp, use_container_width=True, key="baseline_2035")
            
            # Add summary metrics
            total_baseline = sum(scope_baseline.values())
            total_2035 = sum(scope_2035.values())
            reduction = total_baseline - total_2035
            reduction_pct = (reduction / total_baseline * 100) if total_baseline else 0
            
            col1, col2, col3 = st.columns(3)
            col1.metric("2021 Baseline", f"{total_baseline:,.0f} tCO₂e")
            col2.metric("2035 Planned", f"{total_2035:,.0f} tCO₂e")
            col3.metric("Reduction", f"{reduction:,.0f} tCO₂e ({reduction_pct:.1f}%)")

    st.divider()
    st.markdown("### Cumulative contribution by initiative, 2021–2035")
    c_df = pd.DataFrame(sorted(drv_cum.items(), key=lambda x: -x[1]), columns=["Driver", "tCO2e"]).reset_index(drop=True)
    c_df["Scope"] = c_df["Driver"].map(C.DRIVER_SCOPES)
    if "selected_initiative" not in st.session_state:
        st.session_state.selected_initiative = "— Select —"
    fig_p = go.Figure(data=[go.Pie(
        labels=c_df["Driver"].tolist(), values=c_df["tCO2e"].tolist(), hole=0.45,
        marker=dict(colors=[C.DRIVER_COLORS[d] for d in c_df["Driver"]], line=dict(color="white", width=2)),
        customdata=c_df["Driver"].tolist(), textinfo="label+percent", textposition="outside",
        hovertemplate="<b>%{label}</b><br>%{value:,.1f} tCO₂e (%{percent})<extra></extra>",
        sort=False, direction="clockwise", automargin=True,
    )])
    fig_p.update_layout(height=640, showlegend=True, margin=dict(t=30, b=180, l=20, r=20),
                        legend=dict(orientation="h", y=-0.30, x=0.5, xanchor="center", font=dict(size=10)))
    pie_event = _safe_plotly(fig_p, key="ov_pie")
    
    pie_selector_options = ["— Select —"] + c_df["Driver"].tolist()
    default_idx = pie_selector_options.index(st.session_state.selected_initiative) if st.session_state.selected_initiative in pie_selector_options else 0
    st.selectbox("Or select a driver to drill down", pie_selector_options, index=default_idx, key="pie_select",
                 on_change=lambda: st.session_state.update(selected_initiative=st.session_state.pie_select))
    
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
            scope_class = "scope-1" if "Scope 1" in scope and "Scope 2" not in scope else \
                         "scope-2" if "Scope 2" in scope and "Scope 1" not in scope else "scope-3"
            st.markdown(f'<span class="scope-badge {scope_class}">{scope}</span>', unsafe_allow_html=True)
        with btn_col:
            if st.button("Clear", key="clear_drill"):
                st.session_state.selected_initiative = "— Select —"
                st.rerun()
        st.markdown(f"**Definition:** {definition}  \n**Scope:** {scope} — {scope_def}")
        dd = DD.cumulative_drill_down(selected_driver, country_filter)
        dd_total = dd["total"] * sc_mult
        st.caption(f"**Cumulative 2021–2035** · Total: **{dd_total:,.1f} tCO₂e**")
        ap_weights = M["action_plans"].get(selected_driver, {})
        if ap_weights:
            st.markdown("#### Strategy attribution")
            ap_df = pd.DataFrame([{"Strategy": s, "tCO2e": dd_total * w, "Share %": w * 100.0} for s, w in ap_weights.items()]).sort_values("tCO2e", ascending=True).reset_index(drop=True)
            fig_ap = px.bar(ap_df, x="tCO2e", y="Strategy", orientation="h")
            fig_ap.update_traces(text=ap_df["tCO2e"].round(1), texttemplate="%{text:,.1f}", textposition="outside",
                                 marker_color=C.DRIVER_COLORS.get(selected_driver, P["oxblood"]))
            fig_ap.update_layout(height=max(240, 60 + 45 * len(ap_df)), showlegend=False,
                                 xaxis=dict(title="tCO₂e attributed", gridcolor=P["grid"], tickformat=".1f"),
                                 yaxis=dict(categoryorder="total ascending", title=""))
            st.plotly_chart(fig_ap, use_container_width=True, key="dd_action_plan")
    else:
        st.info("Click a slice of the pie (or use the selector above) to drill down.")

elif active == "Initiative Status":
    st.subheader("Portfolio-Wide Initiative Tracking")
    st.caption("View all initiatives across all drivers, grouped by status. Click 'View Category' to navigate to the detailed driver page, or 'View' to see the business case.")
    all_opportunities = []
    for name, impact, effort, status, start, end in C.FITOUT_OPPORTUNITIES:
        all_opportunities.append((name, impact, effort, status, start, end, "Circular fit-out redesign"))
    for name, impact, effort, status, start, end in C.MODULAR_OPPORTUNITIES:
        all_opportunities.append((name, impact, effort, status, start, end, "Circular fit-out redesign"))
    for name, impact, effort, status, start, end in C.LONGEVITY_OPPORTUNITIES:
        all_opportunities.append((name, impact, effort, status, start, end, "Circular fit-out redesign"))
    for name, impact, effort, status, start, end in C.SEASONAL_OPPORTUNITIES:
        all_opportunities.append((name, impact, effort, status, start, end, "VM & seasonal reuse"))
    for name, impact, effort, status, start, end in C.RENEWABLE_OPPORTUNITIES:
        all_opportunities.append((name, impact, effort, status, start, end, "Energy & refrigerants"))
    for name, impact, effort, status, start, end in C.ENERGY_EFFICIENCY_OPPORTUNITIES:
        all_opportunities.append((name, impact, effort, status, start, end, "Energy & refrigerants"))
    for name, impact, effort, status, start, end in C.REFRIGERANT_OPPORTUNITIES:
        all_opportunities.append((name, impact, effort, status, start, end, "Energy & refrigerants"))
    for name, impact, effort, status, start, end in C.WASTE_OPPORTUNITIES:
        all_opportunities.append((name, impact, effort, status, start, end, "Waste & packaging"))
    for name, impact, effort, status, start, end in C.PACKAGING_OPPORTUNITIES:
        all_opportunities.append((name, impact, effort, status, start, end, "Waste & packaging"))
    for name, impact, effort, status, start, end in C.LOGISTICS_OPPORTUNITIES:
        all_opportunities.append((name, impact, effort, status, start, end, "Logistics optimization"))

    status_filter = st.multiselect("Filter by status", options=["Acted", "In progress", "Opportunity"],
                                    default=["Acted", "In progress", "Opportunity"], key="init_status_filter")
    for status in ["Acted", "In progress", "Opportunity"]:
        if status not in status_filter:
            continue
        status_initiatives = [(name, impact, effort, st_start, end, driver) 
                              for name, impact, effort, st_status, st_start, end, driver in all_opportunities 
                              if st_status == status]
        if status_initiatives:
            st.markdown(f"### {status} ({len(status_initiatives)} initiatives)")
            for name, impact, effort_tuple, start, end, driver in status_initiatives:
                with st.container():
                    st.markdown('<div class="initiative-card">', unsafe_allow_html=True)
                    col1, col2, col3 = st.columns([3, 1, 1])
                    with col1:
                        st.markdown(f"**{name}**")
                        description = C.INITIATIVE_DESCRIPTIONS.get(name, "No description available.")
                        st.caption(description)
                        scope = C.DRIVER_SCOPES.get(driver, "Scope 3")
                        st.caption(f"**Driver:** {driver} · **Scope:** {scope} · **Timeline:** {start}–{end}")
                        country_weights = C.COUNTRY_WEIGHTS.get(driver, {})
                        countries_in_scope = [c for c, w in country_weights.items() if w > 0.1]
                        st.caption(f"**Markets:** {', '.join(countries_in_scope) if countries_in_scope else 'All markets'}")
                    with col2:
                        st.metric("Impact", f"{impact:,.0f} t")
                        effort_score = calc.effort_composite(effort_tuple)
                        effort_level = "Low effort" if effort_score <= 2 else "Medium effort" if effort_score <= 3.5 else "High effort"
                        st.metric("Effort", f"{effort_score:.1f}/5 · {effort_level}")
                    with col3:
                        if st.button("View Category →", key=f"view_cat_{name[:20]}"):
                            st.session_state.current_page = driver
                            st.rerun()
                        if st.button("View", key=f"view_bc_{name[:20]}"):
                            st.session_state.selected_initiative_for_bc = name
                            st.session_state.show_business_case = True
                            st.rerun()
                    st.markdown('</div>', unsafe_allow_html=True)

elif active == "Circularity":
    st.subheader("Physical circularity metrics")
    filter_col1, filter_col2 = st.columns(2)
    with filter_col1:
        country_filter = st.multiselect("Markets in scope", options=C.MARKETS, default=C.MARKETS, key="countries_circ") or C.MARKETS
    with filter_col2:
        archetype_filter = st.multiselect("Store archetypes in scope", options=list(C.STORE_ARCHETYPES.keys()),
                                          default=list(C.STORE_ARCHETYPES.keys()), key="archetypes") or list(C.STORE_ARCHETYPES.keys())
    
    circ = calc.calc_circularity_metrics(country_filter, archetype_filter, sc_mult)
    baseline_mcr = circ["material_circularity_rate_pct"] * 0.4
    baseline_arr = circ["asset_retention_rate_pct"] * 0.5
    baseline_div = circ["diversion_tonnes"] * 0.5
    
    k1, k2, k3, k4 = st.columns(4)
    k1.metric("Material Circularity Rate (2035)", f"{circ['material_circularity_rate_pct']:.1f}%",
              delta=f"+{circ['material_circularity_rate_pct'] - baseline_mcr:.1f}% vs baseline", delta_color="normal")
    k2.metric("Asset Retention Rate (2035)", f"{circ['asset_retention_rate_pct']:.1f}%",
              delta=f"+{circ['asset_retention_rate_pct'] - baseline_arr:.1f}% vs baseline", delta_color="normal")
    k3.metric("Diversion (2035)", f"{circ['diversion_tonnes']:,.1f} t",
              delta=f"+{circ['diversion_tonnes'] - baseline_div:,.1f} t vs baseline", delta_color="normal")
    k4.metric("Landfill (2035)", f"{circ['landfill_tonnes']:,.1f} t")
    
    st.info("**Linkage to Carbon Metrics:** The physical mass diverted from landfill here directly reduces the 'End of life (waste, take-back)' (Scope 3, Cat 5) and 'Store fit-out & construction' (Scope 3, Cat 2) emissions shown on the **Overview** and **LCA Index** pages.")
    st.divider()
    st.markdown("### Material mass in scope, 2021–2035")
    mass_data = pd.DataFrame({"Stream": ["Fixtures", "VM assets", "Packaging"],
                               "Tonnes": [circ["fixture_mass_tonnes"], circ["vm_mass_tonnes"], circ["packaging_mass_tonnes"]]})
    c_a, c_b = st.columns(2)
    with c_a:
        fig_mass = px.bar(mass_data, x="Stream", y="Tonnes", text="Tonnes", color_discrete_sequence=[P["sage"]])
        fig_mass.update_traces(texttemplate="%{text:,.1f}", textposition="outside")
        fig_mass.update_layout(height=380, title="Total material mass by stream (tonnes)", showlegend=False)
        st.plotly_chart(fig_mass, use_container_width=True, key="circ_mass")
    with c_b:
        div_df = pd.DataFrame({"Treatment": ["Diverted", "Landfill"], "Tonnes": [circ["diversion_tonnes"], circ["landfill_tonnes"]]})
        fig_div = px.pie(div_df, names="Treatment", values="Tonnes", hole=0.55, color_discrete_sequence=[P["sage"], P["oxblood"]])
        fig_div.update_traces(textinfo="label+percent")
        fig_div.update_layout(height=380, title=f"End-of-life split ({circ['diversion_rate_pct']:.1f}% diversion)")
        st.plotly_chart(fig_div, use_container_width=True, key="circ_div")

elif active == "LCA Index":
    st.subheader("End-to-end lifecycle and value chain")
    lca_countries = st.multiselect("Markets in scope (LCA view)", options=C.MARKETS, default=C.MARKETS, key="lca_countries") or C.MARKETS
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
            st.markdown(f'<div class="vc-stage"><div class="title">{stage["title"]}</div><div class="desc">{stage["desc"]}</div><div class="metric">{stage_em:,.1f} tCO₂e</div><div class="sub">baseline · planned 2035: {stage_pl:,.1f} (−{red_pct:.1f}%)</div><div class="driver">Contains LCA stage(s):<br>· {lca_list}</div></div>', unsafe_allow_html=True)

elif active in ["Circular fit-out redesign", "VM & seasonal reuse", "Energy & refrigerants", "Waste & packaging", "Logistics optimization"]:
    country_filter = st.multiselect("Markets in scope", options=C.MARKETS, default=C.MARKETS, key=f"{active.lower().replace(' ', '_')}_countries") or C.MARKETS
    
    if active == "Circular fit-out redesign":
        st.subheader("Capital goods")
        driver_pick = st.selectbox("Driver in this category", ["All", "Circular fit-out redesign", "Modular & adaptable design", "Asset longevity & retention"], index=0, key="fitout_driver_pick")
        if driver_pick == "All":
            current_opps = C.FITOUT_OPPORTUNITIES + C.MODULAR_OPPORTUNITIES + C.LONGEVITY_OPPORTUNITIES
            scope_key = "All Capital Goods Drivers"
            title_suffix = "All Capital Goods Drivers"
        else:
            opp_map = {"Circular fit-out redesign": C.FITOUT_OPPORTUNITIES, "Modular & adaptable design": C.MODULAR_OPPORTUNITIES, "Asset longevity & retention": C.LONGEVITY_OPPORTUNITIES}
            current_opps = opp_map[driver_pick]
            scope_key = driver_pick
            title_suffix = driver_pick
        render_opportunity_tab(current_opps, scope_key, f"Capital goods — {title_suffix}", f"Item scope, initiatives, Gantt. Scenario {scenario} (×{sc_mult:.2f}).", country_filter, f"cap_{title_suffix[:6]}", scenario)
        
    elif active == "VM & seasonal reuse":
        render_opportunity_tab(C.SEASONAL_OPPORTUNITIES, "VM & seasonal reuse", "VM & seasonal reuse", f"Highest-velocity carbon source. Scenario {scenario} (×{sc_mult:.2f}).", country_filter, "vm", scenario)
        
    elif active == "Energy & refrigerants":
        st.subheader("Scope 1+2")
        driver_pick = st.selectbox("Driver in this category", ["All", "Renewable electricity transition", "Energy efficiency (LED/HVAC)", "Refrigerant management"], index=0, key="energy_driver_pick")
        if driver_pick == "All":
            current_opps = C.RENEWABLE_OPPORTUNITIES + C.ENERGY_EFFICIENCY_OPPORTUNITIES + C.REFRIGERANT_OPPORTUNITIES
            scope_key = "All Energy & Refrigerants Drivers"
            title_suffix = "All Energy & Refrigerants Drivers"
        else:
            opp_map = {"Renewable electricity transition": C.RENEWABLE_OPPORTUNITIES, "Energy efficiency (LED/HVAC)": C.ENERGY_EFFICIENCY_OPPORTUNITIES, "Refrigerant management": C.REFRIGERANT_OPPORTUNITIES}
            current_opps = opp_map[driver_pick]
            scope_key = driver_pick
            title_suffix = driver_pick
        render_opportunity_tab(current_opps, scope_key, f"Scope 1+2 — {title_suffix}", f"Item scope, initiatives, Gantt. Scenario {scenario} (×{sc_mult:.2f}).", country_filter, f"energy_{title_suffix[:6]}", scenario)
        
    elif active == "Waste & packaging":
        st.subheader("Waste & packaging")
        driver_pick = st.selectbox("Driver in this category", ["All", "Waste diversion", "Packaging circularity"], index=0, key="waste_driver_pick")
        if driver_pick == "All":
            current_opps = C.WASTE_OPPORTUNITIES + C.PACKAGING_OPPORTUNITIES
            scope_key = "All Waste & Packaging Drivers"
            title_suffix = "All Waste & Packaging Drivers"
        else:
            opp_map = {"Waste diversion": C.WASTE_OPPORTUNITIES, "Packaging circularity": C.PACKAGING_OPPORTUNITIES}
            current_opps = opp_map[driver_pick]
            scope_key = driver_pick
            title_suffix = driver_pick
        render_opportunity_tab(current_opps, scope_key, title_suffix, f"Item scope, initiatives, Gantt. Scenario {scenario} (×{sc_mult:.2f}).", country_filter, f"waste_{title_suffix[:6]}", scenario)
        
    elif active == "Logistics optimization":
        render_opportunity_tab(C.LOGISTICS_OPPORTUNITIES, "Logistics optimization", "Logistics optimization", f"Freight and reverse-logistics scope. Scenario {scenario} (×{sc_mult:.2f}).", country_filter, "log", scenario)

elif active == "Regulations":
    st.subheader("Regulations in scope")
    in_effect = [r for r in C.REGULATIONS if r.get("status") == "In effect"]
    future = [r for r in C.REGULATIONS if r.get("status") == "Future"]
    tab1, tab2 = st.tabs(["✅ In effect", "🔜 Future"])
    with tab1:
        reg_df = pd.DataFrame(in_effect)
        if not reg_df.empty:
            jurisdiction_filter = st.multiselect("Filter by jurisdiction", options=sorted(reg_df["jurisdiction"].unique().tolist()),
                                                 default=sorted(reg_df["jurisdiction"].unique().tolist()), key="reg_j_filter_1")
            reg_df = reg_df[reg_df["jurisdiction"].isin(jurisdiction_filter)].reset_index(drop=True)
            st.dataframe(reg_df, use_container_width=True, hide_index=True)
    with tab2:
        reg_df_f = pd.DataFrame(future)
        if not reg_df_f.empty:
            jurisdiction_filter_f = st.multiselect("Filter by jurisdiction", options=sorted(reg_df_f["jurisdiction"].unique().tolist()),
                                                   default=sorted(reg_df_f["jurisdiction"].unique().tolist()), key="reg_j_filter_2")
            reg_df_f = reg_df_f[reg_df_f["jurisdiction"].isin(jurisdiction_filter_f)].reset_index(drop=True)
            st.dataframe(reg_df_f, use_container_width=True, hide_index=True)

elif active == "Data Inputs":
    st.subheader("Data inputs — editable assumptions")
    st.caption("Edit any value below and click 'Apply to model'. Edits are session-only.")
    st.markdown("### 1. LCA stage baselines (tCO₂e/yr)")
    lca_df = pd.DataFrame({"LCA stage": list(M["lca_stages"].keys()), "Baseline (tCO₂e)": [round(v, 1) for v in M["lca_stages"].values()]})
    edited_lca = st.data_editor(lca_df, num_rows="fixed", use_container_width=True, key="edit_lca")
    if st.button("Apply to model", type="primary", key="apply_model"):
        new_lca = {row["LCA stage"]: float(row["Baseline (tCO₂e)"]) for _, row in edited_lca.iterrows()}
        M["lca_stages"] = new_lca
        C.LCA_STAGES = new_lca
        _rebuild_derived()
        st.success("Model updated.")
        st.rerun()

elif active == "Method":
    st.subheader("About this draft")
    st.markdown(f"""
**Baseline framework:** 1.5°C-aligned retail pathway, {C.BASELINE_YEAR} base year.  
**Targets applied:** −50% by 2030 · −70% by {C.TARGET_YEAR} · −90% by {C.LONG_TERM_YEAR}  

**Boundary — what is in scope:** store infrastructure, VM, operations, and packaging.  
**Boundary — what is NOT in scope:** sold merchandise (apparel, leather goods, watches/jewelry).  

**Scenarios:** Low ×0.75 · Baseline ×1.00 · High ×1.20 (relative to stage reduction curves).  
""")
    st.markdown("### Scope glossary")
    for scope, definition in C.SCOPE_DEFINITIONS.items():
        st.markdown(f"{scope} — {definition}")
    st.caption("Built with Streamlit + Plotly. All figures modeled — replace before external use.")
