"""User configuration for controlled local code reviews."""
import re

DEFAULTS = {
    "client": "claude",
    "claude_model": "sonnet",
    "codex_model": "gpt-6.2-sol",
    "max_rounds": 1,
    "max_questions": 0,
    "max_diff_kib": 256,
    "claude_budget_usd": 0.50,
}


def resolve_review(config):
    raw = config.get("review", {})
    if not isinstance(raw, dict):
        raise TypeError("review must be an object")
    values = DEFAULTS | raw
    if values["client"] not in ("claude", "codex"):
        raise ValueError("Review client must be claude or codex")
    for key in ("claude_model", "codex_model"):
        if not isinstance(values[key], str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,127}", values[key]):
            raise ValueError(f"{key} must be a model name or identifier")
    rounds = values["max_rounds"]
    if type(rounds) is not int or not 1 <= rounds <= 5:
        raise ValueError("Maximum review rounds must be between 1 and 5")
    questions = values["max_questions"]
    if type(questions) is not int or not 0 <= questions <= 5:
        raise ValueError("Maximum question replies must be between 0 and 5")
    diff_kib = values["max_diff_kib"]
    if type(diff_kib) is not int or not 16 <= diff_kib <= 1024:
        raise ValueError("Maximum review patch size must be between 16 and 1024 KiB")
    budget = values["claude_budget_usd"]
    if type(budget) not in (int, float) or not 0.01 <= budget <= 100:
        raise ValueError("Claude estimated budget per call must be between 0.01 and 100 USD")
    return values
