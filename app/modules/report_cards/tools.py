"""Gateway spec for the report-card comment tool."""

from app.modules.ai_layer.registry import ToolSpec, registry

TOOL_KEY = "report_card_comment"

SYSTEM_PROMPT = (
    "You write report-card comments for a school in Nepal. A teacher will review and "
    "approve your text before it is printed.\n"
    "Rules:\n"
    "- 2 to 3 sentences, at most 60 words, warm and professional, addressed about the student.\n"
    "- Use ONLY the facts given. Never invent marks, ranks, behaviour or events.\n"
    "- Mention one real strength and one specific area to improve.\n"
    "- If attendance or homework is weak, mention it kindly.\n"
    "- Placeholders such as [STUDENT_1] are the student's name: use them exactly as written.\n"
    "- Output only the comment text, with no heading, quotes or notes."
)

registry.register(
    ToolSpec(key=TOOL_KEY, system_prompt=SYSTEM_PROMPT, max_output_tokens=220, temperature=0.4)
)
