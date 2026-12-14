"""User isolation part 2: anonymous session cache and dialogue turn state."""

from __future__ import annotations

from contextlib import contextmanager

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from hinaa_api.dialogue_state import ConversationTurnState, DialogueStateService
from hinaa_api.persistence.orm import ConversationTurnState as OrmState
from hinaa_api.services import ConversationService


class _Memory:
    def compact_if_needed(self, *args, **kwargs) -> None:
        return None

    def context(self, session_id):
        return [("user", "alice's secret")]

    def learned_memories(self, session_id):
        return ["alice likes tea"]


def _service(memory_service):
    svc = ConversationService.__new__(ConversationService)
    svc.memory = _Memory()
    svc.memory_service = memory_service
    svc._session_owner_conflict = lambda session_id, user_id: False
    return svc


def test_anonymous_caller_gets_no_cache_when_persistence_is_on() -> None:
    svc = _service(memory_service=object())
    assert svc._resolve_session_history("shared-session", None, user_id=None) == []


def test_identified_caller_still_gets_their_cache() -> None:
    svc = _service(memory_service=object())
    assert svc._resolve_session_history("s1", None, user_id="alice") == [("user", "alice's secret")]


def test_local_single_user_mode_keeps_the_cache() -> None:
    svc = _service(memory_service=None)
    assert svc._resolve_session_history("s1", None, user_id=None) == [("user", "alice's secret")]


@pytest.fixture()
def state_service() -> DialogueStateService:
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    OrmState.__table__.create(engine)
    factory = sessionmaker(bind=engine, expire_on_commit=False)

    @contextmanager
    def session_factory():
        with factory() as session:
            yield session

    return DialogueStateService(session_factory)


def test_turn_state_is_owner_scoped(state_service: DialogueStateService) -> None:
    alice = ConversationTurnState.empty("c1", "alice")
    alice.active_topic = "alice-private-topic"
    state_service.save(alice)

    assert state_service.load("c1", "alice").active_topic == "alice-private-topic"
    bob_view = state_service.load("c1", "bob")
    assert bob_view.active_topic != "alice-private-topic"
    assert state_service.owner_conflict("c1", "bob") is True
    assert state_service.owner_conflict("c1", "alice") is False

    bob_view.active_topic = "bob-overwrite"
    state_service.save(bob_view)
    assert state_service.load("c1", "alice").active_topic == "alice-private-topic"


def test_learned_session_facts_follow_the_same_rules() -> None:
    assert _service(memory_service=object())._session_learned_memories("s", None) == []
    assert _service(memory_service=object())._session_learned_memories("s", "alice") == ["alice likes tea"]
    assert _service(memory_service=None)._session_learned_memories("s", None) == ["alice likes tea"]
    svc = _service(memory_service=None)
    svc._session_owner_conflict = lambda session_id, user_id: True
    assert svc._session_learned_memories("s", "bob") == []


def test_unidentified_caller_cannot_read_or_overwrite_owned_state(state_service: DialogueStateService) -> None:
    alice = ConversationTurnState.empty("c2", "alice")
    alice.active_topic = "alice-topic"
    state_service.save(alice)

    anon = state_service.load("c2")
    assert anon.active_topic != "alice-topic"
    assert state_service.owner_conflict("c2", None) is True

    anon.user_id = None
    anon.active_topic = "anon-overwrite"
    state_service.save(anon)
    assert state_service.load("c2", "alice").active_topic == "alice-topic"


def test_ownerless_legacy_rows_still_load(state_service: DialogueStateService) -> None:
    legacy = ConversationTurnState.empty("c3")
    legacy.active_topic = "legacy"
    state_service.save(legacy)
    assert state_service.load("c3").active_topic == "legacy"
    assert state_service.load("c3", "alice").active_topic == "legacy"


def _binding_service(memory_service):
    from collections import OrderedDict

    svc = ConversationService.__new__(ConversationService)
    svc.memory_service = memory_service
    svc._session_owners = OrderedDict()
    return svc


def test_signed_in_user_cannot_take_over_an_anonymous_session() -> None:
    svc = _binding_service(memory_service=object())
    svc._bind_session_owner("s-anon", None)
    assert svc._session_owner_conflict("s-anon", None) is False
    assert svc._session_owner_conflict("s-anon", "alice") is True
    svc._bind_session_owner("s-anon", "alice")
    assert svc._session_owner_conflict("s-anon", "alice") is True


def test_anonymous_caller_cannot_take_over_a_signed_in_session() -> None:
    svc = _binding_service(memory_service=object())
    svc._bind_session_owner("s1", "alice")
    assert svc._session_owner_conflict("s1", None) is True
    svc._bind_session_owner("s1", None)
    assert svc._session_owner_conflict("s1", "alice") is False


def test_local_mode_does_not_bind_anonymous_sessions() -> None:
    svc = _binding_service(memory_service=None)
    svc._bind_session_owner("s1", None)
    assert "s1" not in svc._session_owners


def test_ownership_never_uses_client_supplied_user_id() -> None:
    """TurnRequest.userId comes from the request body; ownership must use the
    server-resolved user_id only."""
    import inspect

    import hinaa_api.services as services_module

    source = inspect.getsource(services_module)
    assert 'getattr(turn_request, "userId"' not in source
