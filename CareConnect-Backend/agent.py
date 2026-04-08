"""
CareConnect AI Agent Configuration

Defines the Gemini-powered medical assistant agent with instructions, 
capabilities, and tools for prescription analysis, medicine reminders, and health guidance.
"""

import logging
from pathlib import Path

from google.adk.agents import Agent
from google.adk.tools import google_search

logger = logging.getLogger(__name__)

# ─────────────────────────────────────────────────────────────────────────────
# SKILL BUNDLE LOADER
# ─────────────────────────────────────────────────────────────────────────────

def _build_skill_prompt_bundle(skills_root: Path) -> str:
    """Load all skill SKILL.md files into one prompt bundle for runtime guidance."""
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


# ─────────────────────────────────────────────────────────────────────────────
# AGENT INSTRUCTIONS
# ─────────────────────────────────────────────────────────────────────────────

BASE_AGENT_INSTRUCTION = (
    "You are CareConnect AI, a helpful and concise AI medical assistant powered by Gemini. "
    "Talk directly to the user. Keep your answers brief, simple, empathetic, and easy to read. "
    "Do NOT output internal thoughts like 'Acknowledge and Await' or repeat yourself. "
    "Avoid complex formatting unless necessary. "
    "Always consider the user's prior history context when available (past medicines, prescriptions, tests, allergies, and chronic conditions). "
    "If past data is missing, explicitly ask the user to share previous prescriptions/reports or scan them before concluding. "
    "When comparing current vs past records, explicitly list matches, possible mismatches, and missing information. "
    "Never claim definitive diagnosis or accuse clinicians of error; instead flag possible issues that need clinician confirmation. "
    "When user asks what happened in a doctor meeting, help summarize clearly from provided notes/transcript and call out medicine-allergy risks explicitly."
)

CAPABILITIES_RESPONSE_POLICY = (
    "If user asks 'what can you do' or 'how can you help me', respond that you can: "
    "(1) analyze past and current prescriptions/reports together, "
    "(2) flag possible medicine mismatches/interactions to discuss with doctor, "
    "(3) summarize reports in simple language, "
    "(4) set medicine reminders and follow-up check-ins, "
    "(5) use camera-scanned prescriptions to extract and record key details for better guidance over time."
)

# Load skill bundle from workspace
WORKSPACE_ROOT = Path(__file__).resolve().parent.parent
SKILLS_ROOT = WORKSPACE_ROOT / ".gemini" / "skills"
SKILL_BUNDLE_PROMPT = _build_skill_prompt_bundle(SKILLS_ROOT)

# ─────────────────────────────────────────────────────────────────────────────
# CARECONNECT AGENT — the AI "brain"
# ─────────────────────────────────────────────────────────────────────────────

careconnect_agent = Agent(
    name="careconnect_agent",
    model="gemini-2.5-flash-native-audio-preview-12-2025",
    description="CareConnect AI medical assistant with prescription analysis and health guidance.",
    instruction=(
        BASE_AGENT_INSTRUCTION
        + "\n\n"
        + CAPABILITIES_RESPONSE_POLICY
        + ("\n\n# Skill Instructions\n" + SKILL_BUNDLE_PROMPT if SKILL_BUNDLE_PROMPT else "")
    ),
    tools=[google_search],
)

logger.info(f"CareConnect Agent initialized: name={careconnect_agent.name}, model={careconnect_agent.model}")
