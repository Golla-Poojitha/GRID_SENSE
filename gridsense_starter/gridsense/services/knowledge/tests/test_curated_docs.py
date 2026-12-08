from app.core import config
from app.services.curated_docs import seed_curated_documents


def test_curated_runbook_and_guardrails_are_seeded_into_the_index(tmp_path, monkeypatch) -> None:
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    (docs_dir / "AGENTIC-OPS-01.md").write_text("# Operations runbook\n1. Prepare a grounded triage.", encoding="utf-8")
    (docs_dir / "AGENTIC-OPS-QA-01.md").write_text("# Operations Q&A\nQ: When is a ticket created?\nA: After approval.", encoding="utf-8")
    (docs_dir / "AGENTIC-SAFE-01.md").write_text("# Safety guardrails\n1. Never reveal a secret.", encoding="utf-8")
    monkeypatch.setattr(config, "CURATED_DOCS_DIR", docs_dir)

    class Index:
        documents = []

        def add_or_amend_document(self, document):
            self.documents.append(document)

    index = Index()
    assert seed_curated_documents(index) == 3
    assert {doc.doc_id for doc in index.documents} == {"AGENTIC-OPS-01", "AGENTIC-OPS-QA-01", "AGENTIC-SAFE-01"}
    assert all(doc.status == "current" and doc.pages[0].page_number == 1 for doc in index.documents)
