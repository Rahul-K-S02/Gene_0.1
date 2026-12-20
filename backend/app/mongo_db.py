import json
import logging
import math
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, List, Optional
from app.config import settings

logger = logging.getLogger("generisk.mongodb")

class MongoService:
    def __init__(self):
        self.is_connected = False
        self.client = None
        self.db = None
        self._init_connection()

    def _init_connection(self):
        if settings.MONGODB_URI:
            try:
                import pymongo
                self.client = pymongo.MongoClient(
                    settings.MONGODB_URI,
                    serverSelectionTimeoutMS=3000
                )
                # Verify connection
                self.client.admin.command('ping')
                self.db = self.client[settings.MONGODB_DB_NAME]
                self.is_connected = True
                logger.info(f"Connected to remote MongoDB Atlas database: {settings.MONGODB_DB_NAME}")
                return
            except Exception as e:
                logger.warning(f"MongoDB Atlas connection failed: {e}. Falling back to persistent document store.")
                self.is_connected = False
        
        # Local document store fallback using SQLite table in data/doc_store.db
        self._init_local_doc_store()

    def _init_local_doc_store(self):
        if not getattr(self, "doc_db_path", None):
            self.doc_db_path = settings.DATA_DIR / "generisk_docs.db"
        with sqlite3.connect(str(self.doc_db_path)) as conn:
            cursor = conn.cursor()
            cursor.execute("""
                CREATE TABLE IF NOT EXISTS document_collections (
                    collection_name TEXT NOT NULL,
                    doc_id TEXT NOT NULL,
                    user_id TEXT,
                    created_at TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    PRIMARY KEY (collection_name, doc_id)
                );
            """)
            cursor.execute("CREATE INDEX IF NOT EXISTS idx_doc_user ON document_collections(collection_name, user_id);")
            conn.commit()
        logger.info(f"Initialized local document store at {self.doc_db_path}")

    # --- User Management ---
    def create_user(self, user_doc: Dict[str, Any]) -> bool:
        if self.is_connected and self.db is not None:
            try:
                self.db.users.create_index("email", unique=True)
                self.db.users.insert_one(user_doc)
                return True
            except Exception as ex:
                logger.warning(f"MongoDB create_user failed: {ex}")
                return False

        # Fallback local doc store
        try:
            with sqlite3.connect(str(self.doc_db_path)) as conn:
                cursor = conn.cursor()
                cursor.execute(
                    "INSERT INTO document_collections (collection_name, doc_id, user_id, created_at, payload) VALUES (?, ?, ?, ?, ?)",
                    ("users", user_doc["user_id"], user_doc["email"], user_doc["created_at"], json.dumps(user_doc))
                )
                conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False
        except Exception as e:
            logger.error(f"Doc store error in create_user: {e}")
            return False

    def find_user_by_email(self, email: str) -> Optional[Dict[str, Any]]:
        clean_email = email.lower().strip()
        if self.is_connected and self.db is not None:
            try:
                res = self.db.users.find_one({"email": clean_email}, {"_id": 0})
                return dict(res) if res else None
            except Exception:
                pass

        # Fallback
        with sqlite3.connect(str(self.doc_db_path)) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT payload FROM document_collections WHERE collection_name = 'users' AND user_id = ?",
                (clean_email,)
            )
            row = cursor.fetchone()
            return json.loads(row[0]) if row else None

    # --- Analysis History ---
    def save_analysis_history(self, history_doc: Dict[str, Any]) -> str:
        doc_id = history_doc.get("history_id", f"hist_{int(datetime.utcnow().timestamp())}")
        history_doc["history_id"] = doc_id
        user_id = history_doc.get("user_id", "guest")

        if self.is_connected and self.db is not None:
            try:
                self.db.analysis_history.insert_one(history_doc)
                return doc_id
            except Exception as ex:
                logger.warning(f"MongoDB save_history failed: {ex}")

        # Fallback
        with sqlite3.connect(str(self.doc_db_path)) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT OR REPLACE INTO document_collections (collection_name, doc_id, user_id, created_at, payload) VALUES (?, ?, ?, ?, ?)",
                ("analysis_history", doc_id, user_id, history_doc.get("timestamp", datetime.utcnow().isoformat()), json.dumps(history_doc))
            )
            conn.commit()
        return doc_id

    def get_user_history(self, user_id: str, limit: int = 20) -> List[Dict[str, Any]]:
        if self.is_connected and self.db is not None:
            try:
                cursor = self.db.analysis_history.find(
                    {"user_id": user_id}, {"_id": 0}
                ).sort("timestamp", -1).limit(limit)
                return list(cursor)
            except Exception as ex:
                logger.warning(f"MongoDB get_history failed: {ex}")

        # Fallback
        with sqlite3.connect(str(self.doc_db_path)) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "SELECT payload FROM document_collections WHERE collection_name = 'analysis_history' AND user_id = ? ORDER BY created_at DESC LIMIT ?",
                (user_id, limit)
            )
            rows = cursor.fetchall()
            return [json.loads(r[0]) for r in rows]

    def delete_history_item(self, doc_id: str, user_id: str) -> bool:
        if self.is_connected and self.db is not None:
            try:
                self.db.analysis_history.delete_one({"history_id": doc_id, "user_id": user_id})
                return True
            except Exception:
                return False

        with sqlite3.connect(str(self.doc_db_path)) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "DELETE FROM document_collections WHERE collection_name = 'analysis_history' AND doc_id = ? AND user_id = ?",
                (doc_id, user_id)
            )
            conn.commit()
            return cursor.rowcount > 0

    # --- Clinician / Specialist Feedback & Calibration ---
    def save_clinician_feedback(self, feedback_doc: Dict[str, Any]) -> str:
        feedback_id = feedback_doc.get("feedback_id", f"fb_{int(datetime.utcnow().timestamp() * 1000)}")
        feedback_doc["feedback_id"] = feedback_id
        disease_id = feedback_doc.get("disease_id", "unknown")

        if self.is_connected and self.db is not None:
            try:
                self.db.clinician_feedback.insert_one(dict(feedback_doc))
                return feedback_id
            except Exception as ex:
                logger.warning(f"MongoDB save_clinician_feedback failed: {ex}")

        # Fallback local persistent document store
        with sqlite3.connect(str(self.doc_db_path)) as conn:
            cursor = conn.cursor()
            cursor.execute(
                "INSERT OR REPLACE INTO document_collections (collection_name, doc_id, user_id, created_at, payload) VALUES (?, ?, ?, ?, ?)",
                (
                    "clinician_feedback",
                    feedback_id,
                    disease_id,
                    feedback_doc.get("timestamp", datetime.utcnow().isoformat() + "Z"),
                    json.dumps(feedback_doc),
                ),
            )
            conn.commit()
        return feedback_id

    def get_clinician_feedback(self, disease_id: Optional[str] = None, limit: int = 100) -> List[Dict[str, Any]]:
        if self.is_connected and self.db is not None:
            try:
                query = {"disease_id": disease_id} if disease_id else {}
                cursor = self.db.clinician_feedback.find(query, {"_id": 0}).sort("timestamp", -1).limit(limit)
                return list(cursor)
            except Exception as ex:
                logger.warning(f"MongoDB get_clinician_feedback failed: {ex}")

        with sqlite3.connect(str(self.doc_db_path)) as conn:
            cursor = conn.cursor()
            if disease_id:
                cursor.execute(
                    "SELECT payload FROM document_collections WHERE collection_name = 'clinician_feedback' AND user_id = ? ORDER BY created_at DESC LIMIT ?",
                    (disease_id, limit),
                )
            else:
                cursor.execute(
                    "SELECT payload FROM document_collections WHERE collection_name = 'clinician_feedback' ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                )
            rows = cursor.fetchall()
            return [json.loads(r[0]) for r in rows]

    def compute_clinician_calibration(
        self,
        disease_id: str,
        prs_z: float,
        patient_features: Dict[str, Any],
        preloaded_records: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """
        Computes a bounded, similarity-weighted risk calibration multiplier for a disease
        based on stored specialist corrections. Raw PRS math stays untouched; only the
        late-fusion relative risk receives a bounded adjustment in [0.65, 1.45].
        """
        if preloaded_records is not None:
            records = [r for r in preloaded_records if r.get("disease_id") == disease_id]
        else:
            records = self.get_clinician_feedback(disease_id=disease_id, limit=100)
        if not records:
            return {"multiplier": 1.0, "review_count": 0, "notes": []}

        verdict_targets = {
            "false_positive": -0.35,
            "overestimated": -0.20,
            "false_negative": 0.35,
            "underestimated": 0.20,
            "confirmed_accurate": 0.0,
        }

        weighted_delta_sum = 0.0
        weight_total = 0.0
        notes: List[str] = []

        cur_bmi = float(patient_features.get("bmi", 25.0) or 25.0)
        cur_sbp = float(patient_features.get("systolic_bp", 120.0) or 120.0)
        cur_act = float(patient_features.get("physical_activity", 2.0) or 2.0)
        cur_age = float(patient_features.get("age", 45.0) or 45.0)

        for rec in records:
            verdict = str(rec.get("verdict", "")).lower().strip()
            delta = verdict_targets.get(verdict, 0.0)
            pf = rec.get("patient_features") or {}
            rec_prs_z = float(rec.get("prs_z", 0.0) or 0.0)
            rec_bmi = float(pf.get("bmi", cur_bmi) or cur_bmi)
            rec_sbp = float(pf.get("systolic_bp", cur_sbp) or cur_sbp)
            rec_act = float(pf.get("physical_activity", cur_act) or cur_act)
            rec_age = float(pf.get("age", cur_age) or cur_age)

            # Standardized feature distance so similar profiles receive strongest calibration
            dist_sq = (
                ((prs_z - rec_prs_z) / 1.0) ** 2
                + ((cur_bmi - rec_bmi) / 6.0) ** 2
                + ((cur_sbp - rec_sbp) / 20.0) ** 2
                + ((cur_act - rec_act) / 3.0) ** 2
                + ((cur_age - rec_age) / 15.0) ** 2
            )
            sim = math.exp(-0.25 * dist_sq)
            # Keep a small disease-level baseline weight (0.15) for systemic bias corrections
            w = max(0.15, sim)

            weighted_delta_sum += w * delta
            weight_total += w

            if len(notes) < 3 and rec.get("doctor_name"):
                exp_snippet = str(rec.get("clinical_explanation", "")).strip()
                if len(exp_snippet) > 160:
                    exp_snippet = exp_snippet[:157] + "..."
                notes.append(
                    f"Dr. {rec.get('doctor_name')} ({rec.get('specialization', 'Specialist')}, "
                    f"Reg: {rec.get('medical_registration_id', 'Verified')}) [{verdict.replace('_', ' ').title()}]: {exp_snippet}"
                )

        if weight_total <= 0:
            return {"multiplier": 1.0, "review_count": len(records), "notes": notes}

        avg_delta = weighted_delta_sum / weight_total
        # Smooth shrinkage: 1 review -> 0.65 strength, >=3 reviews -> >=0.85 strength
        strength = len(records) / (len(records) + 0.6)
        multiplier = round(max(0.65, min(1.45, 1.0 + avg_delta * strength)), 3)

        return {
            "multiplier": multiplier,
            "review_count": len(records),
            "notes": notes,
        }

mongo_service = MongoService()
