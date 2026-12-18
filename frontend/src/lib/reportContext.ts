import { AnalysisResponse } from './types';

/**
 * Builds a compact, complete report context payload from the active AnalysisResponse
 * so both the Report Q&A modal and the Dr. GeneRisk floating chatbot can dynamically
 * answer questions about every metric, PRS percentile, SHAP driver, and prescription
 * in the user's current report without sending bulky base64 images.
 */
export function buildReportContext(
  analysisResult: AnalysisResponse | null,
  selectedDiseaseId?: string
): Record<string, any> | undefined {
  if (!analysisResult) return undefined;

  const diseaseRisks = (analysisResult.disease_risks || []).map((d) => {
    const topShapDrivers = Object.entries(d.shap_feature_importance || {})
      .sort((a, b) => Math.abs(b[1]) - Math.abs(a[1]))
      .slice(0, 5)
      .map(([feature, impact]) => ({
        feature,
        impact: Number(impact.toFixed(4)),
      }));

    return {
      disease_id: d.disease_id,
      disease_name: d.disease_name,
      combined_percentile: d.fused_percentile ?? d.prs_percentile,
      prs_percentile: d.prs_percentile,
      prs_standardized_z: d.prs_standardized_z,
      risk_category: d.risk_category,
      fused_relative_risk: d.fused_relative_risk,
      fused_absolute_risk_10yr_pct: Number((d.fused_absolute_risk_10yr * 100).toFixed(1)),
      genetic_contribution_pct: d.genetic_contribution_pct,
      lifestyle_contribution_pct: d.lifestyle_contribution_pct,
      snps_found: d.snps_found,
      snps_total: d.snps_total,
      key_risk_drivers: d.key_risk_drivers || [],
      top_shap_drivers: topShapDrivers,
      clinician_calibration_multiplier: d.clinician_calibration_multiplier ?? 1.0,
      clinician_review_count: d.clinician_review_count ?? 0,
      clinician_notes: d.clinician_notes || [],
    };
  });

  return {
    analysis_id: analysisResult.analysis_id,
    generated_at: analysisResult.timestamp,
    selected_disease_id: selectedDiseaseId || null,
    patient_summary: analysisResult.patient_summary || {},
    disease_risks: diseaseRisks,
    clinvar_pathogenic_findings: analysisResult.clinvar_pathogenic_findings || [],
    pharmgkb_alerts: analysisResult.pharmgkb_alerts || [],
    ai_lifestyle_prescriptions: analysisResult.ai_lifestyle_prescriptions || [],
    ai_explanation_narrative: analysisResult.ai_explanation_narrative || '',
    evidence_citations: (analysisResult.evidence_citations || []).map((c) => ({
      title: c.title,
      citation: c.citation,
    })),
  };
}
