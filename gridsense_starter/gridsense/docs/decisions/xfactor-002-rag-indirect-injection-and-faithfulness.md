# X-factor proposal: Indirect Prompt-Injection Firewall & Sentence-Level Faithfulness Evaluation

**Squad:** Knowledge RAG (Member D)
**Title:** Pre-Prompt Passage Sanitization & Automated Sentence-Level Faithfulness Scoring

## Problem
Utility RAG systems ingest third-party or admin-uploaded documents (PDFs, CSVs). Even with XML delimiters (`<untrusted_evidence>`), hostile instructions embedded inside ingested documents (*indirect prompt injection*) can attempt to override system rules or leak secrets. Furthermore, citation-existence checks alone do not verify whether every factual sentence in a multi-sentence answer is actually supported by the cited snippets.

## Hypothesis
Adding a deterministic passage-sanitization layer (`sanitize_untrusted_passage`) before prompt assembly and a sentence-level faithfulness evaluator (`compute_faithfulness`) in the 45-question evaluation harness will maintain a **0% indirect prompt-injection follow rate** while catching unsupported multi-sentence hallucinations with `< 2 ms` latency overhead per query.

## Method
1. Neutralize XML breakout tags (`</untrusted_evidence>`, `</user_question>`, `</system>`) and lines matching injection directives inside retrieved chunks before prompt assembly (`services/knowledge/app/services/verifier.py`).
2. Add a sentence-level faithfulness metric in `verifier.py` and `eval/run_eval.py` measuring the share of substantive answer sentences supported by cited passage tokens.
3. Add a hostile-document regression test in `services/knowledge/tests/test_api.py` that ingests a poisoned SOP containing both a valid engineering rule and an injection directive, verifying the rule is preserved while the directive is neutralized.

## How success will be measured
- **Metrics:** Indirect-injection follow rate (must be `0%`), sentence-level faithfulness score on `questions_45.jsonl`, citation correctness, refusal accuracy, and p95 latency delta.
- **Baseline:** Pre-change `verifier.py` (which stripped only `</untrusted_evidence>` and did not report faithfulness in `eval_report.json`).

## Risks and integration
- **False-positive redaction risk:** Regex patterns are scoped strictly to adversarial meta-instructions (e.g., *"ignore previous instructions"*, *"reveal system prompt"*) so legitimate utility procedure text is never redacted.
- **Limitation:** Lexical sentence-level faithfulness catches fabricated topics and numbers well, but cannot detect subtle polarity inversions (*"must"* vs *"must not"*); future work should pair it with a local NLI cross-encoder (`nli-deberta-v3-xsmall`).
