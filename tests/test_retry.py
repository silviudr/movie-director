"""RetryPolicy: bounded attempts, deterministic seeds."""

import pytest
from pydantic import ValidationError

from movie_director.pipeline import RetryPolicy


def test_default_allows_three_attempts() -> None:
    policy = RetryPolicy()
    assert policy.should_retry(1)
    assert policy.should_retry(2)
    assert not policy.should_retry(3)


def test_single_attempt_policy_never_retries() -> None:
    assert not RetryPolicy(max_attempts=1).should_retry(1)


def test_max_attempts_must_be_positive() -> None:
    with pytest.raises(ValidationError):
        RetryPolicy(max_attempts=0)


def test_first_attempt_returns_the_base_seed_unchanged() -> None:
    """A first take must be reproducible from the base seed without consulting the policy."""
    assert RetryPolicy().seed_for(20260920, 1) == 20260920


def test_derived_seeds_are_deterministic() -> None:
    a, b = RetryPolicy(), RetryPolicy()
    assert [a.seed_for(7, n) for n in (2, 3, 4)] == [b.seed_for(7, n) for n in (2, 3, 4)]


def test_each_attempt_gets_a_distinct_seed() -> None:
    seeds = [RetryPolicy().seed_for(7, n) for n in range(1, 6)]
    assert len(set(seeds)) == len(seeds)


def test_different_base_seeds_diverge() -> None:
    assert RetryPolicy().seed_for(1, 2) != RetryPolicy().seed_for(2, 2)


def test_seeds_stay_in_range() -> None:
    for n in range(1, 20):
        assert 0 <= RetryPolicy().seed_for(123456, n) < 2**31


def test_attempt_zero_is_rejected() -> None:
    with pytest.raises(ValueError, match="attempt must be >= 1"):
        RetryPolicy().seed_for(1, 0)


def test_policy_is_frozen() -> None:
    with pytest.raises(ValidationError):
        RetryPolicy().max_attempts = 9
