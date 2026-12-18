'use client';

import React, { useEffect, useState } from 'react';
import { X, Stethoscope, ShieldCheck, CheckCircle2, AlertCircle, Send } from 'lucide-react';
import { AnalysisResponse, ClinicianFeedbackRecord } from '../lib/types';
import { submitClinicianFeedback, fetchClinicianFeedback } from '../lib/api';

interface ClinicianFeedbackModalProps {
  isOpen: boolean;
  onClose: () => void;
  analysisResult: AnalysisResponse;
  defaultDiseaseId?: string;
}

const VERDICT_OPTIONS = [
  {
    value: 'false_positive' as const,
    label: 'False Positive (Condition Absent — e.g. No Cancer / No Disease)',
    outcome: false,
  },
  {
    value: 'false_negative' as const,
    label: 'False Negative (Condition Confirmed Clinically)',
    outcome: true,
  },
  {
    value: 'overestimated' as const,
    label: 'Risk Overestimated (Lower Severity Clinically)',
    outcome: undefined,
  },
  {
    value: 'underestimated' as const,
    label: 'Risk Underestimated (Higher Severity Clinically)',
    outcome: undefined,
  },
  {
    value: 'confirmed_accurate' as const,
    label: 'Prediction Confirmed Accurate',
    outcome: undefined,
  },
];

export const ClinicianFeedbackModal: React.FC<ClinicianFeedbackModalProps> = ({
  isOpen,
  onClose,
  analysisResult,
  defaultDiseaseId,
}) => {
  const diseaseRisks = analysisResult.disease_risks || [];
  const [selectedDiseaseId, setSelectedDiseaseId] = useState<string>(
    defaultDiseaseId || diseaseRisks[0]?.disease_id || 'cad'
  );
  const [doctorName, setDoctorName] = useState('');
  const [specialization, setSpecialization] = useState('');
  const [registrationId, setRegistrationId] = useState('');
  const [institution, setInstitution] = useState('');
  const [doctorEmail, setDoctorEmail] = useState('');
  const [verdict, setVerdict] = useState<
    'false_positive' | 'false_negative' | 'overestimated' | 'underestimated' | 'confirmed_accurate'
  >('false_positive');
  const [clinicalExplanation, setClinicalExplanation] = useState('');
  const [suggestedNotes, setSuggestedNotes] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [successMsg, setSuccessMsg] = useState<string | null>(null);
  const [existingReviews, setExistingReviews] = useState<ClinicianFeedbackRecord[]>([]);

  useEffect(() => {
    if (defaultDiseaseId) {
      setSelectedDiseaseId(defaultDiseaseId);
    }
  }, [defaultDiseaseId]);

  useEffect(() => {
    if (!isOpen || !selectedDiseaseId) return;
    fetchClinicianFeedback(selectedDiseaseId)
      .then((items) => setExistingReviews(items))
      .catch(() => setExistingReviews([]));
  }, [isOpen, selectedDiseaseId]);

  if (!isOpen) return null;

  const selectedDisease =
    diseaseRisks.find((d) => d.disease_id === selectedDiseaseId) || diseaseRisks[0];

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg(null);
    setSuccessMsg(null);

    if (!doctorName.trim() || !specialization.trim() || !registrationId.trim()) {
      setErrorMsg('Please enter Doctor Name, Specialization, and Medical Registration ID.');
      return;
    }
    if (clinicalExplanation.trim().length < 10) {
      setErrorMsg('Please enter a clinical explanation (minimum 10 characters).');
      return;
    }

    setSubmitting(true);
    try {
      const verdictObj = VERDICT_OPTIONS.find((v) => v.value === verdict);
      const res = await submitClinicianFeedback({
        analysis_id: analysisResult.analysis_id,
        disease_id: selectedDiseaseId,
        disease_name: selectedDisease?.disease_name,
        doctor_name: doctorName.trim(),
        specialization: specialization.trim(),
        medical_registration_id: registrationId.trim(),
        institution: institution.trim(),
        doctor_email: doctorEmail.trim(),
        verdict,
        actual_clinical_outcome: verdictObj?.outcome,
        clinical_explanation: clinicalExplanation.trim(),
        suggested_adjustment_notes: suggestedNotes.trim(),
        predicted_category: selectedDisease?.risk_category,
        predicted_10yr_risk_pct: selectedDisease
          ? Number((selectedDisease.fused_absolute_risk_10yr * 100).toFixed(1))
          : undefined,
        prs_z: selectedDisease?.prs_standardized_z ?? 0,
        prs_percentile: selectedDisease?.prs_percentile ?? 50,
        patient_features: analysisResult.patient_summary || {},
      });

      setSuccessMsg(
        res.message ||
          'Specialist calibration saved to database and enabled for future VCF predictions.'
      );
      setClinicalExplanation('');
      setSuggestedNotes('');
      const updated = await fetchClinicianFeedback(selectedDiseaseId);
      setExistingReviews(updated);
    } catch (err: any) {
      setErrorMsg(err?.message || 'Unable to submit feedback.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-slate-900/55 backdrop-blur-xs p-4">
      <div className="flex flex-col max-h-[90vh] w-full max-w-2xl rounded-2xl bg-white shadow-2xl border border-slate-200 overflow-hidden">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-slate-200 bg-indigo-50/70 px-5 py-4">
          <div className="flex items-center space-x-2.5">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-xs">
              <Stethoscope className="h-4.5 w-4.5" />
            </div>
            <div>
              <h3 className="text-sm font-bold text-slate-900">
                Clinician / Specialist Feedback &amp; Model Calibration
              </h3>
              <p className="text-[11px] text-slate-600">
                Report {analysisResult.analysis_id} &bull; Stored in MongoDB Atlas to calibrate future VCF predictions
              </p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 hover:bg-slate-200/70 hover:text-slate-700"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Scrollable Content */}
        <div className="flex-1 overflow-y-auto p-5 space-y-4">
          {errorMsg && (
            <div className="flex items-start space-x-2 rounded-xl border border-rose-200 bg-rose-50 p-3 text-xs text-rose-800">
              <AlertCircle className="h-4 w-4 text-rose-600 shrink-0 mt-0.5" />
              <span>{errorMsg}</span>
            </div>
          )}

          {successMsg && (
            <div className="flex items-start space-x-2 rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-xs text-emerald-900">
              <CheckCircle2 className="h-4 w-4 text-emerald-600 shrink-0 mt-0.5" />
              <span>{successMsg}</span>
            </div>
          )}

          <form onSubmit={handleSubmit} className="space-y-3.5">
            {/* Disease Selector + Current System Output */}
            <div className="rounded-xl border border-slate-200 bg-slate-50 p-3.5 space-y-2">
              <label className="block text-[11px] font-bold uppercase tracking-wider text-slate-600">
                Condition / Prediction Being Reviewed
              </label>
              <select
                value={selectedDiseaseId}
                onChange={(e) => setSelectedDiseaseId(e.target.value)}
                className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-semibold text-slate-800 focus:border-indigo-500 focus:outline-none"
              >
                {diseaseRisks.map((d) => (
                  <option key={d.disease_id} value={d.disease_id}>
                    {d.disease_name} — {d.risk_category} ({(d.fused_absolute_risk_10yr * 100).toFixed(1)}% 10-Yr Risk, PRS {d.prs_percentile.toFixed(0)}th %ile)
                  </option>
                ))}
              </select>
            </div>

            {/* Doctor Identity */}
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
              <div>
                <label className="block text-[11px] font-bold text-slate-700 mb-1">
                  Doctor / Specialist Full Name *
                </label>
                <input
                  type="text"
                  required
                  placeholder="Dr. Ananya Rao"
                  value={doctorName}
                  onChange={(e) => setDoctorName(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs focus:border-indigo-500 focus:outline-none"
                />
              </div>

              <div>
                <label className="block text-[11px] font-bold text-slate-700 mb-1">
                  Medical Specialization *
                </label>
                <input
                  type="text"
                  required
                  placeholder="Oncologist / Cardiologist / MD"
                  value={specialization}
                  onChange={(e) => setSpecialization(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs focus:border-indigo-500 focus:outline-none"
                />
              </div>

              <div>
                <label className="block text-[11px] font-bold text-slate-700 mb-1">
                  Medical Council / Reg. ID *
                </label>
                <input
                  type="text"
                  required
                  placeholder="KMC-98421 / NMC-..."
                  value={registrationId}
                  onChange={(e) => setRegistrationId(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs focus:border-indigo-500 focus:outline-none"
                />
              </div>

              <div>
                <label className="block text-[11px] font-bold text-slate-700 mb-1">
                  Hospital / Clinic Name
                </label>
                <input
                  type="text"
                  placeholder="SIMS / Manipal Hospital"
                  value={institution}
                  onChange={(e) => setInstitution(e.target.value)}
                  className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs focus:border-indigo-500 focus:outline-none"
                />
              </div>
            </div>

            <div>
              <label className="block text-[11px] font-bold text-slate-700 mb-1">
                Clinician Email (Optional, kept private)
              </label>
              <input
                type="email"
                placeholder="doctor@hospital.org"
                value={doctorEmail}
                onChange={(e) => setDoctorEmail(e.target.value)}
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs focus:border-indigo-500 focus:outline-none"
              />
            </div>

            {/* Clinical Verdict */}
            <div>
              <label className="block text-[11px] font-bold text-slate-700 mb-1">
                Clinical Verification Verdict *
              </label>
              <select
                value={verdict}
                onChange={(e) => setVerdict(e.target.value as any)}
                className="w-full rounded-xl border border-slate-300 bg-white px-3 py-2 text-xs font-medium text-slate-800 focus:border-indigo-500 focus:outline-none"
              >
                {VERDICT_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>

            {/* Clinical Explanation */}
            <div>
              <label className="block text-[11px] font-bold text-slate-700 mb-1">
                Clinical Findings &amp; Why Prediction Should Change *
              </label>
              <textarea
                rows={3}
                required
                placeholder="Example: Patient biopsy & mammography are negative (no cancer). Elevated PRS is driven by non-coding proxy SNPs without family/clinical pathology."
                value={clinicalExplanation}
                onChange={(e) => setClinicalExplanation(e.target.value)}
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs focus:border-indigo-500 focus:outline-none"
              />
            </div>

            <div>
              <label className="block text-[11px] font-bold text-slate-700 mb-1">
                Suggested Feature / Data Model Adjustment (Optional)
              </label>
              <input
                type="text"
                placeholder="e.g., Down-weight benign proxy loci or verify lifestyle/family history threshold"
                value={suggestedNotes}
                onChange={(e) => setSuggestedNotes(e.target.value)}
                className="w-full rounded-xl border border-slate-300 px-3 py-2 text-xs focus:border-indigo-500 focus:outline-none"
              />
            </div>

            <div className="flex items-center justify-between pt-2">
              <div className="flex items-center space-x-1.5 text-[11px] text-slate-500">
                <ShieldCheck className="h-3.5 w-3.5 text-indigo-600" />
                <span>Calibrates future VCF predictions safely within clinical bounds</span>
              </div>

              <button
                type="submit"
                disabled={submitting}
                className="inline-flex items-center space-x-1.5 rounded-xl bg-indigo-600 px-4 py-2 text-xs font-bold text-white hover:bg-indigo-700 disabled:opacity-50 transition-colors shadow-xs"
              >
                <Send className="h-3.5 w-3.5" />
                <span>{submitting ? 'Saving...' : 'Submit Specialist Review'}</span>
              </button>
            </div>
          </form>

          {/* Existing Specialist Reviews for Selected Disease */}
          {existingReviews.length > 0 && (
            <div className="border-t border-slate-200 pt-4 space-y-2">
              <h4 className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
                Stored Specialist Reviews for {selectedDisease?.disease_name} ({existingReviews.length})
              </h4>
              <div className="space-y-2 max-h-40 overflow-y-auto">
                {existingReviews.map((rev) => (
                  <div
                    key={rev.feedback_id}
                    className="rounded-xl border border-slate-200 bg-slate-50 p-2.5 text-[11px] text-slate-700"
                  >
                    <div className="flex items-center justify-between font-bold text-slate-900">
                      <span>
                        Dr. {rev.doctor_name} ({rev.specialization}) &bull; Reg: {rev.medical_registration_id}
                      </span>
                      <span className="rounded-full bg-indigo-100 text-indigo-800 px-2 py-0.5 text-[10px] uppercase">
                        {rev.verdict.replace('_', ' ')}
                      </span>
                    </div>
                    <p className="mt-1 text-slate-600">{rev.clinical_explanation}</p>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
