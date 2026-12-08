from app.repositories.chat_store import ChatStore


def test_workflow_survives_between_turns_and_chat_delete_clears_it(tmp_path) -> None:
    store = ChatStore(tmp_path / "chat.sqlite3")
    workflow = {"kind": "triage", "phase": "awaiting_confirmation", "run_id": "RUN-012345abcdef", "decision": "approve"}

    store.set_workflow("admin-1", workflow)
    assert store.get_workflow("admin-1") == workflow
    assert store.get_workflow("operator-1") is None
    store.append_exchange("admin-1", "Review this run", "Pending review", "skill")
    store.clear("admin-1")
    assert store.get_workflow("admin-1") is None
    assert store.list_messages("admin-1") == []
