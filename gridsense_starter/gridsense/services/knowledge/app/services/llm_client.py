"""LLM client abstraction supporting Groq / OpenAI-compatible APIs and a deterministic stub.

Uses httpx directly with explicit timeouts so outbound calls never hang FastAPI workers.
"""
from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass
from typing import Protocol

import httpx

from app.core import config


@dataclass(frozen=True)
class LLMResponse:
    content: str
    model: str
    provider: str
    prompt_tokens: int = 0
    completion_tokens: int = 0


class LLMClient(Protocol):
    provider: str
    model: str

    def generate(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        ...

    def generate_text(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        ...


class OpenAICompatibleLLMClient:
    """Client for GroqCloud (https://api.groq.com/openai/v1) or any OpenAI-compatible endpoint."""

    def __init__(
        self,
        api_key: str = config.LLM_API_KEY,
        base_url: str = config.LLM_BASE_URL,
        model: str = config.LLM_MODEL,
        provider: str = config.LLM_PROVIDER,
        timeout: float = config.LLM_TIMEOUT_SECONDS,
    ) -> None:
        self.api_key = api_key
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.provider = provider
        self.timeout = timeout

    def _complete(self, system_prompt: str, user_prompt: str, *, json_mode: bool) -> LLMResponse:
        if not self.api_key:
            raise RuntimeError("GROQ_API_KEY is not configured")

        payload = {
            "model": self.model,
            "temperature": config.LLM_TEMPERATURE,
            "max_tokens": config.LLM_MAX_TOKENS,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_prompt},
            ],
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
        }
        with httpx.Client(timeout=self.timeout) as client:
            resp = None
            for attempt in range(3):
                resp = client.post(
                    f"{self.base_url}/chat/completions",
                    headers=headers,
                    json=payload,
                )
                if resp.status_code != 429 or attempt == 2:
                    break
                retry_after = float(resp.headers.get("retry-after", 2 * (attempt + 1)))
                time.sleep(min(retry_after, 6.0))
            assert resp is not None
            resp.raise_for_status()
            data = resp.json()

        choices = data.get("choices") or []
        if not choices:
            raise RuntimeError("LLM returned no choices")
        content = choices[0].get("message", {}).get("content", "")
        usage = data.get("usage") or {}
        return LLMResponse(
            content=content,
            model=data.get("model", self.model),
            provider=self.provider,
            prompt_tokens=int(usage.get("prompt_tokens", 0)),
            completion_tokens=int(usage.get("completion_tokens", 0)),
        )

    def generate(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        """Generate JSON for the citation-verification RAG pipeline."""
        return self._complete(system_prompt, user_prompt, json_mode=True)

    def generate_text(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        """Generate plain conversational text for the authenticated chat endpoint."""
        return self._complete(system_prompt, user_prompt, json_mode=False)


class DeterministicStubLLMClient:
    """Offline extractive stub for CI/unit tests when no live LLM key is configured.

    Extracts matching sentences directly from the <untrusted_evidence> blocks and cites them,
    or refuses if lexical overlap is weak. Clearly labelled as provider='stub'.
    """

    def __init__(self, model: str = "deterministic-extractive-stub") -> None:
        self.provider = "stub"
        self.model = model

    def generate(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        q_match = re.search(
            r"<user_question>\s*(.*?)\s*</user_question>",
            user_prompt,
            re.DOTALL,
        )
        question = q_match.group(1).strip() if q_match else ""
        q_terms = {
            t for t in re.findall(r"[a-z0-9]+", question.lower())
            if len(t) > 2 and t not in {"the", "and", "for", "with", "what", "when", "does", "are", "how", "from", "that", "this"}
        }

        evidences = re.findall(
            r'<untrusted_evidence id="(C\d+)">\s*(.*?)\s*</untrusted_evidence>',
            user_prompt,
            re.DOTALL,
        )
        best: list[tuple[int, str, str]] = []
        for cid, body in evidences:
            # Strip the synthetic header line [DOC ...]
            lines = [ln.strip() for ln in body.split("\n") if ln.strip() and not ln.strip().startswith("[")]
            clean_body = " ".join(lines)
            body_terms = set(re.findall(r"[a-z0-9]+", clean_body.lower()))
            overlap = len(q_terms & body_terms)
            if overlap > 0:
                best.append((overlap, cid, clean_body))

        best.sort(key=lambda x: x[0], reverse=True)
        min_needed = 2 if len(q_terms) >= 4 else 1
        if not best or best[0][0] < min_needed:
            return LLMResponse(
                content=json.dumps(
                    {
                        "refused": True,
                        "reason": "The retrieved GridSense documents do not contain enough evidence to answer this question.",
                        "answer": "I cannot find sufficient evidence in the current GridSense procedures to answer this question.",
                        "cited_ids": [],
                    }
                ),
                model=self.model,
                provider=self.provider,
            )

        top = best[:2]
        answer_parts = [f"{text} [{cid}]" for _, cid, text in top]
        return LLMResponse(
            content=json.dumps(
                {
                    "refused": False,
                    "reason": "",
                    "answer": " ".join(answer_parts),
                    "cited_ids": [cid for _, cid, _ in top],
                }
            ),
            model=self.model,
            provider=self.provider,
        )

    def generate_text(self, system_prompt: str, user_prompt: str) -> LLMResponse:
        return LLMResponse(
            content="Groq chat is unavailable because GROQ_API_KEY is not configured. I can still answer from the indexed GridSense knowledge base and the skills available to your account.",
            model=self.model,
            provider=self.provider,
        )


def build_llm_client() -> LLMClient:
    """Create the configured LLM client; falls back to stub only when explicitly requested or key absent."""
    if config.GROQ_API_KEY:
        return OpenAICompatibleLLMClient(
            api_key=config.GROQ_API_KEY,
            base_url=config.LLM_BASE_URL,
            model=config.LLM_MODEL,
            provider="groq",
            timeout=config.LLM_TIMEOUT_SECONDS,
        )
    provider = config.LLM_PROVIDER.lower()
    if provider == "stub" or not config.LLM_API_KEY:
        return DeterministicStubLLMClient()
    return OpenAICompatibleLLMClient(
        api_key=config.LLM_API_KEY,
        base_url=config.LLM_BASE_URL,
        model=config.LLM_MODEL,
        provider=provider,
        timeout=config.LLM_TIMEOUT_SECONDS,
    )
