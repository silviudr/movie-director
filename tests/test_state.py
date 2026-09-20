"""The transition table itself."""

import pytest

from movie_director.pipeline import (
    TERMINAL_STATES,
    TRANSITIONS,
    StageState,
    TransitionRecord,
    is_legal_transition,
)

LEGAL = [(src, dst) for src, dsts in TRANSITIONS.items() for dst in dsts]


@pytest.mark.parametrize(("source", "target"), LEGAL)
def test_every_legal_edge_is_accepted(source: StageState, target: StageState) -> None:
    assert is_legal_transition(source, target)


@pytest.mark.parametrize(
    ("source", "target"),
    [
        (StageState.PENDING, StageState.ACCEPTED),
        (StageState.PENDING, StageState.GENERATING),
        (StageState.BINDING_ASSETS, StageState.EVALUATING),
        (StageState.GENERATING, StageState.ACCEPTED),
        (StageState.GENERATING, StageState.BINDING_ASSETS),
        (StageState.ACCEPTED, StageState.GENERATING),
        (StageState.FAILED, StageState.PENDING),
        (StageState.EVALUATING, StageState.BINDING_ASSETS),
    ],
)
def test_illegal_edges_are_rejected(source: StageState, target: StageState) -> None:
    assert not is_legal_transition(source, target)


def test_every_state_appears_in_the_table() -> None:
    assert set(TRANSITIONS) == set(StageState)


def test_terminal_states_have_no_successors() -> None:
    assert set(TERMINAL_STATES) == {StageState.ACCEPTED, StageState.FAILED}
    for state in TERMINAL_STATES:
        assert TRANSITIONS[state] == frozenset()


def test_the_retry_edge_exists() -> None:
    """EVALUATING -> GENERATING is the only cycle in the graph."""
    assert is_legal_transition(StageState.EVALUATING, StageState.GENERATING)


def test_every_state_can_reach_failure() -> None:
    for state in StageState:
        if state in TERMINAL_STATES:
            continue
        assert is_legal_transition(state, StageState.FAILED), state


def test_transition_record_is_frozen_and_timestamped() -> None:
    record = TransitionRecord(
        source=StageState.PENDING, target=StageState.BINDING_ASSETS, stage="assets", attempt=1
    )
    assert record.at.tzinfo is not None
    with pytest.raises(Exception, match="frozen"):
        record.stage = "other"
