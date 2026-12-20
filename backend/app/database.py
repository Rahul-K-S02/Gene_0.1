import json
import logging
import sqlite3
import time
import urllib.request
import urllib.error
from pathlib import Path
from typing import Any, List, Dict, Optional, Tuple

from app.config import settings

logger = logging.getLogger("generisk.database")

class DatabaseManager:
    def __init__(self):
        self.is_turso_active = False
        self.last_used_source = "sqlite"
        self._turso_retry_after = 0.0
        self._init_local_db()
        self._check_turso_connection()

    def _init_local_db(self):
        """Initializes local SQLite tables."""
        settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(str(settings.LOCAL_DB_PATH), check_same_thread=False) as conn:
            cursor = conn.cursor()
            cursor.executescript("""
            CREATE TABLE IF NOT EXISTS gwas_weights (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                rsid TEXT NOT NULL,
                chromosome TEXT NOT NULL,
                position INTEGER NOT NULL,
                gene TEXT NOT NULL,
                disease_id TEXT NOT NULL,
                disease_name TEXT NOT NULL,
                effect_allele TEXT NOT NULL,
                other_allele TEXT NOT NULL,
                beta REAL NOT NULL,
                maf REAL NOT NULL,
                p_value REAL NOT NULL,
                source_pmid TEXT,
                UNIQUE(rsid, disease_id)
            );
            CREATE INDEX IF NOT EXISTS idx_gwas_rsid ON gwas_weights(rsid);
            CREATE INDEX IF NOT EXISTS idx_gwas_disease ON gwas_weights(disease_id);

            CREATE TABLE IF NOT EXISTS clinvar_variants (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                rsid TEXT NOT NULL,
                chromosome TEXT,
                position INTEGER,
                gene TEXT NOT NULL,
                clinical_significance TEXT NOT NULL,
                review_status TEXT,
                phenotype TEXT NOT NULL,
                accession TEXT,
                UNIQUE(rsid, phenotype)
            );
            CREATE INDEX IF NOT EXISTS idx_clinvar_rsid ON clinvar_variants(rsid);

            CREATE TABLE IF NOT EXISTS pharmgkb_variants (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                rsid TEXT NOT NULL,
                gene TEXT NOT NULL,
                drug TEXT NOT NULL,
                phenotype_category TEXT NOT NULL,
                clinical_recommendation TEXT NOT NULL,
                level_of_evidence TEXT NOT NULL,
                variant_allele TEXT,
                UNIQUE(rsid, drug)
            );
            CREATE INDEX IF NOT EXISTS idx_pharmgkb_rsid ON pharmgkb_variants(rsid);

            CREATE TABLE IF NOT EXISTS disease_reference_stats (
                disease_id TEXT PRIMARY KEY,
                disease_name TEXT NOT NULL,
                mean_raw_prs REAL NOT NULL,
                sd_raw_prs REAL NOT NULL,
                baseline_10yr_risk REAL NOT NULL,
                lifestyle_weight REAL NOT NULL DEFAULT 0.40,
                genetic_weight REAL NOT NULL DEFAULT 0.60
            );

            CREATE TABLE IF NOT EXISTS sync_state (
                service_name TEXT PRIMARY KEY,
                last_synced_at TEXT NOT NULL,
                record_count INTEGER NOT NULL,
                status TEXT NOT NULL,
                details TEXT
            );
            """)
            conn.commit()
        self._seed_local_fallback_if_empty()
        logger.info(f"Local SQLite database initialized at {settings.LOCAL_DB_PATH}")

    def _seed_local_fallback_if_empty(self):
        """
        Ensures local SQLite fallback always holds curated GWAS, ClinVar, and PharmGKB
        reference panels so ephemeral containers (e.g. AWS ECS) never return 0 diseases
        even if remote Turso has a transient network hiccup.
        """
        fallback_gwas = [
            ("rs1333049", "9", 22125503, "CDKN2A/CDKN2B", "cad", "Coronary Artery Disease", "C", "G", 0.38, 0.47, 1.2e-52, "PMID:17554300"),
            ("rs693", "2", 21237554, "APOB", "cad", "Coronary Artery Disease", "T", "C", 0.22, 0.35, 3.4e-18, "PMID:23974872"),
            ("rs10455872", "6", 160952763, "LPA", "cad", "Coronary Artery Disease", "G", "A", 0.45, 0.07, 8.9e-31, "PMID:20031589"),
            ("rs11591147", "1", 55505647, "PCSK9", "cad", "Coronary Artery Disease", "T", "G", -0.42, 0.02, 4.1e-12, "PMID:18451296"),
            ("rs7903146", "10", 114758349, "TCF7L2", "t2d", "Type 2 Diabetes", "T", "C", 0.35, 0.30, 1.0e-110, "PMID:16415884"),
            ("rs5215", "11", 17408630, "KCNJ11", "t2d", "Type 2 Diabetes", "T", "C", 0.16, 0.40, 2.3e-14, "PMID:17463248"),
            ("rs1801282", "3", 12393125, "PPARG", "t2d", "Type 2 Diabetes", "G", "C", -0.14, 0.12, 1.1e-11, "PMID:10940562"),
            ("rs9939609", "16", 53820527, "FTO", "t2d", "Type 2 Diabetes", "A", "T", 0.21, 0.42, 4.5e-26, "PMID:17434869"),
            ("rs429358", "19", 45411941, "APOE", "ad", "Alzheimer's Disease", "C", "T", 1.15, 0.15, 1.0e-300, "PMID:8341653"),
            ("rs7412", "19", 45412079, "APOE", "ad", "Alzheimer's Disease", "T", "C", -0.65, 0.08, 1.0e-85, "PMID:8341653"),
            ("rs11136000", "8", 27463218, "CLU", "ad", "Alzheimer's Disease", "T", "C", -0.16, 0.36, 1.4e-25, "PMID:19734903"),
            ("rs699", "1", 230710048, "AGT", "htn", "Essential Hypertension", "T", "C", 0.19, 0.41, 2.1e-15, "PMID:1388688"),
            ("rs1799983", "7", 150699478, "NOS3", "htn", "Essential Hypertension", "T", "G", 0.16, 0.33, 4.4e-12, "PMID:9925695"),
            ("rs5186", "3", 148858145, "AGTR1", "htn", "Essential Hypertension", "C", "A", 0.14, 0.28, 1.5e-09, "PMID:7911186"),
            ("rs2981582", "10", 123348123, "FGFR2", "breast_cancer", "Breast Cancer", "T", "C", 0.26, 0.38, 2.0e-65, "PMID:17529967"),
            ("rs3803662", "16", 52589123, "TOX3", "breast_cancer", "Breast Cancer", "T", "C", 0.22, 0.26, 1.4e-40, "PMID:17529967"),
            ("rs889312", "5", 56081234, "MAP3K1", "breast_cancer", "Breast Cancer", "C", "A", 0.15, 0.31, 8.8e-19, "PMID:17529967"),
            ("rs13281615", "8", 128394123, "8q24", "breast_cancer", "Breast Cancer", "G", "A", 0.17, 0.42, 4.2e-24, "PMID:17529967"),
        ]
        fallback_clinvar = [
            ("rs80357906", "17", 43094860, "BRCA1", "Pathogenic", "reviewed by expert panel", "Hereditary Breast and Ovarian Cancer Syndrome", "VCV000055407"),
            ("rs80359550", "13", 32340300, "BRCA2", "Pathogenic", "reviewed by expert panel", "Hereditary Breast and Ovarian Cancer Syndrome", "VCV000052447"),
            ("rs121908028", "19", 11200140, "LDLR", "Pathogenic", "criteria provided, multiple submitters", "Familial Hypercholesterolemia 1", "VCV000003648"),
            ("rs429358", "19", 45411941, "APOE", "Risk Factor", "reviewed by expert panel", "Alzheimer Disease, Late-Onset, Susceptibility To", "VCV000017842"),
            ("rs121913627", "14", 23887010, "MYH7", "Pathogenic", "criteria provided, multiple submitters", "Hypertrophic Cardiomyopathy 1", "VCV000014092"),
            ("rs121912497", "11", 2593450, "KCNQ1", "Pathogenic", "criteria provided, multiple submitters", "Long QT Syndrome 1", "VCV000004121"),
        ]
        fallback_pharmgkb = [
            ("rs4244285", "CYP2C19", "Clopidogrel", "Metabolism / Efficacy", "CYP2C19 *2 reduces active metabolite formation. Consider alternative antiplatelet therapy (Prasugrel/Ticagrelor).", "Level 1A", "*2"),
            ("rs4149056", "SLCO1B1", "Simvastatin", "Toxicity / Myopathy", "SLCO1B1 *5 impairs hepatic uptake and raises myopathy risk. Avoid high-dose simvastatin; consider rosuvastatin.", "Level 1A", "*5"),
            ("rs9923231", "VKORC1", "Warfarin", "Dosage Sensitivity", "VKORC1 -1639G>A increases warfarin sensitivity. Reduce initial maintenance dose by 25-50%.", "Level 1A", "-1639A"),
        ]
        try:
            with sqlite3.connect(str(settings.LOCAL_DB_PATH), check_same_thread=False) as conn:
                cur = conn.cursor()
                if cur.execute("SELECT COUNT(*) FROM gwas_weights").fetchone()[0] == 0:
                    cur.executemany(
                        "INSERT OR IGNORE INTO gwas_weights (rsid, chromosome, position, gene, disease_id, disease_name, effect_allele, other_allele, beta, maf, p_value, source_pmid) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                        fallback_gwas,
                    )
                if cur.execute("SELECT COUNT(*) FROM clinvar_variants").fetchone()[0] == 0:
                    cur.executemany(
                        "INSERT OR IGNORE INTO clinvar_variants (rsid, chromosome, position, gene, clinical_significance, review_status, phenotype, accession) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        fallback_clinvar,
                    )
                if cur.execute("SELECT COUNT(*) FROM pharmgkb_variants").fetchone()[0] == 0:
                    cur.executemany(
                        "INSERT OR IGNORE INTO pharmgkb_variants (rsid, gene, drug, phenotype_category, clinical_recommendation, level_of_evidence, variant_allele) VALUES (?, ?, ?, ?, ?, ?, ?)",
                        fallback_pharmgkb,
                    )
                conn.commit()
        except Exception as ex:
            logger.warning(f"Local fallback seed check skipped: {ex}")

    def _check_turso_connection(self):
        """Verifies remote Turso connection via LibSQL pipeline API with retry."""
        if not settings.TURSO_DATABASE_URL or not settings.TURSO_AUTH_TOKEN:
            self.is_turso_active = False
            return

        base_url = settings.TURSO_DATABASE_URL.replace("libsql://", "https://")
        url = f"{base_url}/v2/pipeline"
        payload = json.dumps({
            "requests": [{"type": "execute", "stmt": {"sql": "SELECT 1;"}}]
        }).encode("utf-8")

        for attempt in range(2):
            try:
                req = urllib.request.Request(
                    url,
                    data=payload,
                    headers={
                        "Authorization": f"Bearer {settings.TURSO_AUTH_TOKEN}",
                        "Content-Type": "application/json"
                    }
                )
                with urllib.request.urlopen(req, timeout=8) as resp:
                    if resp.status == 200:
                        self.is_turso_active = True
                        self._turso_retry_after = 0.0
                        logger.info("Connected to remote Turso database.")
                        self._ensure_turso_sync_table()
                        return
            except Exception as ex:
                if attempt == 0:
                    time.sleep(0.5)
                    continue
                logger.warning(f"Turso connection check failed: {ex}. Using local SQLite (will retry automatically).")
                self.is_turso_active = False
                self._turso_retry_after = time.time() + 20.0

    def _ensure_turso_sync_table(self):
        """Ensures sync_state table exists in remote Turso."""
        try:
            self.execute_turso_query("""
                CREATE TABLE IF NOT EXISTS sync_state (
                    service_name TEXT PRIMARY KEY,
                    last_synced_at TEXT NOT NULL,
                    record_count INTEGER NOT NULL,
                    status TEXT NOT NULL,
                    details TEXT
                );
            """)
        except Exception:
            pass

    def execute_turso_query(self, sql: str, params: tuple = ()) -> List[Dict[str, Any]]:
        """Executes a parameterized SQL query on remote Turso via LibSQL HTTP Pipeline API."""
        base_url = settings.TURSO_DATABASE_URL.replace("libsql://", "https://")
        url = f"{base_url}/v2/pipeline"

        # Format parameters for LibSQL protocol
        args = []
        for p in params:
            if isinstance(p, int):
                args.append({"type": "integer", "value": str(p)})
            elif isinstance(p, float):
                args.append({"type": "float", "value": p})
            elif p is None:
                args.append({"type": "null"})
            else:
                args.append({"type": "text", "value": str(p)})

        payload = json.dumps({
            "requests": [{"type": "execute", "stmt": {"sql": sql, "args": args}}]
        }).encode("utf-8")

        req = urllib.request.Request(
            url,
            data=payload,
            headers={
                "Authorization": f"Bearer {settings.TURSO_AUTH_TOKEN}",
                "Content-Type": "application/json"
            }
        )

        last_err = None
        for attempt in range(2):
            try:
                with urllib.request.urlopen(req, timeout=10) as resp:
                    data = json.loads(resp.read().decode("utf-8"))
                    results = data.get("results", [])
                    if not results:
                        return []

                    res_obj = results[0]
                    if res_obj.get("type") == "error":
                        raise RuntimeError(res_obj.get("error", {}).get("message", "Turso error"))

                    exec_res = res_obj.get("response", {}).get("result", {})
                    cols = [c["name"] for c in exec_res.get("cols", [])]
                    rows = exec_res.get("rows", [])

                    mapped_rows = []
                    for r in rows:
                        row_dict = {}
                        for idx, col_name in enumerate(cols):
                            cell = r[idx] if idx < len(r) else {}
                            val = cell.get("value") if isinstance(cell, dict) else cell
                            row_dict[col_name] = val
                        mapped_rows.append(row_dict)

                    return mapped_rows
            except Exception as ex:
                last_err = ex
                if attempt == 0:
                    time.sleep(0.3)
        raise last_err

    def fetch_all(self, query: str, params: tuple = ()) -> List[Dict[str, Any]]:
        """
        Executes query against remote Turso first (with automatic recovery after transient errors),
        falling back to pre-seeded local SQLite if Turso is temporarily unreachable.
        """
        if settings.TURSO_DATABASE_URL and settings.TURSO_AUTH_TOKEN:
            if not self.is_turso_active and time.time() >= self._turso_retry_after:
                self._turso_retry_after = time.time() + 20.0
                self.is_turso_active = True

            if self.is_turso_active:
                try:
                    adapted_query, adapted_params = self._adapt_query_for_turso(query, params)
                    turso_rows = self.execute_turso_query(adapted_query, adapted_params)
                    self.last_used_source = "turso"
                    self._turso_retry_after = 0.0
                    return self._adapt_rows_from_turso(turso_rows, query)
                except Exception as ex:
                    logger.warning(f"Remote Turso query failed: {ex}. Using SQLite fallback for 20s before retry.")
                    self.is_turso_active = False
                    self._turso_retry_after = time.time() + 20.0

        # SQLite Fallback
        self.last_used_source = "sqlite_fallback"
        with sqlite3.connect(str(settings.LOCAL_DB_PATH), check_same_thread=False) as conn:
            conn.row_factory = sqlite3.Row
            cursor = conn.cursor()
            cursor.execute(query, params)
            rows = cursor.fetchall()
            return [dict(r) for r in rows]

    def fetch_one(self, query: str, params: tuple = ()) -> Optional[Dict[str, Any]]:
        rows = self.fetch_all(query, params)
        return rows[0] if rows else None

    def _adapt_write_for_turso(self, query: str, params: tuple) -> tuple:
        """
        Rewrites local-schema INSERT statements to match the remote Turso schema.
        Since the Turso schema now matches the local schema exactly, this just returns the unmodified query.
        """
        return query, params

    def execute_query(self, query: str, params: tuple = ()) -> int:
        """Executes INSERT/UPDATE statement across active database."""
        if self.is_turso_active and settings.TURSO_DATABASE_URL:
            try:
                adapted_query, adapted_params = self._adapt_write_for_turso(query, params)
                self.execute_turso_query(adapted_query, adapted_params)
                self.last_used_source = "turso"
            except Exception as ex:
                logger.warning(f"Turso write failed: {ex}. Writing to local SQLite.")
                # Don't permanently disable turso for write errors - only for connectivity errors
                # Keep turso active so reads still work

        with sqlite3.connect(str(settings.LOCAL_DB_PATH), check_same_thread=False) as conn:
            cursor = conn.cursor()
            cursor.execute(query, params)
            conn.commit()
            return cursor.rowcount

    def get_sync_state(self, service_name: str) -> Optional[Dict[str, Any]]:
        """Retrieves last synchronization state for a service."""
        return self.fetch_one(
            "SELECT service_name, last_synced_at, record_count, status, details FROM sync_state WHERE service_name = ?",
            (service_name,)
        )

    def set_sync_state(self, service_name: str, last_synced_at: str, record_count: int, status: str, details: str = ""):
        """Updates synchronization state."""
        sql = """
        INSERT OR REPLACE INTO sync_state (service_name, last_synced_at, record_count, status, details)
        VALUES (?, ?, ?, ?, ?)
        """
        self.execute_query(sql, (service_name, last_synced_at, record_count, status, details))

    # --- Column Mapping Adapter for Turso ---
    def _adapt_query_for_turso(self, query: str, params: tuple) -> Tuple[str, tuple]:
        """Pass-through since Turso schema matches local schema."""
        return query, params

    def _adapt_rows_from_turso(self, rows: List[Dict[str, Any]], original_query: str) -> List[Dict[str, Any]]:
        """Normalizes rows returned from remote Turso."""
        return [dict(r) for r in rows]

db_manager = DatabaseManager()

# Public helper functions for backward compatibility
def fetch_all(query: str, params: tuple = ()) -> List[Dict[str, Any]]:
    return db_manager.fetch_all(query, params)

def fetch_one(query: str, params: tuple = ()) -> Optional[Dict[str, Any]]:
    return db_manager.fetch_one(query, params)

def execute_query(query: str, params: tuple = ()) -> int:
    return db_manager.execute_query(query, params)

def execute_script(script: str):
    with sqlite3.connect(str(settings.LOCAL_DB_PATH), check_same_thread=False) as conn:
        conn.executescript(script)
        conn.commit()

def init_tables():
    db_manager._init_local_db()
