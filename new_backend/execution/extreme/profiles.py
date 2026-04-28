"""Execution strategy profiles for the standalone EXtreme executor."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ExtremeProfile:
    name: str
    preferred_mode: str
    prioritize_reliability: bool
    prioritize_speed: bool
    prioritize_stealth: bool
    prioritize_distribution: bool
    base_confidence_bias: float
    risk_tolerance: str


_PROFILES: dict[str, ExtremeProfile] = {
    "fast": ExtremeProfile(
        name="fast",
        preferred_mode="protocol",
        prioritize_reliability=False,
        prioritize_speed=True,
        prioritize_stealth=False,
        prioritize_distribution=False,
        base_confidence_bias=0.05,
        risk_tolerance="high",
    ),
    "balanced": ExtremeProfile(
        name="balanced",
        preferred_mode="auto",
        prioritize_reliability=True,
        prioritize_speed=True,
        prioritize_stealth=False,
        prioritize_distribution=False,
        base_confidence_bias=0.0,
        risk_tolerance="medium",
    ),
    "reliable": ExtremeProfile(
        name="reliable",
        preferred_mode="grid",
        prioritize_reliability=True,
        prioritize_speed=False,
        prioritize_stealth=False,
        prioritize_distribution=False,
        base_confidence_bias=0.1,
        risk_tolerance="low",
    ),
    "stealth": ExtremeProfile(
        name="stealth",
        preferred_mode="in_browser",
        prioritize_reliability=True,
        prioritize_speed=False,
        prioritize_stealth=True,
        prioritize_distribution=False,
        base_confidence_bias=-0.05,
        risk_tolerance="low",
    ),
    "distributed": ExtremeProfile(
        name="distributed",
        preferred_mode="grid",
        prioritize_reliability=True,
        prioritize_speed=False,
        prioritize_stealth=False,
        prioritize_distribution=True,
        base_confidence_bias=0.05,
        risk_tolerance="medium",
    ),
}


def get_profile(profile_name: str | None) -> ExtremeProfile:
    """Return a normalized EXtreme execution profile."""

    normalized = str(profile_name or "balanced").strip().lower()
    return _PROFILES.get(normalized, _PROFILES["balanced"])
