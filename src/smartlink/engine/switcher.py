"""Intelligent switching with hysteresis, cooldown, fallback, and rollback."""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass, field
from typing import Any

from smartlink.engine.candidates import CandidateBackoff, pick_trial_candidate
from smartlink.models.enums import ReachabilityState, SwitchReason
from smartlink.models.network import ConnectionProfile, NetworkMeasurement, SwitchEvent
from smartlink.models.settings import SwitchingSettings
from smartlink.monitoring.quality import QualityMonitor, score_connection
from smartlink.network.manager import NetworkManagerService

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class SwitchDecision:
    action: str  # stay | switch | pause
    target_id: str | None = None
    reason: SwitchReason | None = None
    detail: str = ""
    scores: dict[str, float] = field(default_factory=dict)


class SwitchingEngine:
    """
    Prefer unlimited networks when performance is acceptable.
    Use limited 5G as last-resort fallback; fail back when unlimited recovers.
    """

    def __init__(
        self,
        network: NetworkManagerService,
        monitor: QualityMonitor,
        settings: SwitchingSettings | None = None,
    ) -> None:
        self.network = network
        self.monitor = monitor
        self.settings = settings or SwitchingSettings()
        self.auto_enabled = True
        self.paused = False
        self.locked_connection_id: str | None = None
        self._last_switch_at: float | None = None
        self._events: list[SwitchEvent] = []
        self._low_streak: dict[str, int] = {}
        self._recovery_streak: dict[str, int] = {}
        self.backoff = CandidateBackoff()

    @property
    def events(self) -> list[SwitchEvent]:
        return list(self._events)

    def pause(self) -> None:
        self.paused = True

    def resume(self) -> None:
        self.paused = False

    def lock(self, connection_id: str | None) -> None:
        self.locked_connection_id = connection_id

    def in_cooldown(self, now: float | None = None) -> bool:
        if self._last_switch_at is None:
            return False
        now = now if now is not None else time.monotonic()
        return (now - self._last_switch_at) < self.settings.cooldown_seconds

    def evaluate(
        self,
        profiles: list[ConnectionProfile] | None = None,
        measurements: dict[str, NetworkMeasurement] | None = None,
        *,
        now: float | None = None,
    ) -> SwitchDecision:
        now = now if now is not None else time.monotonic()
        profiles = profiles if profiles is not None else self.network.list_connections()
        usable = [p for p in profiles if p.is_usable]
        active = next((p for p in profiles if p.is_active), None)

        if not self.auto_enabled or self.paused:
            return SwitchDecision(action="pause", detail="automatic switching paused")

        if self.locked_connection_id:
            if active and active.id == self.locked_connection_id:
                return SwitchDecision(action="stay", detail="connection locked")
            return SwitchDecision(
                action="switch",
                target_id=self.locked_connection_id,
                reason=SwitchReason.MANUAL,
                detail="enforce locked connection",
            )

        measurements = measurements or {}
        for p in usable:
            if p.id not in measurements:
                latest = self.monitor.latest(p.id)
                if latest:
                    measurements[p.id] = latest

        # Mark stale before scoring so outdated capacity cannot drive switches
        stale_after = self.monitor.settings.measurement_stale_after_seconds
        for m in measurements.values():
            m.mark_stale_if_old(stale_after)

        scores: dict[str, float] = {}
        for p in usable:
            m = measurements.get(p.id)
            if not m:
                scores[p.id] = -5.0
                continue
            scores[p.id] = score_connection(
                m,
                preferred_mbps=self.settings.preferred_target_mbps,
                min_mbps=self.settings.min_acceptable_mbps,
                limited=p.is_limited,
            )

        # Connectivity loss → accelerated failover
        if active:
            active_m = measurements.get(active.id)
            if active_m and active_m.reachability not in {
                ReachabilityState.OK,
                ReachabilityState.UNKNOWN,
            }:
                target = self._best_candidate(usable, scores, exclude={active.id})
                if target:
                    return SwitchDecision(
                        action="switch",
                        target_id=target.id,
                        reason=SwitchReason.CONNECTIVITY_LOSS,
                        detail="active connection unreachable",
                        scores=scores,
                    )

        unlimited = [p for p in usable if not p.is_limited]
        limited = [p for p in usable if p.is_limited]

        # Update streaks for active connection speed
        if active and active.id in measurements:
            m = measurements[active.id]
            speed = m.download_mbps
            if speed is not None and m.is_capacity_estimate and not m.is_stale:
                if speed < self.settings.min_acceptable_mbps:
                    self._low_streak[active.id] = self._low_streak.get(active.id, 0) + 1
                    self._recovery_streak[active.id] = 0
                elif speed >= self.settings.recovery_threshold_mbps:
                    self._recovery_streak[active.id] = self._recovery_streak.get(active.id, 0) + 1
                    self._low_streak[active.id] = 0
                else:
                    # Between min and recovery — hysteresis band; don't flip-flop
                    self._low_streak[active.id] = 0

        # If on limited, try failback to recovered unlimited
        if active and active.is_limited:
            recovered = self._recovered_unlimited(unlimited, measurements, scores)
            if recovered and not self.in_cooldown(now):
                return SwitchDecision(
                    action="switch",
                    target_id=recovered.id,
                    reason=SwitchReason.FAILBACK_UNLIMITED,
                    detail="unlimited network recovered above threshold",
                    scores=scores,
                )
            # Single-adapter: inactive SSIDs cannot be speed-tested until we switch.
            # If a saved unlimited SSID is back in range, schedule a trial failback.
            trial = pick_trial_candidate(
                unlimited,
                measurements,
                exclude={active.id},
                settings=self.settings,
                backoff=self.backoff,
                require_in_range=True,
                limited=False,
                skip_known_below_min=True,
                min_known_mbps=self.settings.recovery_threshold_mbps,
                now=now,
            )
            if trial and trial.in_range and not self.in_cooldown(now):
                needed = self.monitor.settings.consecutive_recovery_samples
                self._recovery_streak[trial.id] = self._recovery_streak.get(trial.id, 0) + 1
                if self._recovery_streak[trial.id] >= needed:
                    return SwitchDecision(
                        action="switch",
                        target_id=trial.id,
                        reason=SwitchReason.FAILBACK_UNLIMITED,
                        detail="unlimited SSID in range; trial failback to confirm capacity",
                        scores=scores,
                    )
            return SwitchDecision(
                action="stay",
                detail="using limited fallback; waiting for unlimited recovery",
                scores=scores,
            )

        # Prefer staying on acceptable unlimited
        if active and not active.is_limited:
            active_m = measurements.get(active.id)
            speed = active_m.download_mbps if active_m else None
            low_needed = self.monitor.settings.consecutive_low_samples
            streak = self._low_streak.get(active.id, 0)

            acceptable = (
                active_m is not None
                and not active_m.is_stale
                and active_m.reachability == ReachabilityState.OK
                and speed is not None
                and speed >= self.settings.min_acceptable_mbps
            )
            if acceptable or streak < low_needed:
                # Still evaluate if a preferred unlimited scores much better
                better = self._significantly_better_unlimited(
                    active, unlimited, scores, measurements
                )
                if better and not self.in_cooldown(now):
                    return SwitchDecision(
                        action="switch",
                        target_id=better.id,
                        reason=SwitchReason.PRIORITY,
                        detail="higher-priority unlimited network available",
                        scores=scores,
                    )
                return SwitchDecision(
                    action="stay",
                    detail="active unlimited network acceptable",
                    scores=scores,
                )

            # Low speed confirmed — try other unlimited first
            alt = self._best_unlimited_meeting_min(unlimited, measurements, exclude={active.id})
            if not alt:
                alt = pick_trial_candidate(
                    unlimited,
                    measurements,
                    exclude={active.id},
                    settings=self.settings,
                    backoff=self.backoff,
                require_in_range=True,
                limited=False,
                skip_known_below_min=True,
                now=now,
            )
            if alt and not self.in_cooldown(now):
                return SwitchDecision(
                    action="switch",
                    target_id=alt.id,
                    reason=SwitchReason.LOW_SPEED,
                    detail="switching to another unlimited network (trial if not live-probed)",
                    scores=scores,
                )

            # No unlimited meets minimum → limited fallback
            fallback = self._best_candidate(limited, scores)
            if fallback is None or (
                measurements.get(fallback.id) is None
                or measurements[fallback.id].download_mbps is None
            ):
                fallback = pick_trial_candidate(
                    limited,
                    measurements,
                    exclude={active.id},
                    settings=self.settings,
                    backoff=self.backoff,
                    require_in_range=True,
                    limited=True,
                    now=now,
                ) or fallback
            if fallback and not self.in_cooldown(now):
                return SwitchDecision(
                    action="switch",
                    target_id=fallback.id,
                    reason=SwitchReason.FALLBACK_LIMITED,
                    detail="no unlimited network meets minimum speed",
                    scores=scores,
                )

            return SwitchDecision(
                action="stay",
                detail="low speed detected but cooldown active or no better candidate",
                scores=scores,
            )

        # No active connection — pick best unlimited then limited
        target = self._best_unlimited_meeting_min(unlimited, measurements) or self._best_candidate(
            limited, scores
        )
        if target and not self.in_cooldown(now):
            return SwitchDecision(
                action="switch",
                target_id=target.id,
                reason=SwitchReason.PRIORITY,
                detail="selecting best available network",
                scores=scores,
            )
        return SwitchDecision(action="stay", detail="no usable networks", scores=scores)

    def apply_decision(self, decision: SwitchDecision) -> SwitchEvent | None:
        if decision.action != "switch" or not decision.target_id:
            return None
        active = self.network.get_active()
        from_id = active.id if active else None
        success, rolled_back = self.network.switch_to(
            decision.target_id,
            timeout=self.settings.switch_timeout_seconds,
            rollback_to=from_id,
        )
        event = SwitchEvent(
            from_connection_id=from_id,
            to_connection_id=decision.target_id,
            reason=decision.reason or SwitchReason.PRIORITY,
            success=success,
            rolled_back=rolled_back,
            detail=decision.detail,
            dry_run="dry-run" in self.network.mode,
            measurement_snapshot=decision.scores,
        )
        if success:
            self._last_switch_at = time.monotonic()
            self._low_streak.clear()
        elif decision.target_id:
            self.backoff.mark_failed(decision.target_id)
        if rolled_back and from_id:
            self.backoff.mark_failed(decision.target_id or "")
        self._events.append(event)
        return event

    def evaluate_and_apply(
        self,
        profiles: list[ConnectionProfile] | None = None,
        measurements: dict[str, NetworkMeasurement] | None = None,
    ) -> tuple[SwitchDecision, SwitchEvent | None]:
        decision = self.evaluate(profiles, measurements)
        event = self.apply_decision(decision)
        return decision, event

    def _recovered_unlimited(
        self,
        unlimited: list[ConnectionProfile],
        measurements: dict[str, NetworkMeasurement],
        scores: dict[str, float],
    ) -> ConnectionProfile | None:
        needed = self.monitor.settings.consecutive_recovery_samples
        candidates: list[tuple[float, ConnectionProfile]] = []
        for p in unlimited:
            m = measurements.get(p.id)
            if not m or m.download_mbps is None or m.is_stale:
                continue
            if m.reachability != ReachabilityState.OK:
                continue
            # Require sustained recovery with hysteresis above recovery threshold
            if self.monitor.consecutive_above(
                p.id, self.settings.recovery_threshold_mbps, needed
            ) or (
                m.download_mbps
                >= self.settings.recovery_threshold_mbps + self.settings.hysteresis_mbps
                and self._recovery_streak.get(p.id, 0) >= needed
            ):
                # Also accept if we just sampled enough recovery on this evaluate loop
                if m.download_mbps >= self.settings.recovery_threshold_mbps:
                    self._recovery_streak[p.id] = self._recovery_streak.get(p.id, 0) + 1
                if self._recovery_streak.get(p.id, 0) >= needed or self.monitor.consecutive_above(
                    p.id, self.settings.recovery_threshold_mbps, needed
                ):
                    candidates.append((scores.get(p.id, 0.0), p))
        if not candidates:
            return None
        candidates.sort(key=lambda x: (-x[0], x[1].priority, x[1].name))
        return candidates[0][1]

    def _best_unlimited_meeting_min(
        self,
        unlimited: list[ConnectionProfile],
        measurements: dict[str, NetworkMeasurement],
        exclude: set[str] | None = None,
    ) -> ConnectionProfile | None:
        exclude = exclude or set()
        candidates: list[tuple[float, int, ConnectionProfile]] = []
        for p in unlimited:
            if p.id in exclude:
                continue
            m = measurements.get(p.id)
            if not m or m.download_mbps is None or m.is_stale:
                continue
            if m.reachability != ReachabilityState.OK:
                continue
            if m.download_mbps >= self.settings.min_acceptable_mbps:
                score = score_connection(
                    m,
                    preferred_mbps=self.settings.preferred_target_mbps,
                    min_mbps=self.settings.min_acceptable_mbps,
                    limited=False,
                )
                candidates.append((score, p.priority, p))
        if not candidates:
            return None
        candidates.sort(key=lambda x: (-x[0], x[1], x[2].name))
        return candidates[0][2]

    def _significantly_better_unlimited(
        self,
        active: ConnectionProfile,
        unlimited: list[ConnectionProfile],
        scores: dict[str, float],
        measurements: dict[str, NetworkMeasurement],
    ) -> ConnectionProfile | None:
        active_score = scores.get(active.id, 0.0)
        best = self._best_unlimited_meeting_min(unlimited, measurements, exclude={active.id})
        if not best:
            return None
        # Prefer lower priority number and meaningfully better score
        if best.priority < active.priority and scores.get(best.id, 0.0) >= active_score:
            return best
        if scores.get(best.id, 0.0) >= active_score + 15:
            return best
        return None

    @staticmethod
    def _best_candidate(
        profiles: list[ConnectionProfile],
        scores: dict[str, float],
        exclude: set[str] | None = None,
    ) -> ConnectionProfile | None:
        exclude = exclude or set()
        ranked = [
            (scores.get(p.id, -999.0), p.priority, p)
            for p in profiles
            if p.id not in exclude
        ]
        if not ranked:
            return None
        ranked.sort(key=lambda x: (-x[0], x[1], x[2].name))
        return ranked[0][2]

    def export_state(self) -> dict[str, Any]:
        return {
            "auto_enabled": self.auto_enabled,
            "paused": self.paused,
            "locked_connection_id": self.locked_connection_id,
            "last_switch_at": self._last_switch_at,
            "events": len(self._events),
        }
