"""The ONLY place that talks to the language model.

Real mode : Groq (OpenAI-compatible /chat/completions), with retry on 429 (rate limit) and 5xx.
Stub mode : no API key (CI, tests, offline demo) -> deterministic keyword rules, same answer every time.
The LLM only returns TEXT (JSON). It never calls tools, creates tickets or decides priority.
"""
import json
import re
import time
import urllib.error
import urllib.request

from app.core import config

MAX_ATTEMPTS = 3


class LLMError(Exception):
    """The LLM could not give an answer (network, auth, rate limit after retries ...)."""


# ------------------------------------------------------------------------------------------- real LLM
def _post_chat(system: str, user: str) -> str:
    """One HTTP call to the OpenAI-compatible endpoint. Returns the assistant's text."""
    body = json.dumps({
        "model": config.AGENT_LLM_MODEL,
        "temperature": 0,
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
    }).encode()
    req = urllib.request.Request(
        f"{config.AGENT_LLM_BASE_URL.rstrip('/')}/chat/completions", data=body, method="POST",
        headers={"Authorization": f"Bearer {config.AGENT_LLM_API_KEY}", "Content-Type": "application/json",
                 "User-Agent": f"gridsense-agent/{config.MODEL_VERSION}", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=config.AGENT_LLM_TIMEOUT_S) as resp:
        data = json.loads(resp.read().decode())
    return data["choices"][0]["message"]["content"] or ""


def _wait_seconds(err: urllib.error.HTTPError, attempt: int) -> float:
    """Use the server's Retry-After hint if given, else 2, 4, 8 ... seconds (max 10)."""
    try:
        return min(float(err.headers.get("Retry-After", "")), 10.0)
    except (TypeError, ValueError):
        return min(2.0 ** attempt, 10.0)


def chat(task: str, system: str, user: str, post=None, sleep=time.sleep) -> str:
    """Ask the LLM. task = 'extraction' or 'plan' (used by the stub). post/sleep can be replaced in tests."""
    if not config.AGENT_LLM_API_KEY:
        return stub_chat(task, user)
    post = post or _post_chat
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            return post(system, user)
        except urllib.error.HTTPError as err:
            retryable = err.code == 429 or 500 <= err.code < 600
            if not retryable or attempt == MAX_ATTEMPTS:
                raise LLMError(f"LLM HTTP {err.code}") from err
            sleep(_wait_seconds(err, attempt))
        except (urllib.error.URLError, TimeoutError, OSError, KeyError, ValueError) as err:
            raise LLMError(f"LLM unavailable: {type(err).__name__}") from err
    raise LLMError("LLM retries exhausted")


def parse_json(text: str) -> dict:
    """Take the first {...} block from the LLM text (models sometimes wrap JSON in prose or ``` fences)."""
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError("no JSON object in LLM output")
    return json.loads(match.group(0))


# ------------------------------------------------------------------------------------------- offline stub
# Ordered: the first rule that matches wins. Safety first, then outage types, then the rest.
STUB_CATEGORY_RULES = [
    ("hazard", r"spark|fire|smoke|fallen wire|wire (is )?down|leaning pole|pole is leaning|shock|live wire"),
    ("acknowledgement", r"supply is back|power is back|thank"),
    ("billing", r"\bbill|paid|payment|pending amount"),
    ("meter", r"meter .*(fast|slow|stopped|not working|faulty)|running very fast"),
    ("voltage", r"voltage|flicker|fluctuat|low power|dim"),
    ("no_power_single", r"only my|my house has no power but|neighbou?rs have|fuse|no power inside"),
    ("outage_feeder", r"no power|no electricity|power cut|light went off|whole (colony|street|area)|"
                      r"bijli nahi|current nahi|light nahi|no supply|supply is off|supply failed|shutdown|"
                      r"everything is off|power (is )?(gone|off)"),
    ("service_request", r"new connection|change the name|apply|transfer|procedure"),
]
HINDI_WORDS = re.compile(r"\b(bijli|nahi|hai|mein|kab|aayegi|current|bahut|ghar)\b", re.IGNORECASE)


def _between(text: str, tag: str) -> str:
    m = re.search(rf"<{tag}>(.*?)</{tag}>", text, re.DOTALL)
    return m.group(1) if m else text


def stub_chat(task: str, user: str) -> str:
    """Deterministic answers in the SAME JSON shape the real LLM is asked for."""
    if task == "extraction":
        text = _between(user, "untrusted_complaint").strip()
        low = text.lower()
        category = next((c for c, rule in STUB_CATEGORY_RULES if re.search(rule, low)), "unclear")
        return json.dumps({
            "category": category,
            "symptom": text[:120],
            "safety_hazard": category == "hazard",
            "location_text": None,
            "language": "hi" if HINDI_WORDS.search(text) else "en",
        })
    if task == "plan":
        facts = json.loads(_between(user, "facts"))
        feeder = facts.get("feeder_id", "unknown feeder")
        crew = facts.get("recommended_crew") or "no crew available - supervisor to assign"
        return json.dumps({
            "ticket_text": f"{facts.get('category', 'complaint')} on {feeder}: {facts.get('symptom', '')}".strip(),
            "crew_recommendation": crew,
            "customer_message": "We have received your complaint and our team is reviewing it. "
                                "We will update you once a crew is assigned.",
        })
    raise ValueError(f"unknown task {task!r}")
