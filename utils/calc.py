from utils.constants import (
    MARKETS, STORE_COUNTS, AVG_GIA_M2, GRID_FACTORS, ENERGY_INTENSITY,
    REFRIGERANT_KG_PER_STORE, REFRIGERANT_GWP, FITOUT_INTENSITY,
    RENOVATION_CYCLE, SEASONAL_INTENSITY, SELLING_AREA_RATIO,
    FITOUT_WASTE_INTENSITY, MIXED_WASTE_EF_T_PER_TONNE, VM_REUSE,
    INITIATIVES, COUNTRY_WEIGHTS, PLAN_TRAJECTORY, MONTHLY_PATTERNS,
    BASELINE_YEAR, TARGET_YEAR, BASELINE_TOTAL_TCO2E,
    STORE_ARCHETYPES, STORE_MIX, DESIGN_FOR_DISASSEMBLY, FIXTURE_REUSE,
    RECYCLED_CONTENT, DIVERSION_RATE, FIXTURE_MASS_KG,
    VM_MASS_KG_PER_STORE_YR, PACKAGING_MASS_KG_PER_STORE_YR,
)

def calc_floor_area():
    return {m: STORE_COUNTS[m] * AVG_GIA_M2 for m in MARKETS}

def calc_electricity_mwh():
    a = calc_floor_area()
    return {m: (a[m] * ENERGY_INTENSITY) / 1000 for m in MARKETS}

def calc_scope2_location():
    e = calc_electricity_mwh()
    return {m: (e[m] * 1000 * GRID_FACTORS[m]) / 1000 for m in MARKETS}

def calc_scope1_refrigerant():
    return {m: (STORE_COUNTS[m] * REFRIGERANT_KG_PER_STORE * REFRIGERANT_GWP) / 1000 for m in MARKETS}

def calc_fitout_full_renovation():
    a = calc_floor_area()
    return {m: (a[m] * FITOUT_INTENSITY) / 1000 for m in MARKETS}

def calc_fitout_annualized():
    f = calc_fitout_full_renovation()
    return {m: f[m] / RENOVATION_CYCLE for m in MARKETS}

def calc_seasonal():
    a = calc_floor_area()
    return {m: (a[m] * SELLING_AREA_RATIO * SEASONAL_INTENSITY) / 1000 for m in MARKETS}

def calc_avoided_emissions():
    s = calc_seasonal()
    return {m: s[m] * VM_REUSE[m] for m in MARKETS}

def calc_waste_category5():
    a = calc_floor_area()
    w = {m: (a[m] * FITOUT_WASTE_INTENSITY) / RENOVATION_CYCLE for m in MARKETS}
    return {m: (w[m] / 1000) * MIXED_WASTE_EF_T_PER_TONNE for m in MARKETS}

def country_factor(driver, countries):
    return sum(COUNTRY_WEIGHTS[driver].get(c, 0.0) for c in countries)

def coverage_factor(countries):
    total = 0.0
    covered = 0.0
    for driver, yearly in INITIATIVES.items():
        s = sum(yearly.values())
        total += s
        covered += s * country_factor(driver, countries)
    return (covered / total) if total else 0.0

def year_drivers(year, countries):
    return {
        d: yearly[year] * country_factor(d, countries)
        for d, yearly in INITIATIVES.items()
        if year in yearly
    }

def cumulative_by_driver(countries):
    return {
        d: sum(yearly.values()) * country_factor(d, countries)
        for d, yearly in INITIATIVES.items()
    }

def scaled_annual_emissions(countries):
    cov = coverage_factor(countries)
    base = BASELINE_TOTAL_TCO2E * cov
    emissions = {BASELINE_YEAR: base}
    current = base
    for y in range(BASELINE_YEAR + 1, TARGET_YEAR + 1):
        current -= sum(
            yearly[y] * country_factor(d, countries)
            for d, yearly in INITIATIVES.items()
            if y in yearly
        )
        emissions[y] = current
    return emissions

def plan_trajectory(countries):
    cov = coverage_factor(countries)
    anchors = sorted(PLAN_TRAJECTORY.items())
    out = {}
    for y in range(BASELINE_YEAR, TARGET_YEAR + 1):
        seg_lo, seg_hi = anchors[0], anchors[-1]
        for i in range(len(anchors) - 1):
            if anchors[i][0] <= y <= anchors[i + 1][0]:
                seg_lo, seg_hi = anchors[i], anchors[i + 1]
                break
        if seg_hi[0] == seg_lo[0]:
            v = seg_lo[1]
        else:
            t = (y - seg_lo[0]) / (seg_hi[0] - seg_lo[0])
            v = seg_lo[1] + t * (seg_hi[1] - seg_lo[1])
        out[y] = v * cov
    return out

def monthly_driver_breakdown(year, countries):
    result = {}
    for driver, yearly in INITIATIVES.items():
        if year not in yearly:
            continue
        annual = yearly[year] * country_factor(driver, countries)
        if annual <= 0:
            continue
        pattern = MONTHLY_PATTERNS.get(driver, [1.0] * 12)
        total = sum(pattern) or 12.0
        result[driver] = [annual * p / total for p in pattern]
    return result

def cumulative_avoided(countries):
    emissions = scaled_annual_emissions(countries)
    base = emissions[BASELINE_YEAR]
    return sum(base - emissions[y] for y in emissions.keys())

def calc_intensity_metrics(countries=None, archetypes=None):
    countries = countries or MARKETS
    archetypes = archetypes or list(STORE_ARCHETYPES.keys())
    
    total_stores = 0
    total_m2 = 0.0
    total_scope1 = 0.0
    total_scope2 = 0.0
    
    for m in countries:
        for a in archetypes:
            n = STORE_MIX.get(m, {}).get(a, 0)
            if n > 0:
                total_stores += n
                m2 = n * STORE_ARCHETYPES[a]["avg_gia"]
                total_m2 += m2
                total_scope1 += (n * REFRIGERANT_KG_PER_STORE * REFRIGERANT_GWP) / 1000.0
                e_kwh = m2 * STORE_ARCHETYPES[a]["energy_intensity"]
                total_scope2 += (e_kwh * GRID_FACTORS[m]) / 1000.0
                
    total_s1_s2 = total_scope1 + total_scope2
    
    return {
        "total_stores": total_stores,
        "total_m2": total_m2,
        "kgco2e_per_m2_scope12": (total_s1_s2 * 1000.0 / total_m2) if total_m2 else 0.0,
        "kgco2e_per_store_scope12": (total_s1_s2 * 1000.0 / total_stores) if total_stores else 0.0,
    }

def calc_circularity_metrics(countries=None, archetypes=None, scenario_mult=1.0):
    countries = countries or MARKETS
    archetypes = archetypes or list(STORE_ARCHETYPES.keys())
    
    total_stores = 0
    fixture_mass_tonnes = 0.0
    vm_mass_tonnes = 0.0
    packaging_mass_tonnes = 0.0
    
    avg_dfd = 0.0
    avg_fixture_reuse = 0.0
    avg_recycled_content = 0.0
    avg_vm_reuse = 0.0
    
    for m in countries:
        for a in archetypes:
            n = STORE_MIX.get(m, {}).get(a, 0)
            if n > 0:
                total_stores += n
                fixture_mass_tonnes += n * (sum(FIXTURE_MASS_KG.values()) / 1000.0)
                vm_mass_tonnes += n * (VM_MASS_KG_PER_STORE_YR / 1000.0)
                packaging_mass_tonnes += n * (PACKAGING_MASS_KG_PER_STORE_YR / 1000.0)
                
                avg_dfd += n * DESIGN_FOR_DISASSEMBLY.get(m, 0.0)
                avg_fixture_reuse += n * FIXTURE_REUSE.get(m, 0.0)
                avg_recycled_content += n * RECYCLED_CONTENT.get(m, 0.0)
                avg_vm_reuse += n * VM_REUSE.get(m, 0.0)
                
    if total_stores > 0:
        avg_dfd /= total_stores
        avg_fixture_reuse /= total_stores
        avg_recycled_content /= total_stores
        avg_vm_reuse /= total_stores
        
    total_material_tonnes = fixture_mass_tonnes + vm_mass_tonnes + packaging_mass_tonnes
    
    material_circularity_rate_pct = (avg_dfd + avg_fixture_reuse + avg_recycled_content) / 3.0 * 100.0
    asset_retention_rate_pct = (avg_fixture_reuse + avg_vm_reuse) / 2.0 * 100.0
    
    # Scale diversion by scenario multiplier to show linkage to carbon impact
    scenario_diversion_rate = min(1.0, DIVERSION_RATE * scenario_mult)
    
    diversion_tonnes = total_material_tonnes * scenario_diversion_rate
    landfill_tonnes = total_material_tonnes * (1.0 - scenario_diversion_rate)
    diversion_rate_pct = scenario_diversion_rate * 100.0
    
    return {
        "material_circularity_rate_pct": material_circularity_rate_pct,
        "asset_retention_rate_pct": asset_retention_rate_pct,
        "diversion_tonnes": diversion_tonnes,
        "landfill_tonnes": landfill_tonnes,
        "fixture_mass_tonnes": fixture_mass_tonnes,
        "vm_mass_tonnes": vm_mass_tonnes,
        "packaging_mass_tonnes": packaging_mass_tonnes,
        "diversion_rate_pct": diversion_rate_pct,
        "total_material_tonnes": total_material_tonnes,
    }

def effort_axes_dict(effort_tuple):
    return {
        "Capital cost": effort_tuple[0],
        "Operational disruption": effort_tuple[1],
        "Supplier readiness": effort_tuple[2],
        "Brand risk": effort_tuple[3],
        "Regulatory pressure": effort_tuple[4],
    }

def effort_composite(effort_tuple):
    return sum(effort_tuple) / len(effort_tuple)
