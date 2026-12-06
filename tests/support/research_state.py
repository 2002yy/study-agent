"""Shared, function-scoped SQLite fixtures for durable research scenarios."""

from datetime import datetime, timedelta, timezone

import pytest

from src.infrastructure.sqlite.database import RuntimeDatabase
from src.repositories.research_state_repository import ResearchStateRepository
from src.repositories.research_tier_repository import ResearchTierRepository


@pytest.fixture
def db(tmp_path):
    database = RuntimeDatabase(tmp_path / "runtime.sqlite")
    database.initialize()
    return database


@pytest.fixture(name="repository")
def state_repository(db):
    return ResearchStateRepository(db)


@pytest.fixture(name="repository")
def tier_repository(db):
    return ResearchTierRepository(db)


def create_research(repository, research_id="research-1", *, question="what is the state of X?"):
    return repository.create(
        research_id=research_id,
        thread_id="thread-1",
        operation_id="operation-1",
        original_question=question,
        question=question,
        tier="standard",
    )


def now(offset_seconds: float = 0.0) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=offset_seconds)).isoformat()


def create_authorized_research(db, research_id="research-1", *, operation_id="operation-1", tier="standard"):
    states = ResearchStateRepository(db)
    states.create(
        research_id=research_id,
        thread_id="thread-1",
        operation_id=operation_id,
        original_question="what is X?",
        question="what is X?",
        tier=tier,
    )
    return states
