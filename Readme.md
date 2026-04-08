# CareConnect

AI-powered healthcare assistant with a Flutter mobile app, multi-agent orchestration backend with AlloyDB, prescription analysis, and cloud-deployed services on Google Cloud Run.

**GitHub Repository**: https://github.com/AnushaBandi/CareConnectGenAI

> [!IMPORTANT]
> **Security first:** this repository does **not** ship with usable private credentials.
> You must configure **your own** API keys, Firebase config, service-account credentials, AlloyDB credentials, and environment variables before running.
> Never commit real keys/tokens/secrets to GitHub.

> [!TIP]
> **Enable local secret scanning (recommended):** run this once in repo root:
>
> `git config core.hooksPath .githooks`
>
> This activates the included pre-commit scanner (`.githooks/secret_scan.py`) so commits with likely secrets are blocked locally.
> A GitHub Actions workflow (`.github/workflows/secret-scan.yml`) also scans pushes/PRs in CI.

---

## What this project solves in real life

Many patients leave a clinic and forget important details:

- medicine names
- dosage timing
- duration
- what changed from earlier prescriptions

CareConnect helps by turning these into actionable, persistent records and an always-available assistant.

---

## Core app features (current)

### Mobile app (`careconnect_app`)

- Firebase auth (account-based experience)
- Dashboard, appointments, medicines, AI chat, profile
- **Prescription scanner** with AI extraction from image:
  - medicine name
  - brand ↔ generic mapping
  - dosage, frequency, duration
  - confidence score
  - interaction warning (if detected)
- **My Medicines** linked to logged-in user in Firestore (`users/{uid}/medicines`)
- Remove medicine with one tap (cross button)
- **AI chat** supports:
  - text
  - camera image
  - gallery image
  - voice input
- **Chat sessions**:
  - persistent local history (available even when logged out on same device)
  - temporary chat mode (not saved)
  - drawer with previous sessions

### Backend (`CareConnect-Backend`)

- FastAPI + WebSocket endpoint: `/ws/{user_id}/{session_id}`
- Multi-agent orchestration with Google ADK:
  - **careconnect_orchestrator** (primary coordinator)
  - **prescription_agent** (prescription analysis)
  - **reminder_agent** (medication reminders)
  - **health_records_agent** (medical records)
  - **notes_agent** (doctor notes)
- Gemini 2.0 Flash Live model for streaming responses
- AlloyDB PostgreSQL database with 5 tables:
  - `users`, `prescriptions`, `medications`, `reminders`, `doctor_notes`
- Firebase token verification (optional bypass with `SKIP_TOKEN_VERIFY=true`)
- Health endpoint: `/health`
- Session management with persistent storage

### Cloud agent stack (`deploy-to-cloud-run`)

- MCP server with 7+ tools (tool layer)
- ADK Web UI service (chat interface)
- A2A service (machine-to-machine agent access)

---

## Agent capabilities

The CareConnect agent is designed to be a practical healthcare assistant (not a replacement for doctors):

1. Summarizes and explains prescriptions/reports in simple language
2. Highlights possible medicine mismatch or interaction risks for doctor confirmation
3. Uses scanned prescription content for better continuity over time
4. Helps with follow-up reminders and health context conversation
5. Supports multimodal interaction (text + voice + image)

### Current MCP tools exposed

- `analyze_prescription`
- `summarize_medical_report`
- `check_medicine_interactions`
- `set_medicine_reminder`
- `get_user_medications`
- `save_doctor_notes`
- `query_health_records`

### Capability snapshot (practical)

- **Strong at**
  - converting prescription/report data into understandable summaries
  - extracting medicine details from images and structuring them
  - maintaining continuity (history + account-linked medicines + local chat sessions)
  - conversational help through text, voice, and images
- **Not intended for**
  - definitive diagnosis
  - emergency triage replacement
  - replacing clinician judgment

---

## Architecture at a glance

- **Flutter app** → Firebase Auth/Firestore + WebSocket backend
- **Backend** → Multi-agent orchestration (1 orchestrator + 4 sub-agents) + ADK + Gemini 2.0 Flash Live
- **Database** → AlloyDB PostgreSQL (5 tables for structured healthcare data)
- **Cloud deployment**:
  - Backend on Cloud Run (WebSocket + REST)
  - MCP server on Cloud Run
  - ADK UI on Cloud Run
  - A2A service on Cloud Run

---

## Step-by-step: run on your Android phone

This is the fastest local flow used in this repo.

### 1) Prerequisites

- Flutter SDK installed and in PATH
- Android SDK + ADB
- USB debugging enabled on phone
- Firebase files already configured in app (present in this repo)
- Python 3.9+ for backend
- AlloyDB instance configured (or use cloud-deployed backend)

Before first run, configure your Firebase project:
- Generate `firebase_options.dart` using FlutterFire CLI **or** fill the placeholders in `careconnect_app/lib/firebase_options.dart`
- Add your own `google-services.json` to `careconnect_app/android/app/`
- (If using iOS) add your own `GoogleService-Info.plist`

### 2) Option A: Use cloud-deployed backend (recommended)

Skip local backend setup and use the live backend:

```powershell
Set-Location "<path-to-repo>\careconnect_app"
flutter pub get
flutter run -d <android-device-id> --dart-define=CARECONNECT_WS_BASE=wss://careconnect-backend-914880672983.us-central1.run.app
```

### 2) Option B: Start backend locally

From project root:

```powershell
Set-Location "<path-to-repo>\CareConnect-Backend"
if (-not (Test-Path ".\venv\Scripts\python.exe")) { python -m venv venv }
.\venv\Scripts\python.exe -m pip install --upgrade pip
.\venv\Scripts\python.exe -m pip install -r requirements.txt
```

Configure `.env` file with your AlloyDB credentials:
```
GCP_PROJECT_ID=careconnectgenai
GCP_REGION=us-central1
ALLOYDB_CLUSTER=careconnect-cluster
ALLOYDB_INSTANCE=careconnect-instance
ALLOYDB_DB_NAME=careconnect
ALLOYDB_DB_USER=postgres
ALLOYDB_DB_PASSWORD=<your-password>
SKIP_TOKEN_VERIFY=true
```

Run backend:
```powershell
.\venv\Scripts\python.exe main.py
```

Backend will run on `http://127.0.0.1:8081` by default.

### 3) Check phone connection

```powershell
adb start-server
adb devices -l
```

You should see your device id (example: `RZCW7044REB`).

### 4) Run Flutter app on phone

For local backend:
```powershell
Set-Location "<path-to-repo>\careconnect_app"
flutter pub get
flutter run -d <android-device-id> --dart-define=CARECONNECT_WS_BASE=ws://<your-local-ip>:8081
```

For cloud backend:
```powershell
flutter run -d <android-device-id> --dart-define=CARECONNECT_WS_BASE=wss://careconnect-backend-914880672983.us-central1.run.app
```

### 5) Verify app behavior

- Login works
- AI chat opens and sends text
- Camera/gallery image goes to AI chat
- Prescription scan extracts medicines
- "My Medicines" shows Firestore-linked records and delete works
- Multi-agent responses in chat (orchestrator coordinates sub-agents)

---

## Troubleshooting (phone run)

- `Could not connect to Kotlin compile daemon` may appear in logs; if Gradle continues and APK installs, run is still okay.
- If app installs then `Lost connection to device`, app can still be running on device. Re-run `flutter run` to reattach.
- If backend auth fails in local testing, verify Firebase project and token flow.
- If AI chat says not connected, verify backend is running and `CARECONNECT_WS_BASE` is reachable from the device/network.

---

## Google Cloud deployment status and public access

Current live services are deployed on Google Cloud Run (Project: `careconnectgenai`).

### Live endpoints

- **Backend (WebSocket + REST)**:  
  `https://careconnect-backend-914880672983.us-central1.run.app`  
  WebSocket: `wss://careconnect-backend-914880672983.us-central1.run.app/ws/{user_id}/{session_id}`  
  Health: `https://careconnect-backend-914880672983.us-central1.run.app/health`

- **MCP Server**:  
  `https://careconnect-mcp-server-914880672983.us-central1.run.app/mcp`

- **ADK Web UI**:  
  `https://careconnect-adk-ui-914880672983.us-central1.run.app`

- **A2A Service**:  
  `https://careconnect-a2a-914880672983.us-central1.run.app`  
  Agent card: `https://careconnect-a2a-914880672983.us-central1.run.app/.well-known/agent.json`

### How anyone can access and use the agent

1. **Mobile app**: Use the Flutter app with cloud backend URL
2. **Human UI usage**: Open ADK UI URL in browser and chat with the CareConnect agent
3. **MCP client usage**: Configure an MCP-compatible client to use the MCP endpoint
4. **A2A integration**: Read the agent card JSON and connect from an A2A-compatible consumer

### Cloud Run deployment details

- **Backend**: 2GB memory, 2 vCPU, 1-hour timeout, session affinity enabled, gen2 execution environment
- **Database**: AlloyDB PostgreSQL with 5 tables for structured healthcare data
- **Authentication**: Firebase token verification (can be bypassed with `SKIP_TOKEN_VERIFY=true` for testing)

For full deploy/redeploy commands, see:  
`deploy-to-cloud-run/README.md`

---

## Repository structure

- `careconnect_app/` → Flutter mobile app with Firebase auth, WebSocket chat, prescription scanner
- `CareConnect-Backend/` → FastAPI + WebSocket + multi-agent orchestration + AlloyDB integration
- `deploy-to-cloud-run/` → Cloud Run deployment assets for MCP/UI/A2A services
- `.github/workflows/` → GitHub Actions for secret scanning
- `.githooks/` → Pre-commit hooks for local secret scanning

---

## Hackathon compliance

This project meets all Google Gen AI hackathon requirements:

1. ✅ Multi-agent AI system for healthcare task/schedule/information management
2. ✅ Primary orchestrator (careconnect_orchestrator) coordinating 4 sub-agents
3. ✅ AlloyDB database with 5 tables for structured data storage/retrieval
4. ✅ MCP server with 7+ tools integrated
5. ✅ Multi-step workflows (new_prescription, doctor_meeting_notes, medication_schedule_check)
6. ✅ API deployment on Cloud Run with REST and WebSocket endpoints
7. ✅ Real-world healthcare workflow coordination between agents, tools, and database

**Cloud Run Deployment**: https://console.cloud.google.com/run/detail/us-central1/careconnect-backend?project=careconnectgenai

---

## Important disclaimer

CareConnect provides informational assistance and workflow support. It is not a substitute for licensed medical diagnosis or emergency care.
