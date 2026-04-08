import os
import asyncio
import json
import base64
import logging
import warnings
import uuid
import base64 as py_base64
from pathlib import Path
from typing import List

from dotenv import load_dotenv

# Load local backend .env first
load_dotenv(Path(__file__).parent / ".env")

SKIP_TOKEN_VERIFY = os.environ.get("SKIP_TOKEN_VERIFY", "false").lower() == "true"

# Google Cloud / Vertex AI settings
GOOGLE_CLOUD_PROJECT = os.environ.get("GOOGLE_CLOUD_PROJECT", "careconnectgenai")
GOOGLE_CLOUD_LOCATION = os.environ.get("GOOGLE_CLOUD_LOCATION", "us-central1")

# AlloyDB settings
ALLOYDB_INSTANCE_URI = os.environ.get("ALLOYDB_INSTANCE_URI", "projects/careconnectgenai/locations/us-central1/clusters/careconnect-cluster/instances/careconnect-primary")
ALLOYDB_DB_NAME = os.environ.get("ALLOYDB_DB_NAME", "postgres")
ALLOYDB_DB_USER = os.environ.get("ALLOYDB_DB_USER", "postgres")
ALLOYDB_DB_PASSWORD = os.environ.get("ALLOYDB_DB_PASSWORD", "")
ALLOYDB_ENABLE_IAM_AUTH = os.environ.get("ALLOYDB_ENABLE_IAM_AUTH", "false").lower() == "true"
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()

from google.cloud.alloydb.connector import Connector
import pg8000

from fastapi import FastAPI, WebSocket, WebSocketDisconnect, Header, HTTPException
from pydantic import BaseModel
from google.adk.agents import Agent
from google.adk.agents.live_request_queue import LiveRequestQueue
from google.adk.sessions import InMemorySessionService
from google.adk.runners import Runner
from google.adk.agents.run_config import RunConfig, StreamingMode
from google.adk.tools import google_search, FunctionTool
from google.adk.tools.agent_tool import AgentTool
from google.genai import types
from google import genai
import google.auth

# Configure logging
logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger(__name__)

# Suppress pydantic serialization warnings
warnings.filterwarnings("ignore", category=UserWarning, module="pydantic")

GOOGLE_API_KEY = os.environ.get("GOOGLE_API_KEY", "").strip()
GOOGLE_GENAI_USE_VERTEXAI = (
    os.environ.get("GOOGLE_GENAI_USE_VERTEXAI", "true").lower() == "true"
)

# Cost controls
CHAT_MODEL = os.environ.get("CHAT_MODEL", "gemini-2.0-flash")
SUMMARIZE_MODEL = os.environ.get("SUMMARIZE_MODEL", "gemini-2.0-flash")
AI_MAX_OUTPUT_TOKENS = int(os.environ.get("AI_MAX_OUTPUT_TOKENS", "220"))
LIVE_ORCHESTRATION_MODEL = os.environ.get(
    "LIVE_ORCHESTRATION_MODEL", "gemini-2.0-flash-live-001"
)

LIGHT_CHAT_SYSTEM_PROMPT = (
    "You are CareConnect AI. Reply in short, practical, patient-friendly language. "
    "Use 3-6 lines max unless user asks for detail. "
    "No definitive diagnosis. Suggest clinician confirmation for serious concerns. "
    "If user asks capabilities, mention prescriptions, interactions, reminders, summaries, and translation."
)


def _is_placeholder_secret(value: str) -> bool:
    upper = value.strip().upper()
    return (
        not value
        or upper.startswith("YOUR_")
        or upper == "CHANGE_ME"
    )


def _has_adc_credentials() -> bool:
    try:
        google.auth.default(scopes=["https://www.googleapis.com/auth/cloud-platform"])
        return True
    except Exception:
        return False


def _build_genai_client() -> tuple[genai.Client | None, bool, str]:
    api_key_ready = not _is_placeholder_secret(GOOGLE_API_KEY)
    adc_ready = _has_adc_credentials()

    if GOOGLE_GENAI_USE_VERTEXAI and adc_ready:
        return (
            genai.Client(
                vertexai=True,
                project=GOOGLE_CLOUD_PROJECT,
                location=GOOGLE_CLOUD_LOCATION,
            ),
            True,
            "vertex_ai",
        )

    if api_key_ready:
        return (genai.Client(api_key=GOOGLE_API_KEY), True, "api_key")

    return (None, False, "missing_credentials")


genai_client, MODEL_RUNTIME_READY, MODEL_AUTH_MODE = _build_genai_client()
if MODEL_RUNTIME_READY:
    logger.info(f"AI runtime auth mode: {MODEL_AUTH_MODE}")
else:
    logger.warning(
        "AI runtime credentials missing. Set GOOGLE_API_KEY (real value) or configure Google ADC for Vertex AI."
    )

# ─────────────────────────────────────────────────────────────────────────────
# 1. APP + SKILL LOADING
# ─────────────────────────────────────────────────────────────────────────────

app = FastAPI(title="CareConnect API", version="2.1.0")
APP_NAME = "careconnect"
WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
SKILLS_ROOT = WORKSPACE_ROOT / ".gemini" / "skills"


def _build_skill_prompt_bundle(skills_root: Path) -> str:
    if not skills_root.exists():
        logger.warning(f"Skills folder not found: {skills_root}")
        return ""

    skill_parts = []
    for skill_md in sorted(skills_root.glob("*/SKILL.md")):
        try:
            content = skill_md.read_text(encoding="utf-8").strip()
            if content:
                skill_parts.append(
                    f"\n\n### Skill Source: {skill_md.parent.name}/SKILL.md\n{content}"
                )
        except Exception as exc:
            logger.warning(f"Could not read skill file {skill_md}: {exc}")

    if not skill_parts:
        logger.warning("No SKILL.md files were loaded from skills directory")
        return ""

    logger.info(f"Loaded {len(skill_parts)} skill definitions from {skills_root}")
    return "\n".join(skill_parts)


SKILL_BUNDLE_PROMPT = _build_skill_prompt_bundle(SKILLS_ROOT)

# ─────────────────────────────────────────────────────────────────────────────
# 2. ALLOYDB TOOLS
# ─────────────────────────────────────────────────────────────────────────────

_alloydb_connector: Connector | None = None


def _get_connector() -> Connector:
    global _alloydb_connector
    if _alloydb_connector is None:
        _alloydb_connector = Connector()
    return _alloydb_connector


def _get_conn() -> pg8000.dbapi.Connection:
    # Direct Postgres URL takes priority (local dev)
    if DATABASE_URL:
        from urllib.parse import urlparse, parse_qs
        u = urlparse(DATABASE_URL)
        qs = parse_qs(u.query)
        ssl = qs.get('sslmode', ['require'])[0] != 'disable'
        kwargs = dict(
            host=u.hostname,
            port=u.port or 5432,
            user=u.username,
            password=u.password,
            database=u.path.lstrip("/"),
            ssl_context=True if ssl else False,
        )
        return pg8000.connect(**kwargs)
    if not ALLOYDB_INSTANCE_URI or not ALLOYDB_DB_USER:
        raise RuntimeError(
            "AlloyDB is not configured. Set ALLOYDB_INSTANCE_URI and ALLOYDB_DB_USER."
        )
    if "YOUR_CLUSTER" in ALLOYDB_INSTANCE_URI or "YOUR_INSTANCE" in ALLOYDB_INSTANCE_URI:
        raise RuntimeError(
            "AlloyDB instance is still a placeholder. Update ALLOYDB_INSTANCE_URI in .env"
        )
    connector = _get_connector()
    return connector.connect(
        ALLOYDB_INSTANCE_URI,
        "pg8000",
        user=ALLOYDB_DB_USER,
        password=ALLOYDB_DB_PASSWORD,
        db=ALLOYDB_DB_NAME,
        enable_iam_auth=ALLOYDB_ENABLE_IAM_AUTH,
    )


def _ensure_alloydb_schema() -> None:
    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS health_records (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    record_type TEXT NOT NULL,
                    data JSONB NOT NULL,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS reminders (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    medication TEXT NOT NULL,
                    frequency TEXT NOT NULL,
                    start_date TEXT NOT NULL,
                    duration_days INTEGER NOT NULL,
                    active BOOLEAN NOT NULL DEFAULT TRUE,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS medicines (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    generic_name TEXT,
                    brand_name TEXT,
                    dosage TEXT,
                    frequency TEXT,
                    duration TEXT,
                    confidence REAL,
                    interaction_warning TEXT,
                    source TEXT,
                    added_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS user_profiles (
                    user_id TEXT PRIMARY KEY,
                    name TEXT,
                    email TEXT,
                    allergies JSONB DEFAULT '[]',
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
            cur.execute(
                """
                CREATE TABLE IF NOT EXISTS meeting_notes (
                    id TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    raw_transcript TEXT DEFAULT '',
                    summary TEXT DEFAULT '',
                    red_flags JSONB DEFAULT '[]',
                    status TEXT DEFAULT 'active',
                    session_id TEXT,
                    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
        conn.commit()
        conn.close()
        logger.info("AlloyDB schema ensured")
    except Exception as exc:
        logger.warning(f"AlloyDB schema initialization skipped/failed: {exc}")


def store_health_record(user_id: str, record_type: str, data: str) -> dict:
    try:
        data_dict = json.loads(data) if isinstance(data, str) else data
        record_id = str(uuid.uuid4())
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO health_records (id, user_id, record_type, data)
                VALUES (%s, %s, %s, %s::jsonb)
                """,
                (record_id, user_id, record_type, json.dumps(data_dict)),
            )
        conn.commit()
        conn.close()
        return {"status": "saved", "record_id": record_id, "record_type": record_type}
    except Exception as exc:
        return {"status": "error", "message": str(exc)}


def get_patient_history(user_id: str, record_type: str = "") -> dict:
    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            if record_type:
                cur.execute(
                    """
                    SELECT id, record_type, data::text, created_at
                    FROM health_records
                    WHERE user_id=%s AND record_type=%s
                    ORDER BY created_at DESC
                    LIMIT 20
                    """,
                    (user_id, record_type),
                )
            else:
                cur.execute(
                    """
                    SELECT id, record_type, data::text, created_at
                    FROM health_records
                    WHERE user_id=%s
                    ORDER BY created_at DESC
                    LIMIT 20
                    """,
                    (user_id,),
                )
            rows = cur.fetchall()
        conn.close()

        records = []
        for row in rows:
            records.append(
                {
                    "id": row[0],
                    "type": row[1],
                    "data": json.loads(row[2]) if isinstance(row[2], str) else row[2],
                    "timestamp": row[3].isoformat() if row[3] else None,
                }
            )
        return {"records": records, "count": len(records)}
    except Exception as exc:
        return {"records": [], "count": 0, "error": str(exc)}


def set_medication_reminder(
    user_id: str,
    medication: str,
    frequency: str,
    start_date: str,
    duration_days: int,
) -> dict:
    try:
        reminder_id = str(uuid.uuid4())
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO reminders (id, user_id, medication, frequency, start_date, duration_days, active)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                """,
                (reminder_id, user_id, medication, frequency, start_date, duration_days, True),
            )
        conn.commit()
        conn.close()
        return {"status": "reminder_set", "reminder_id": reminder_id, "medication": medication}
    except Exception as exc:
        return {"status": "error", "message": str(exc)}


def check_medicine_interactions(medications: str, allergies: str = "") -> dict:
    try:
        meds_list = json.loads(medications) if isinstance(medications, str) else medications
        allergy_list = json.loads(allergies) if isinstance(allergies, str) and allergies else []
        result = genai_client.models.generate_content(
            model="gemini-2.5-flash",
            contents=(
                "Check these medications for interactions and allergy conflicts. "
                f"Medications: {meds_list}. Allergies: {allergy_list}. "
                "Return only JSON with keys: interactions, allergy_conflicts, cautions, safe, disclaimer"
            ),
        )
        text = (result.text or "{}").strip().replace("```json", "").replace("```", "")
        return json.loads(text)
    except Exception:
        return {
            "interactions": [],
            "allergy_conflicts": [],
            "cautions": [],
            "safe": True,
            "disclaimer": "Fallback response: please verify with a clinician.",
        }


def analyze_prescription_image(image_base64: str, mime_type: str = "image/jpeg") -> dict:
    try:
        image_bytes = base64.b64decode(image_base64)
        result = genai_client.models.generate_content(
            model="gemini-2.5-flash",
            contents=[
                types.Part(inline_data=types.Blob(mime_type=mime_type, data=image_bytes)),
                types.Part(
                    text=(
                        "Extract medicines from this prescription image. "
                        "Return only JSON array: "
                        "[{\"drug\":\"\",\"brand\":\"\",\"generic\":\"\",\"dosage\":\"\",\"frequency\":\"\",\"duration\":\"\",\"instructions\":\"\",\"interaction_warning\":\"\"}]"
                    )
                ),
            ],
        )
        text = (result.text or "[]").strip().replace("```json", "").replace("```", "")
        meds = json.loads(text)
        return {"medications": meds, "count": len(meds)}
    except Exception as exc:
        return {
            "medications": [],
            "count": 0,
            "error": str(exc),
            "note": "Image analysis failed. Try manual text input.",
        }


def translate_medical_text(text: str, target_language: str) -> dict:
    try:
        result = genai_client.models.generate_content(
            model="gemini-2.5-flash",
            contents=(
                f"Translate this medical text to {target_language}. "
                "Keep medicine names and dosages in English. "
                f"Text: {text}"
            ),
        )
        return {"translated": result.text, "language": target_language}
    except Exception as exc:
        return {"translated": text, "language": target_language, "error": str(exc)}


# Register tools
store_record_tool = FunctionTool(func=store_health_record)
get_history_tool = FunctionTool(func=get_patient_history)
set_reminder_tool = FunctionTool(func=set_medication_reminder)
check_interactions_tool = FunctionTool(func=check_medicine_interactions)
analyze_image_tool = FunctionTool(func=analyze_prescription_image)
translate_tool = FunctionTool(func=translate_medical_text)

# ─────────────────────────────────────────────────────────────────────────────
# 3. MULTI-AGENT ORCHESTRATION
# ─────────────────────────────────────────────────────────────────────────────

prescription_agent = Agent(
    name="prescription_agent",
    model="gemini-2.5-flash",
    instruction=(
        "You are a prescription specialist within the CareConnect system. "
        "Your ONLY responsibilities are:\n"
        "1. Extract medication details from prescription images using analyze_prescription_image.\n"
        "2. Check for drug-drug interactions and allergy conflicts using check_medicine_interactions.\n"
        "3. Return structured, clear medication information.\n\n"
        "Rules:\n"
        "- Always call check_medicine_interactions after extracting medications.\n"
        "- Never claim definitive diagnosis.\n"
        "- Always flag interaction warnings for doctor confirmation.\n"
        "- Return results in simple, patient-friendly language."
   ),
    tools=[analyze_image_tool, check_interactions_tool],
)

reminder_agent = Agent(
    name="reminder_agent",
    model="gemini-2.5-flash",
    instruction=(
        "You are a medication schedule manager within the CareConnect system. "
        "Your ONLY responsibilities are:\n"
        "1. Set medication reminders using set_medication_reminder.\n"
        "2. Retrieve upcoming medication schedules using get_patient_history.\n"
        "3. Help patients stay on track with their medication routine.\n\n"
        "Rules:\n"
        "- Always confirm medication name, frequency, and duration before setting a reminder.\n"
        "- Set one reminder per medication per prescription.\n"
        "- When listing schedules, group by time of day (morning/afternoon/evening/night)."
   ),
    tools=[set_reminder_tool, get_history_tool],
)

records_agent = Agent(
    name="health_records_agent",
    model="gemini-2.5-flash",
    instruction=(
        "You are a health records manager within the CareConnect system. "
        "Your ONLY responsibilities are:\n"
        "1. Store new prescriptions, test results, and vitals using store_health_record.\n"
        "2. Retrieve patient health history using get_patient_history.\n"
        "3. Compare current medications against past prescriptions.\n"
        "4. Identify patterns or changes in health data over time.\n\n"
        "Rules:\n"
        "- NEVER share one patient's data with another.\n"
        "- Always use the correct user_id when storing or retrieving.\n"
        "- When comparing records, explicitly list: matches, mismatches, and new additions."
   ),
    tools=[store_record_tool, get_history_tool],
)

notes_agent = Agent(
    name="notes_agent",
    model="gemini-2.5-flash",
    instruction=(
        "You are a medical notes and translation specialist within the CareConnect system. "
        "Your ONLY responsibilities are:\n"
        "1. Summarize doctor-patient meeting transcripts in SOAP format "
        "(Subjective, Objective, Assessment, Plan).\n"
        "2. Extract action items and follow-up tasks from consultations.\n"
        "3. Translate medical text to the patient's preferred language using translate_medical_text.\n\n"
        "Rules:\n"
        "- Keep summaries concise but complete.\n"
        "- Always call out medicine-allergy risks explicitly in summaries.\n"
        "- When translating, always keep medicine names and dosages in English."
   ),
    tools=[translate_tool],
)

BASE_AGENT_INSTRUCTION = (
    "You are CareConnect AI, a helpful and concise AI medical assistant powered by Gemini. "
    "Talk directly to the user. Keep your answers brief, simple, empathetic, and easy to read. "
    "Do NOT output internal thoughts like 'Acknowledge and Await' or repeat yourself. "
    "Avoid complex formatting unless necessary. "
    "Always consider the user's prior history context when available "
    "(past medicines, prescriptions, tests, allergies, and chronic conditions). "
    "If past data is missing, explicitly ask the user to share previous prescriptions/reports "
    "or scan them before concluding. "
    "When comparing current vs past records, explicitly list matches, possible mismatches, "
    "and missing information. "
    "Never claim definitive diagnosis or accuse clinicians of error; "
    "instead flag possible issues that need clinician confirmation. "
    "When user asks what happened in a doctor meeting, help summarize clearly from provided "
    "notes/transcript and call out medicine-allergy risks explicitly."
)

CAPABILITIES_RESPONSE_POLICY = (
    "If user asks 'what can you do' or 'how can you help me', respond that you can:\n"
    "(1) Analyze past and current prescriptions/reports together.\n"
    "(2) Flag possible medicine mismatches/interactions to discuss with doctor.\n"
    "(3) Summarize reports in simple language.\n"
    "(4) Set medicine reminders and follow-up check-ins.\n"
    "(5) Translate prescriptions to your preferred language (Tamil, Telugu, Hindi, Tagalog, Bahasa).\n"
    "(6) Use camera-scanned prescriptions to extract and record key details for better guidance over time."
)

MULTI_AGENT_ROUTING = (
    "\n\nYou are the PRIMARY ORCHESTRATOR coordinating 4 specialist sub-agents:\n"
    "- prescription_agent: Use for analyzing prescription images and checking drug interactions.\n"
    "- reminder_agent: Use for setting medication reminders and retrieving schedules.\n"
    "- health_records_agent: Use for storing or retrieving patient health data from Firestore.\n"
    "- notes_agent: Use for summarizing doctor meeting transcripts and translating medical text.\n\n"
    "ROUTING RULES:\n"
    "1. For 'scan my prescription' → prescription_agent first, then health_records_agent to save, "
    "then reminder_agent to set reminders. This is the full new_prescription workflow.\n"
    "2. For 'what medicines am I taking' → health_records_agent.\n"
    "3. For 'set a reminder' → reminder_agent.\n"
    "4. For 'summarize my doctor visit' → notes_agent.\n"
    "5. For 'translate this prescription' → notes_agent.\n"
    "6. For general health questions → use google_search for current information.\n"
    "Always tell the user which step you are on in multi-step workflows."
)

orchestrator_instruction = (
    BASE_AGENT_INSTRUCTION
    + "\n\n"
    + CAPABILITIES_RESPONSE_POLICY
    + "\n\n"
    + MULTI_AGENT_ROUTING
    + ("\n\n# Skill Instructions\n" + SKILL_BUNDLE_PROMPT if SKILL_BUNDLE_PROMPT else "")
)

agent = Agent(
    name="careconnect_orchestrator",
    model=LIVE_ORCHESTRATION_MODEL,
    instruction=orchestrator_instruction,
    tools=[
        AgentTool(agent=prescription_agent),
        AgentTool(agent=reminder_agent),
        AgentTool(agent=records_agent),
        AgentTool(agent=notes_agent),
        google_search,
    ],
)

session_service = InMemorySessionService()
runner = Runner(app_name=APP_NAME, agent=agent, session_service=session_service)


# ─────────────────────────────────────────────────────────────────────────────
# 4. MODELS + AUTH HELPERS
# ─────────────────────────────────────────────────────────────────────────────

class NoteSummaryRequest(BaseModel):
    transcript: str
    allergies: List[str] = []


class NoteSummaryResponse(BaseModel):
    summary: str
    red_flags: List[str]


class PrescriptionRequest(BaseModel):
    image_base64: str
    mime_type: str = "image/jpeg"


class TranslateRequest(BaseModel):
    text: str
    target_language: str = "Hindi"


class WorkflowRequest(BaseModel):
    user_id: str
    workflow_type: str
    image_base64: str = ""
    text: str = ""
    allergies: List[str] = []


class MedicineRequest(BaseModel):
    name: str
    generic_name: str = ""
    brand_name: str = ""
    dosage: str = ""
    frequency: str = ""
    duration: str = ""
    confidence: float = 0.0
    interaction_warning: str = ""
    source: str = "manual"


class UserProfileRequest(BaseModel):
    name: str = ""
    email: str = ""
    allergies: List[str] = []


class MeetingNoteRequest(BaseModel):
    title: str = ""
    raw_transcript: str = ""
    summary: str = ""
    red_flags: List[str] = []
    status: str = "active"
    session_id: str = ""


def _verify_bearer_token(authorization_header: str | None) -> str:
    """AlloyDB-only backend auth helper; no Firebase verification."""
    if SKIP_TOKEN_VERIFY:
        return "guest"

    if not authorization_header:
        raise HTTPException(status_code=401, detail="Missing Authorization header")

    token = authorization_header.replace("Bearer ", "").strip()
    if not token:
        raise HTTPException(status_code=401, detail="Missing bearer token")

    try:
        parts = token.split(".")
        if len(parts) != 3:
            return "token_user"

        payload = parts[1]
        payload += "=" * (-len(payload) % 4)
        decoded_payload = json.loads(
            py_base64.urlsafe_b64decode(payload.encode("utf-8")).decode("utf-8")
        )
        return decoded_payload.get("uid") or decoded_payload.get("sub") or "token_user"
    except Exception:
        return "token_user"


def _extract_allergy_flags(transcript: str, allergies: List[str]) -> List[str]:
    return [f"Allergy risk: {a}" for a in allergies if a.lower() in transcript.lower()]


def _fallback_summary(transcript: str) -> str:
    lines = [ln.strip() for ln in (transcript or "").splitlines() if ln.strip()]
    if not lines:
        return "No transcript available to summarize."
    preview = "\n".join(f"- {ln[:220]}" for ln in lines[:8])
    return "Summary (fallback):\n" + preview + ("\n- ..." if len(lines) > 8 else "")


# ─────────────────────────────────────────────────────────────────────────────
# 5. REST ENDPOINTS
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/notes/summarize", response_model=NoteSummaryResponse)
async def summarize_note(
    payload: NoteSummaryRequest,
    authorization: str | None = Header(default=None),
):
    _verify_bearer_token(authorization)

    summary = ""
    if genai_client is not None:
        try:
            result = genai_client.models.generate_content(
                model=SUMMARIZE_MODEL,
                contents=(
                    "Summarize doctor-patient conversation in plain language with key complaints, "
                    "doctor advice, medications, follow-up actions and warning signs. "
                    f"Transcript: {payload.transcript}"
                ),
                config=types.GenerateContentConfig(
                    max_output_tokens=min(AI_MAX_OUTPUT_TOKENS + 80, 320),
                    temperature=0.2,
                ),
            )
            summary = (result.text or "").strip()
        except Exception as exc:
            logger.warning(f"Summarize endpoint AI call failed, using fallback: {exc}")

    if not summary:
        summary = _fallback_summary(payload.transcript)

    return NoteSummaryResponse(
        summary=summary,
        red_flags=_extract_allergy_flags(payload.transcript, payload.allergies),
    )


@app.post("/prescription/analyze")
async def analyze_prescription(
    payload: PrescriptionRequest,
    authorization: str | None = Header(default=None),
):
    _verify_bearer_token(authorization)
    return analyze_prescription_image(payload.image_base64, payload.mime_type)


@app.post("/prescription/translate")
async def translate_prescription(
    payload: TranslateRequest,
    authorization: str | None = Header(default=None),
):
    _verify_bearer_token(authorization)
    return translate_medical_text(payload.text, payload.target_language)


@app.post("/workflow/run")
async def run_workflow(
    payload: WorkflowRequest,
    authorization: str | None = Header(default=None),
):
    _verify_bearer_token(authorization)
    result_steps = []
    session_id = f"workflow_{payload.user_id}_{payload.workflow_type}"

    if payload.workflow_type == "new_prescription":
        if not payload.image_base64:
            raise HTTPException(
                status_code=400,
                detail="image_base64 required for new_prescription workflow",
            )

        prescription_result = analyze_prescription_image(payload.image_base64)
        result_steps.append(
            {"step": 1, "action": "analyze_prescription", "result": prescription_result}
        )

        medications = prescription_result.get("medications", [])
        med_names = [m.get("drug", "") for m in medications if m.get("drug")]

        interactions = check_medicine_interactions(
            medications=json.dumps(med_names),
            allergies=json.dumps(payload.allergies),
        )
        result_steps.append(
            {"step": 2, "action": "check_interactions", "result": interactions}
        )

        save_result = store_health_record(
            user_id=payload.user_id,
            record_type="prescription",
            data=json.dumps({"medications": medications, "interactions": interactions}),
        )
        result_steps.append(
            {"step": 3, "action": "save_health_record", "result": save_result}
        )

        reminder_results = []
        for med in medications:
            reminder_results.append(
                set_medication_reminder(
                    payload.user_id,
                    med.get("drug", "Medicine"),
                    med.get("frequency", "once daily"),
                    "today",
                    7,
                )
            )
        result_steps.append(
            {"step": 4, "action": "set_reminders", "result": reminder_results}
        )

        return {
            "workflow": payload.workflow_type,
            "status": "completed",
            "steps": result_steps,
            "session_id": session_id,
        }

    if payload.workflow_type == "check_schedule":
        history = get_patient_history(user_id=payload.user_id, record_type="prescription")
        reminders = get_patient_history(user_id=payload.user_id, record_type="reminder")
        return {
            "workflow": payload.workflow_type,
            "status": "completed",
            "prescriptions": history,
            "reminders": reminders,
            "session_id": session_id,
        }

    if payload.workflow_type == "review_history":
        history = get_patient_history(user_id=payload.user_id)
        return {
            "workflow": payload.workflow_type,
            "status": "completed",
            "history": history,
            "summary": "History reviewed" if history.get("count", 0) else "No records found",
            "session_id": session_id,
        }

    raise HTTPException(status_code=400, detail="Unknown workflow_type")


# ─────────────────────────────────────────────────────────────────────────────
# 5b. MEDICINES ENDPOINTS
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/users/medicines")
async def add_medicine(
    payload: MedicineRequest,
    authorization: str | None = Header(default=None),
):
    user_id = _verify_bearer_token(authorization)
    med_id = str(uuid.uuid4())
    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO medicines (id, user_id, name, generic_name, brand_name, dosage,
                    frequency, duration, confidence, interaction_warning, source)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                """,
                (med_id, user_id, payload.name, payload.generic_name, payload.brand_name,
                 payload.dosage, payload.frequency, payload.duration, payload.confidence,
                 payload.interaction_warning or None, payload.source),
            )
        conn.commit()
        conn.close()
        return {"id": med_id, "status": "saved"}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/users/medicines")
async def get_medicines(authorization: str | None = Header(default=None)):
    user_id = _verify_bearer_token(authorization)
    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, name, generic_name, brand_name, dosage, frequency, duration,
                       confidence, interaction_warning, source, added_at
                FROM medicines WHERE user_id=%s ORDER BY added_at DESC
                """,
                (user_id,),
            )
            rows = cur.fetchall()
        conn.close()
        medicines = [
            {
                "id": r[0], "name": r[1], "genericName": r[2] or "",
                "brandName": r[3] or "", "dosage": r[4] or "",
                "frequency": r[5] or "", "duration": r[6] or "",
                "confidence": r[7] or 0.0,
                "interactionWarning": r[8],
                "source": r[9] or "",
                "addedAt": r[10].isoformat() if r[10] else None,
            }
            for r in rows
        ]
        return {"medicines": medicines}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.delete("/users/medicines/{medicine_id}")
async def delete_medicine(
    medicine_id: str,
    authorization: str | None = Header(default=None),
):
    user_id = _verify_bearer_token(authorization)
    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(
                "DELETE FROM medicines WHERE id=%s AND user_id=%s",
                (medicine_id, user_id),
            )
        conn.commit()
        conn.close()
        return {"status": "deleted"}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


# ─────────────────────────────────────────────────────────────────────────────
# 5c. USER PROFILE ENDPOINTS
# ─────────────────────────────────────────────────────────────────────────────

@app.get("/users/profile")
async def get_profile(authorization: str | None = Header(default=None)):
    user_id = _verify_bearer_token(authorization)
    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(
                "SELECT name, email, allergies FROM user_profiles WHERE user_id=%s",
                (user_id,),
            )
            row = cur.fetchone()
        conn.close()
        if not row:
            return {"name": "", "email": "", "allergies": []}
        allergies = row[2] if isinstance(row[2], list) else json.loads(row[2] or "[]")
        return {"name": row[0] or "", "email": row[1] or "", "allergies": allergies}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.post("/users/profile")
async def upsert_profile(
    payload: UserProfileRequest,
    authorization: str | None = Header(default=None),
):
    user_id = _verify_bearer_token(authorization)
    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO user_profiles (user_id, name, email, allergies, updated_at)
                VALUES (%s,%s,%s,%s::jsonb,NOW())
                ON CONFLICT (user_id) DO UPDATE
                SET name=EXCLUDED.name, email=EXCLUDED.email,
                    allergies=EXCLUDED.allergies, updated_at=NOW()
                """,
                (user_id, payload.name, payload.email, json.dumps(payload.allergies)),
            )
        conn.commit()
        conn.close()
        return {"status": "saved"}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


# ─────────────────────────────────────────────────────────────────────────────
# 5d. MEETING NOTES ENDPOINTS
# ─────────────────────────────────────────────────────────────────────────────

@app.post("/users/meeting_notes")
async def create_meeting_note(
    payload: MeetingNoteRequest,
    authorization: str | None = Header(default=None),
):
    user_id = _verify_bearer_token(authorization)
    note_id = str(uuid.uuid4())
    from datetime import datetime
    title = payload.title or f"Meeting {datetime.now().strftime('%d/%m/%Y %H:%M')}"
    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO meeting_notes (id, user_id, title, raw_transcript, summary,
                    red_flags, status, session_id)
                VALUES (%s,%s,%s,%s,%s,%s::jsonb,%s,%s)
                """,
                (note_id, user_id, title, payload.raw_transcript, payload.summary,
                 json.dumps(payload.red_flags), payload.status, payload.session_id or None),
            )
        conn.commit()
        conn.close()
        return {"id": note_id, "status": "created"}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.patch("/users/meeting_notes/{note_id}")
async def update_meeting_note(
    note_id: str,
    payload: MeetingNoteRequest,
    authorization: str | None = Header(default=None),
):
    user_id = _verify_bearer_token(authorization)
    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(
                """
                UPDATE meeting_notes
                SET raw_transcript=%s, summary=%s, red_flags=%s::jsonb,
                    status=%s, updated_at=NOW()
                WHERE id=%s AND user_id=%s
                """,
                (payload.raw_transcript, payload.summary, json.dumps(payload.red_flags),
                 payload.status, note_id, user_id),
            )
        conn.commit()
        conn.close()
        return {"status": "updated"}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/users/meeting_notes")
async def get_meeting_notes(authorization: str | None = Header(default=None)):
    user_id = _verify_bearer_token(authorization)
    try:
        conn = _get_conn()
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, title, raw_transcript, summary, red_flags, status,
                       session_id, created_at, updated_at
                FROM meeting_notes WHERE user_id=%s ORDER BY updated_at DESC LIMIT 20
                """,
                (user_id,),
            )
            rows = cur.fetchall()
        conn.close()
        notes = [
            {
                "id": r[0], "title": r[1], "rawTranscript": r[2] or "",
                "summary": r[3] or "",
                "redFlags": r[4] if isinstance(r[4], list) else json.loads(r[4] or "[]"),
                "status": r[5] or "active", "sessionId": r[6],
                "createdAt": r[7].isoformat() if r[7] else None,
                "updatedAt": r[8].isoformat() if r[8] else None,
            }
            for r in rows
        ]
        return {"notes": notes}
    except Exception as exc:
        raise HTTPException(status_code=500, detail=str(exc))


# ─────────────────────────────────────────────────────────────────────────────
# 6. WEBSOCKET ENDPOINT
# ─────────────────────────────────────────────────────────────────────────────

def _extract_text_from_live_event(payload: dict) -> str:
    # 1) Direct textual output
    if isinstance(payload.get("text"), str) and payload["text"].strip():
        return payload["text"].strip()

    # 2) Live transcription shape
    output_t = payload.get("outputTranscription")
    if isinstance(output_t, dict):
        text = output_t.get("text")
        if isinstance(text, str) and text.strip():
            return text.strip()

    # 3) Generic content.parts[] shape
    content = payload.get("content")
    if isinstance(content, dict):
        parts = content.get("parts")
        if isinstance(parts, list):
            texts = [
                p.get("text", "").strip()
                for p in parts
                if isinstance(p, dict) and isinstance(p.get("text"), str)
            ]
            text = "\n".join([t for t in texts if t])
            if text:
                return text

    # 4) serverContent.modelTurn.parts[] shape
    server_content = payload.get("serverContent")
    if isinstance(server_content, dict):
        model_turn = server_content.get("modelTurn")
        if isinstance(model_turn, dict):
            parts = model_turn.get("parts")
            if isinstance(parts, list):
                texts = [
                    p.get("text", "").strip()
                    for p in parts
                    if isinstance(p, dict) and isinstance(p.get("text"), str)
                ]
                text = "\n".join([t for t in texts if t])
                if text:
                    return text

    return ""

@app.websocket("/ws/{user_id}/{session_id}")
async def websocket_endpoint(websocket: WebSocket, user_id: str, session_id: str):
    token = websocket.query_params.get("token") if hasattr(websocket, "query_params") else None
    if not SKIP_TOKEN_VERIFY:
        uid = _verify_bearer_token(f"Bearer {token}" if token else None)
        user_id = uid or user_id

    await websocket.accept()

    if not MODEL_RUNTIME_READY:
        await websocket.send_text(
            json.dumps(
                {
                    "type": "text",
                    "text": (
                        "Backend AI is not configured yet. Add a real GOOGLE_API_KEY in "
                        "CareConnect-Backend/.env or configure Google ADC for Vertex AI, then restart backend."
                    ),
                }
            )
        )
        await websocket.close(code=1011)
        return

    live_request_queue = LiveRequestQueue()
    ws_closed = asyncio.Event()

    # Ensure session exists before running live
    try:
        existing = await session_service.get_session(app_name=APP_NAME, user_id=user_id, session_id=session_id)
        if existing is None:
            await session_service.create_session(app_name=APP_NAME, user_id=user_id, session_id=session_id)
    except Exception:
        try:
            await session_service.create_session(app_name=APP_NAME, user_id=user_id, session_id=session_id)
        except Exception:
            pass

    async def upstream_task():
        try:
            while True:
                message = await websocket.receive()

                if message.get("type") == "websocket.disconnect":
                    break

                if "bytes" in message and message["bytes"] is not None:
                    # Keep optional audio path for future app upgrades.
                    live_request_queue.send_realtime(
                        types.Blob(
                            mime_type="audio/pcm;rate=16000",
                            data=message["bytes"],
                        )
                    )
                    continue

                if "text" not in message or not message["text"]:
                    continue

                try:
                    json_msg = json.loads(message["text"])
                except Exception:
                    json_msg = {"type": "text", "text": str(message["text"])}

                msg_type = json_msg.get("type", "text")

                if msg_type == "text":
                    user_text = (json_msg.get("text") or "").strip()
                    if not user_text:
                        continue
                    live_request_queue.send_content(
                        types.Content(
                            role="user",
                            parts=[types.Part(text=user_text)],
                        )
                    )

                elif msg_type == "image":
                    image_b64 = json_msg.get("data") or ""
                    mime_type = json_msg.get("mimeType") or "image/jpeg"
                    if not image_b64:
                        continue

                    try:
                        image_bytes = base64.b64decode(image_b64)
                    except Exception:
                        await websocket.send_text(
                            json.dumps(
                                {
                                    "type": "text",
                                    "text": "I could not read that image payload. Please retry with a clearer image.",
                                }
                            )
                        )
                        continue

                    live_request_queue.send_content(
                        types.Content(
                            role="user",
                            parts=[
                                types.Part(
                                    inline_data=types.Blob(
                                        mime_type=mime_type,
                                        data=image_bytes,
                                    )
                                )
                            ],
                        )
                    )
        except WebSocketDisconnect:
            pass
        finally:
            ws_closed.set()
            live_request_queue.close()

    async def downstream_task():
        try:
            async for event in runner.run_live(
                user_id=user_id,
                session_id=session_id,
                live_request_queue=live_request_queue,
                run_config=RunConfig(streaming_mode=StreamingMode.BIDI),
            ):
                if ws_closed.is_set():
                    break

                payload = event.model_dump(exclude_none=True, by_alias=True)

                # Raw live event (supports richer client-side parsing/debugging)
                await websocket.send_text(json.dumps(payload))

                # Compatibility text envelope for current Flutter parser.
                text_out = _extract_text_from_live_event(payload)
                if text_out:
                    await websocket.send_text(
                        json.dumps({"type": "text", "text": text_out})
                    )
        except WebSocketDisconnect:
            pass
        except Exception as exc:
            logger.error(f"ADK live downstream failed: {exc}", exc_info=True)
            try:
                await websocket.send_text(
                    json.dumps(
                        {
                            "type": "text",
                            "text": (
                                "Live orchestration hit an AI runtime issue. "
                                "Please retry in a few seconds."
                            ),
                        }
                    )
                )
            except Exception:
                pass
        finally:
            ws_closed.set()

    try:
        await asyncio.gather(upstream_task(), downstream_task())
    except WebSocketDisconnect:
        logger.debug("Client disconnected")
    except Exception as exc:
        logger.error(f"WebSocket loop error: {exc}", exc_info=True)
    finally:
        live_request_queue.close()


# ─────────────────────────────────────────────────────────────────────────────
# 7. LIFECYCLE + HEALTH
# ─────────────────────────────────────────────────────────────────────────────

@app.on_event("startup")
async def on_startup() -> None:
    _ensure_alloydb_schema()
    logger.info("=" * 80)
    logger.info("🚀 CareConnect Backend Started (AlloyDB-only mode)")
    logger.info(f"   Agent: {agent.name}")
    logger.info(f"   Model: {agent.model}")
    logger.info(
        "   Sub-agents: prescription_agent, reminder_agent, health_records_agent, notes_agent"
    )
    logger.info("=" * 80)


@app.on_event("shutdown")
async def on_shutdown() -> None:
    try:
        if _alloydb_connector is not None:
            _alloydb_connector.close()
    except Exception:
        pass


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "mode": "alloydb_only",
        "agent": agent.name,
        "model": agent.model,
        "sub_agents": [
            "prescription_agent",
            "reminder_agent",
            "health_records_agent",
            "notes_agent",
        ],
    }


if __name__ == "__main__":
    import uvicorn
    port = int(os.environ.get("PORT", "8081"))
    uvicorn.run(app, host="0.0.0.0", port=port)