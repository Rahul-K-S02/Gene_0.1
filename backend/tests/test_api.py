import pytest
from fastapi.testclient import TestClient
from app.main import app
from app.database import init_tables

@pytest.fixture(autouse=True)
def setup_api_env():
    init_tables()

client = TestClient(app)

def test_health_endpoint():
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert data["status"] == "online"
    assert data["service"] == "GeneRisk"

def test_supported_panel_endpoint():
    response = client.get("/api/v1/supported-panel")
    assert response.status_code == 200
    data = response.json()
    assert isinstance(data, list)

def test_demo_samples_endpoint():
    response = client.get("/api/v1/demo-samples")
    assert response.status_code == 200
    samples = response.json()
    assert len(samples) >= 4
    assert "sample_cad_high" in [s["id"] for s in samples]

def test_analyze_endpoint_json_payload():
    payload = {
        "lifestyle": {
            "age": 50,
            "sex": "male",
            "bmi": 28.0,
            "smoking_status": "former",
            "physical_activity_hours_per_week": 2.0,
            "mediterranean_diet_score": 6,
            "systolic_bp": 130,
            "sleep_hours": 7.0,
            "alcohol_drinks_per_week": 3.0,
            "family_history_cad": True,
            "family_history_t2d": False,
            "family_history_ad": False
        },
        "genomic_data": {
            "rs1333049": 2.0,
            "rs693": 1.0,
            "rs7903146": 1.0,
            "rs4149056": 1.0
        },
        "language": "en"
    }
    
    response = client.post("/api/v1/analyze", json=payload)
    assert response.status_code == 200
    data = response.json()
    
    assert "analysis_id" in data
    assert len(data["disease_risks"]) > 0
    assert "pdf_report_base64" in data
    assert data["pdf_report_base64"] is not None
    assert len(data["ai_lifestyle_prescriptions"]) >= 2

def test_simulate_endpoint():
    payload = {
        "disease_id": "cad",
        "base_prs_percentile": 85.0,
        "base_prs_z": 1.04,
        "lifestyle": {
            "age": 50,
            "sex": "male",
            "bmi": 32.0,
            "smoking_status": "current",
            "physical_activity_hours_per_week": 0.0,
            "mediterranean_diet_score": 3,
            "systolic_bp": 150,
            "sleep_hours": 5.5,
            "alcohol_drinks_per_week": 10.0,
            "family_history_cad": True,
            "family_history_t2d": False,
            "family_history_ad": False
        }
    }
    
    response = client.post("/api/v1/simulate", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert "simulated_relative_risk" in data
    assert "simulated_absolute_risk_10yr" in data
    assert len(data["actionable_levers"]) > 0

def test_chat_endpoint():
    payload = {
        "question": "What does my 9p21.3 result mean?",
        "report_summary": {"highest_risk": "Coronary Artery Disease", "percentile": 88.0},
        "language": "en"
    }
    response = client.post("/api/v1/chat", json=payload)
    assert response.status_code == 200
    data = response.json()
    assert "answer" in data
    assert len(data["answer"]) > 20

def test_chat_and_agent_receive_full_report_context():
    full_report_context = {
        "analysis_id": "GR-20261218-TEST",
        "generated_at": "2026-12-18T14:25:00Z",
        "patient_summary": {
            "age": 24,
            "sex": "male",
            "bmi": 23.4,
            "smoking_status": "never",
            "physical_activity": 0.0,
            "systolic_bp": 128,
            "diastolic_bp": 82,
            "diet_score": 6,
            "sleep_hours": 9.0,
        },
        "disease_risks": [
            {
                "disease_id": "htn",
                "disease_name": "Essential Hypertension",
                "combined_percentile": 53.0,
                "prs_percentile": 50.0,
                "prs_standardized_z": 0.0,
                "risk_category": "Elevated",
                "fused_relative_risk": 1.32,
                "fused_absolute_risk_10yr_pct": 18.7,
                "genetic_contribution_pct": 34.0,
                "lifestyle_contribution_pct": 66.0,
                "snps_found": 0,
                "snps_total": 20,
                "key_risk_drivers": ["Physical inactivity (0 hrs/wk)"],
                "top_shap_drivers": [{"feature": "Physical Activity", "impact": 0.21}],
            }
        ],
        "clinvar_pathogenic_findings": [],
        "pharmgkb_alerts": [],
        "ai_lifestyle_prescriptions": ["Initiate 150-300 min/week moderate aerobic activity."],
    }

    from app.rag_pipeline import rag_pipeline
    formatted = rag_pipeline._format_report_context(full_report_context)
    assert "Essential Hypertension" in formatted
    assert "18.7%" in formatted
    assert "Combined=53.0th %ile" in formatted
    assert "DNA PRS=50.0th %ile" in formatted
    assert "Physical Activity: +0.2100" in formatted

    res_chat = client.post("/api/v1/chat", json={
        "question": "Explain my Essential Hypertension 10-year risk and PRS.",
        "report_summary": full_report_context,
        "language": "en",
    })
    assert res_chat.status_code == 200
    assert "Essential Hypertension" in res_chat.json()["answer"]

    res_agent = client.post("/api/v1/agent-chat", json={
        "message": "What does my active report say about my blood pressure and activity?",
        "conversation_history": [],
        "patient_context": full_report_context,
        "language": "en",
    })
    assert res_agent.status_code == 200
    assert "Essential Hypertension" in res_agent.json()["reply"] or len(res_agent.json()["reply"]) > 20

def test_clinician_feedback_stores_and_calibrates_future_predictions(tmp_path, monkeypatch):
    from app.mongo_db import mongo_service

    # Isolate document store in tmp_path so production MongoDB/local DB is untouched
    monkeypatch.setattr(mongo_service, "is_connected", False)
    monkeypatch.setattr(mongo_service, "db", None)
    monkeypatch.setattr(mongo_service, "doc_db_path", tmp_path / "test_docs.db")
    mongo_service._init_local_doc_store()

    patient_payload = {
        "lifestyle": {
            "age": 49,
            "sex": "female",
            "bmi": 28.0,
            "smoking_status": "never",
            "physical_activity_hours_per_week": 1.0,
            "mediterranean_diet_score": 5,
            "systolic_bp": 124,
            "sleep_hours": 7.0,
            "alcohol_drinks_per_week": 4.0,
            "family_history_cad": False,
            "family_history_t2d": False,
            "family_history_ad": False,
        },
        "genomic_data": {"rs2981582": 2.0, "rs3803662": 2.0},
        "language": "en",
    }

    before_res = client.post("/api/v1/analyze", json=patient_payload)
    assert before_res.status_code == 200
    before_data = before_res.json()
    bc_before = next(d for d in before_data["disease_risks"] if d["disease_id"] == "breast_cancer")
    assert bc_before["clinician_review_count"] == 0
    assert bc_before["clinician_calibration_multiplier"] == 1.0

    # Specialist submits False Positive feedback (no cancer confirmed clinically)
    fb_res = client.post("/api/v1/clinician-feedback", json={
        "analysis_id": before_data["analysis_id"],
        "disease_id": "breast_cancer",
        "disease_name": "Breast Cancer",
        "doctor_name": "Ananya Rao",
        "specialization": "Medical Oncologist",
        "medical_registration_id": "KMC-98421",
        "institution": "City Cancer Institute",
        "verdict": "false_positive",
        "actual_clinical_outcome": False,
        "clinical_explanation": "Biopsy and bilateral mammography are completely negative; patient has no cancer.",
        "prs_z": bc_before["prs_standardized_z"],
        "prs_percentile": bc_before["prs_percentile"],
        "patient_features": before_data["patient_summary"],
    })
    assert fb_res.status_code == 200
    assert fb_res.json()["status"] == "saved"

    list_res = client.get("/api/v1/clinician-feedback?disease_id=breast_cancer")
    assert list_res.status_code == 200
    assert len(list_res.json()) == 1
    assert list_res.json()[0]["medical_registration_id"] == "KMC-98421"

    # Subsequent VCF/genomic prediction for similar patient is calibrated downward transparently
    after_res = client.post("/api/v1/analyze", json=patient_payload)
    assert after_res.status_code == 200
    bc_after = next(d for d in after_res.json()["disease_risks"] if d["disease_id"] == "breast_cancer")
    assert bc_after["clinician_review_count"] == 1
    assert bc_after["clinician_calibration_multiplier"] < 1.0
    assert bc_after["fused_relative_risk"] <= bc_before["fused_relative_risk"]
    assert any("KMC-98421" in n for n in bc_after["clinician_notes"])

def test_fresh_empty_sqlite_fallback_seeds_and_recovers(tmp_path, monkeypatch):
    from app.config import settings
    from app.database import db_manager

    fresh_db = tmp_path / "fresh_container.db"
    monkeypatch.setattr(settings, "LOCAL_DB_PATH", fresh_db)
    monkeypatch.setattr(settings, "TURSO_DATABASE_URL", "")
    monkeypatch.setattr(db_manager, "is_turso_active", False)
    db_manager._init_local_db()

    panel_res = client.get("/api/v1/supported-panel")
    assert panel_res.status_code == 200
    assert len(panel_res.json()) >= 15

    analyze_res = client.post("/api/v1/analyze", json={
        "lifestyle": {
            "age": 35,
            "sex": "male",
            "bmi": 24.5,
            "smoking_status": "never",
            "physical_activity_hours_per_week": 3.0,
            "mediterranean_diet_score": 7,
            "systolic_bp": 120,
            "sleep_hours": 7.5,
            "alcohol_drinks_per_week": 1.0,
            "family_history_cad": False,
            "family_history_t2d": False,
            "family_history_ad": False,
        },
        "genomic_data": {"rs1333049": 1.0},
        "language": "en",
    })
    assert analyze_res.status_code == 200
    assert len(analyze_res.json()["disease_risks"]) >= 5
