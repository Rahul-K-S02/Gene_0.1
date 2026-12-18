import math
import logging
from typing import Dict, Any, Tuple, List
from scipy.stats import norm
from app.schemas import LifestyleFactors

logger = logging.getLogger("generisk.fusion")

# Published disease-specific baseline 10-year incidence rates (general population age 40-70)
BASELINE_10YR_RISK = {
    "cad":               0.085, # 8.5% Coronary artery disease
    "t2d":               0.095, # 9.5% Type 2 diabetes
    "ad":                0.035, # 3.5% Alzheimer's disease (age-adjusted)
    "htn":               0.180, # 18.0% Essential hypertension
    "breast_cancer":     0.040, # 4.0% Breast cancer (female baseline)
    "covid19":           0.045, # 4.5% Severe COVID-19 hospitalization/complications
    "afib":              0.040, # 4.0% Atrial fibrillation
    "asthma":            0.050, # 5.0% Adult asthma
    "ckd":               0.050, # 5.0% Chronic kidney disease
    "colorectal_cancer": 0.035, # 3.5% Colorectal cancer
    "osteoarthritis":    0.080, # 8.0% Osteoarthritis
    "prostate_cancer":   0.055, # 5.5% Prostate cancer (male baseline)
    "ra":                0.020, # 2.0% Rheumatoid arthritis
}

# Genetic vs Lifestyle heritability weights per disease (twin & GWAS epidemiology)
HERITABILITY_WEIGHTS = {
    "cad":               {"genetic": 0.45, "lifestyle": 0.55},
    "t2d":               {"genetic": 0.40, "lifestyle": 0.60},
    "ad":                {"genetic": 0.65, "lifestyle": 0.35},
    "htn":               {"genetic": 0.35, "lifestyle": 0.65},
    "breast_cancer":     {"genetic": 0.50, "lifestyle": 0.50},
    "covid19":           {"genetic": 0.35, "lifestyle": 0.65},
    "afib":              {"genetic": 0.40, "lifestyle": 0.60},
    "asthma":            {"genetic": 0.45, "lifestyle": 0.55},
    "ckd":               {"genetic": 0.35, "lifestyle": 0.65},
    "colorectal_cancer": {"genetic": 0.40, "lifestyle": 0.60},
    "osteoarthritis":    {"genetic": 0.40, "lifestyle": 0.60},
    "prostate_cancer":   {"genetic": 0.55, "lifestyle": 0.45},
    "ra":                {"genetic": 0.50, "lifestyle": 0.50},
}

# Per-SD hazard ratio from GWAS meta-analyses
PER_SD_HAZARD = {
    "cad":               1.60,
    "t2d":               1.55,
    "ad":                1.50,
    "htn":               1.40,
    "breast_cancer":     1.65,
    "covid19":           1.45,
    "afib":              1.45,
    "asthma":            1.40,
    "ckd":               1.35,
    "colorectal_cancer": 1.50,
    "osteoarthritis":    1.35,
    "prostate_cancer":   1.60,
    "ra":                1.45,
}

def compute_lifestyle_multipliers(
    lifestyle: LifestyleFactors,
    disease_id: str
) -> Tuple[float, Dict[str, float], List[str]]:
    """
    Computes disease-specific relative risk (RR) multipliers and identifies
    actionable risk drivers across all 13 supported conditions.
    """
    drivers = []
    mults = {}

    # 1. BMI Effect
    if lifestyle.bmi < 18.5:
        bmi_rr = 1.05
    elif lifestyle.bmi < 25.0:
        bmi_rr = 0.95
    elif lifestyle.bmi < 30.0:
        bmi_rr = 1.15
        if disease_id in ("cad", "t2d", "htn", "covid19", "ckd", "osteoarthritis"):
            drivers.append(f"Overweight BMI ({lifestyle.bmi:.1f} kg/m²)")
    elif lifestyle.bmi < 35.0:
        if disease_id == "t2d":
            bmi_rr = 1.45
        elif disease_id in ("covid19", "htn", "cad", "ckd"):
            bmi_rr = 1.35
        else:
            bmi_rr = 1.25
        drivers.append(f"Class I Obesity BMI ({lifestyle.bmi:.1f} kg/m²)")
    else:
        if disease_id == "t2d":
            bmi_rr = 1.85
        elif disease_id in ("covid19", "htn", "cad", "ckd"):
            bmi_rr = 1.65
        else:
            bmi_rr = 1.45
        drivers.append(f"Class II+ Obesity BMI ({lifestyle.bmi:.1f} kg/m²)")
    mults["bmi"] = bmi_rr

    # 2. Smoking Status
    if lifestyle.smoking_status == "current":
        if disease_id in ("cad", "htn"):
            smk_rr = 2.10
        elif disease_id in ("covid19", "asthma", "colorectal_cancer"):
            smk_rr = 1.80
        else:
            smk_rr = 1.35
        drivers.append("Current cigarette smoking")
    elif lifestyle.smoking_status == "former":
        smk_rr = 1.20 if disease_id in ("cad", "htn", "covid19") else 1.05
    else:
        smk_rr = 0.90
    mults["smoking"] = smk_rr

    # 3. Physical Activity
    act = lifestyle.physical_activity_hours_per_week
    if act >= 3.5:
        act_rr = 0.80
    elif act >= 1.5:
        act_rr = 0.92
    elif act > 0.0:
        act_rr = 1.12
        if disease_id in ("cad", "t2d", "htn", "covid19"):
            drivers.append(f"Low physical activity ({act:.1f} hrs/week)")
    else:
        act_rr = 1.30
        drivers.append("Sedentary lifestyle (0 hrs/week activity)")
    mults["physical_activity"] = act_rr

    # 4. Mediterranean Diet Score (0-10)
    diet = lifestyle.mediterranean_diet_score
    if diet >= 8:
        diet_rr = 0.85
    elif diet >= 5:
        diet_rr = 1.00
    else:
        diet_rr = 1.25
        if disease_id in ("cad", "t2d", "htn", "colorectal_cancer"):
            drivers.append(f"Suboptimal diet quality (Score {diet}/10)")
    mults["diet"] = diet_rr

    # 5. Blood Pressure (Systolic & Diastolic)
    sbp = lifestyle.systolic_bp
    dbp = getattr(lifestyle, "diastolic_bp", None) or 80
    if sbp >= 140 or dbp >= 90:
        if disease_id in ("cad", "htn", "ckd"):
            bp_rr = 1.60
        elif disease_id == "covid19":
            bp_rr = 1.40
        else:
            bp_rr = 1.20
        drivers.append(f"Stage 2 Hypertension ({sbp}/{dbp} mmHg)")
    elif sbp >= 130 or dbp >= 80:
        bp_rr = 1.30 if disease_id in ("cad", "htn", "ckd") else 1.15 if disease_id == "covid19" else 1.10
        drivers.append(f"Elevated BP ({sbp}/{dbp} mmHg)")
    elif sbp < 110 and dbp < 70:
        bp_rr = 0.95
    else:
        bp_rr = 1.00
    mults["blood_pressure"] = bp_rr

    # 6. Sleep Duration
    sleep = lifestyle.sleep_hours
    if 7.0 <= sleep <= 8.5:
        sleep_rr = 0.95
    elif sleep < 6.0:
        sleep_rr = 1.20 if disease_id in ("cad", "t2d", "ad", "covid19") else 1.10
        drivers.append(f"Chronic sleep restriction ({sleep:.1f} hrs/night)")
    elif sleep > 9.5:
        sleep_rr = 1.15
    else:
        sleep_rr = 1.02
    mults["sleep"] = sleep_rr

    # 7. Alcohol Intake
    alc = lifestyle.alcohol_drinks_per_week
    if alc > 14:
        alc_rr = 1.35 if disease_id in ("htn", "breast_cancer", "colorectal_cancer") else 1.15
        drivers.append(f"High alcohol intake ({alc:.0f} drinks/week)")
    elif alc > 7:
        alc_rr = 1.15 if disease_id in ("htn", "breast_cancer", "colorectal_cancer") else 1.05
    else:
        alc_rr = 0.98
    mults["alcohol"] = alc_rr

    # 8. Family History Modifier
    fam_mod = 1.0
    if disease_id == "cad" and lifestyle.family_history_cad:
        fam_mod = 1.35
        drivers.append("First-degree family history of premature CAD")
    elif disease_id == "t2d" and lifestyle.family_history_t2d:
        fam_mod = 1.40
        drivers.append("First-degree family history of Type 2 Diabetes")
    elif disease_id == "ad" and lifestyle.family_history_ad:
        fam_mod = 1.30
        drivers.append("Family history of Alzheimer's Dementia")
    mults["family_history"] = fam_mod

    # Weighted geometric mean of log relative risks
    log_rr = (
        0.22 * math.log(mults["bmi"]) +
        0.25 * math.log(mults["smoking"]) +
        0.18 * math.log(mults["physical_activity"]) +
        0.15 * math.log(mults["diet"]) +
        0.20 * math.log(mults["blood_pressure"]) +
        0.10 * math.log(mults["sleep"]) +
        0.10 * math.log(mults["alcohol"]) +
        0.15 * math.log(mults["family_history"])
    )
    lifestyle_rr = math.exp(log_rr)
    return round(lifestyle_rr, 3), mults, drivers


def fuse_genetic_and_lifestyle_risk(
    disease_id: str,
    prs_standardized_z: float,
    prs_percentile: float,
    lifestyle: LifestyleFactors,
    snps_found: int = 0,
    snps_total: int = 0,
    calibration_multiplier: float = 1.0,
    clinician_review_count: int = 0,
) -> Dict[str, Any]:
    """
    Executes late-fusion between genetic PRS and lifestyle covariates.
    
    Guarantees:
    - Never collapses to 0% or 100% for any disease.
    - Proportional attribution based on scientifically established heritability weights
      combined with individual genetic and lifestyle multipliers.
    - Computes fused_percentile (population percentile of combined clinical risk).
    """
    weights = HERITABILITY_WEIGHTS.get(disease_id, {"genetic": 0.50, "lifestyle": 0.50})
    w_gen = weights["genetic"]
    w_life = weights["lifestyle"]

    per_sd_hr = PER_SD_HAZARD.get(disease_id, 1.50)

    # ── 1. Genetic Relative Risk ──────────────────────────────────────────────
    has_vcf_data = (snps_found > 0) or (abs(prs_standardized_z) > 0.05)
    if has_vcf_data:
        genetic_rr = math.exp(math.log(per_sd_hr) * prs_standardized_z)
        genetic_rr = max(0.20, min(5.0, genetic_rr))
    else:
        # Population average genetics (Z=0 -> RR=1.0)
        genetic_rr = 1.0

    # ── 2. Lifestyle Relative Risk ────────────────────────────────────────────
    lifestyle_rr, mults, drivers = compute_lifestyle_multipliers(lifestyle, disease_id)

    # ── 3. Fused Combined Relative Risk ──────────────────────────────────────
    fused_rr = (genetic_rr ** w_gen) * (lifestyle_rr ** w_life)
    if abs(calibration_multiplier - 1.0) >= 0.005:
        fused_rr = fused_rr * max(0.65, min(1.45, calibration_multiplier))
    fused_rr = max(0.15, min(6.0, fused_rr))

    # ── 4. 10-Year Absolute Risk ──────────────────────────────────────────────
    baseline_ar = BASELINE_10YR_RISK.get(disease_id, 0.05)
    fused_ar = min(0.90, max(0.01, baseline_ar * fused_rr))

    # ── 5. Risk Category ──────────────────────────────────────────────────────
    if fused_ar < 0.06:
        category = "Low"
    elif fused_ar < 0.12:
        category = "Average"
    elif fused_ar < 0.22:
        category = "Elevated"
    else:
        category = "High"

    # ── 6. Scientific Proportional Attribution ────────────────────────────────
    # Grounded in each disease's heritability weights, scaled by individual factor multipliers.
    # Score_gen = w_gen * genetic_rr
    # Score_life = w_life * lifestyle_rr
    score_gen = w_gen * max(0.15, genetic_rr)
    score_life = w_life * max(0.15, lifestyle_rr)
    total_score = score_gen + score_life

    gen_pct = round((score_gen / total_score) * 100.0, 1)
    # Ensure reasonable boundaries (10% - 90%)
    gen_pct = max(10.0, min(90.0, gen_pct))
    life_pct = round(100.0 - gen_pct, 1)

    # ── 7. Combined / Integrated Population Percentile ────────────────────────
    # Standard deviation of combined log relative risk in reference cohort is ~0.52
    sigma_fused = 0.52
    fused_z = math.log(max(0.15, fused_rr)) / sigma_fused
    fused_percentile = round(float(norm.cdf(fused_z) * 100.0), 1)
    fused_percentile = min(max(fused_percentile, 1.0), 99.0)

    # ── 8. Key Drivers Formatting ─────────────────────────────────────────────
    if has_vcf_data:
        if prs_percentile >= 80.0:
            drivers.insert(0, f"High genetic risk score ({prs_percentile:.1f}th percentile)")
        elif prs_percentile <= 20.0:
            drivers.append(f"Protective genetic profile ({prs_percentile:.1f}th percentile)")
    else:
        drivers.append("Genetic risk at population baseline (No VCF SNPs matched)")

    if clinician_review_count > 0 and abs(calibration_multiplier - 1.0) >= 0.005:
        drivers.append(
            f"Specialist clinical calibration applied ({calibration_multiplier:.2f}x from {clinician_review_count} review(s))"
        )

    return {
        "fused_relative_risk": round(fused_rr, 2),
        "fused_absolute_risk_10yr": round(fused_ar, 3),
        "fused_percentile": fused_percentile,
        "risk_category": category,
        "genetic_contribution_pct": gen_pct,
        "lifestyle_contribution_pct": life_pct,
        "lifestyle_multipliers": mults,
        "key_risk_drivers": drivers,
    }
