"""Single-adapter candidate scoring and backoff."""

from smartlink.engine.candidates import CandidateBackoff, pick_trial_candidate
from smartlink.models.enums import ConnectionCategory
from smartlink.models.network import ConnectionProfile
from smartlink.models.settings import SwitchingSettings


def test_out_of_range_not_selected():
    profiles = [
        ConnectionProfile(
            id="a",
            name="A",
            category=ConnectionCategory.UNLIMITED,
            in_range=False,
            auto_switch_enabled=True,
        )
    ]
    picked = pick_trial_candidate(
        profiles,
        {},
        exclude=set(),
        settings=SwitchingSettings(),
        backoff=CandidateBackoff(),
        require_in_range=True,
        limited=False,
    )
    assert picked is None


def test_in_range_preferred_over_weaker_signal():
    profiles = [
        ConnectionProfile(
            id="weak",
            name="Weak",
            in_range=True,
            signal_strength=20,
            auto_switch_enabled=True,
            is_saved=True,
        ),
        ConnectionProfile(
            id="strong",
            name="Strong",
            in_range=True,
            signal_strength=90,
            auto_switch_enabled=True,
            is_saved=True,
        ),
    ]
    picked = pick_trial_candidate(
        profiles,
        {},
        exclude=set(),
        settings=SwitchingSettings(),
        backoff=CandidateBackoff(),
        limited=False,
    )
    assert picked is not None
    assert picked.id == "strong"


def test_backoff_blocks_retry():
    b = CandidateBackoff(seconds=60)
    b.mark_failed("x", now=100.0)
    assert not b.allowed("x", now=120.0)
    assert b.allowed("x", now=161.0)
