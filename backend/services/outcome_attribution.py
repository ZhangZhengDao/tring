"""Outcome attribution and calibration updater."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend.models import EvidenceAtom, Hypothesis, OutcomeAttribution, UserMemory


def _outcome_score(verdict: str | None) -> float:
    mapping = {
        "positive": 1.0,
        "mixed": 0.55,
        "flat": 0.45,
        "negative": 0.0,
    }
    return mapping.get(str(verdict or "unknown"), 0.35)


def _confidence_bucket(confidence: float) -> str:
    score = int(max(0, min(99, confidence)))
    lower = (score // 10) * 10
    upper = lower + 9
    return f"{lower:02d}-{upper:02d}"


def _update_avg(bucket: dict[str, Any], key: str, value: float) -> None:
    total = float(bucket.get(key, 0.0) or 0.0)
    count = int(bucket.get("total", 0) or 0)
    bucket[key] = round((total * max(count - 1, 0) + value) / max(count, 1), 4)


async def _update_calibration_profile(
    user_id: str,
    db: AsyncSession,
    *,
    tone: str,
    verdict: str,
    return_pct: float,
    primary_action: str,
    archetype: str,
    case_confidence: float,
    analyzer_breakdown: list[dict[str, Any]],
    twin_exposure_breakdown: list[dict[str, Any]],
    recommended_weight_updates: dict[str, Any],
) -> dict[str, Any]:
    result = await db.execute(select(UserMemory).where(UserMemory.user_id == user_id))
    memory = result.scalars().first()
    if not memory:
        memory = UserMemory(user_id=user_id)
        db.add(memory)
        await db.flush()

    profile = dict(memory.calibration_profile or {})
    score = _outcome_score(verdict)

    detector_stats = dict(profile.get("detector_regime_stats") or {})
    for analyzer in analyzer_breakdown:
        name = analyzer.get("analyzer") or "unknown"
        tone_bucket = dict((detector_stats.get(name) or {}).get(tone) or {})
        tone_bucket["total"] = int(tone_bucket.get("total", 0) or 0) + 1
        tone_bucket["wins"] = int(tone_bucket.get("wins", 0) or 0) + (1 if score >= 0.55 else 0)
        _update_avg(tone_bucket, "avg_return", float(return_pct or 0))
        name_bucket = dict(detector_stats.get(name) or {})
        name_bucket[tone] = tone_bucket
        detector_stats[name] = name_bucket

    action_stats = dict(profile.get("action_archetype_stats") or {})
    action_bucket = dict((action_stats.get(primary_action) or {}).get(archetype) or {})
    action_bucket["total"] = int(action_bucket.get("total", 0) or 0) + 1
    action_bucket["wins"] = int(action_bucket.get("wins", 0) or 0) + (1 if score >= 0.55 else 0)
    _update_avg(action_bucket, "avg_return", float(return_pct or 0))
    action_root = dict(action_stats.get(primary_action) or {})
    action_root[archetype] = action_bucket
    action_stats[primary_action] = action_root

    twin_stats = dict(profile.get("twin_exposure_stats") or {})
    for exposure in twin_exposure_breakdown:
        name = exposure.get("name") or "unknown"
        bucket = dict(twin_stats.get(name) or {})
        bucket["total"] = int(bucket.get("total", 0) or 0) + 1
        bucket["wins"] = int(bucket.get("wins", 0) or 0) + (1 if score >= 0.55 else 0)
        _update_avg(bucket, "avg_return", float(return_pct or 0))
        twin_stats[name] = bucket

    confidence_stats = dict(profile.get("confidence_tracking") or {})
    conf_bucket_name = _confidence_bucket(case_confidence)
    conf_bucket = dict(confidence_stats.get(conf_bucket_name) or {})
    conf_bucket["total"] = int(conf_bucket.get("total", 0) or 0) + 1
    conf_bucket["wins"] = int(conf_bucket.get("wins", 0) or 0) + (1 if score >= 0.55 else 0)
    _update_avg(conf_bucket, "avg_return", float(return_pct or 0))
    confidence_stats[conf_bucket_name] = conf_bucket

    weight_bias = dict(profile.get("weight_bias") or {})
    analyzer_bias = dict(weight_bias.get("analyzer_bias") or {})
    regime_bias = dict(weight_bias.get("regime_bias") or {})
    twin_bias = dict(weight_bias.get("twin_bias") or {})

    for analyzer, delta in (recommended_weight_updates.get("analyzer_bias") or {}).items():
        analyzer_bias[analyzer] = round(float(analyzer_bias.get(analyzer, 0) or 0) + float(delta or 0), 4)
    for regime_name, delta in (recommended_weight_updates.get("regime_bias") or {}).items():
        regime_bias[regime_name] = round(float(regime_bias.get(regime_name, 0) or 0) + float(delta or 0), 4)
    for exposure_name, delta in (recommended_weight_updates.get("twin_bias") or {}).items():
        twin_bias[exposure_name] = round(float(twin_bias.get(exposure_name, 0) or 0) + float(delta or 0), 4)

    confidence_error = score - (case_confidence / 100.0)
    weight_bias["confidence_adjustment"] = round(
        float(weight_bias.get("confidence_adjustment", 0) or 0) + confidence_error * 6,
        4,
    )
    weight_bias["analyzer_bias"] = analyzer_bias
    weight_bias["regime_bias"] = regime_bias
    weight_bias["twin_bias"] = twin_bias

    profile["detector_regime_stats"] = detector_stats
    profile["action_archetype_stats"] = action_stats
    profile["twin_exposure_stats"] = twin_stats
    profile["confidence_tracking"] = confidence_stats
    profile["weight_bias"] = weight_bias
    memory.calibration_profile = profile
    return profile


async def record_outcome_attribution(
    case,
    review,
    db: AsyncSession,
) -> OutcomeAttribution:
    atoms_result = await db.execute(
        select(EvidenceAtom).where(EvidenceAtom.decision_case_id == case.case_id)
    )
    atoms = atoms_result.scalars().all()

    hypothesis = None
    if case.primary_hypothesis_id:
        hypothesis_result = await db.execute(
            select(Hypothesis).where(Hypothesis.hypothesis_id == case.primary_hypothesis_id)
        )
        hypothesis = hypothesis_result.scalars().first()

    tone = str((review.regime_snapshot or case.regime_snapshot or {}).get("tone") or "neutral")
    return_pct = float(review.return_pct or 0)
    verdict = str(review.outcome or "unknown")
    case_confidence = float(
        ((case.inference_summary or {}).get("confidence"))
        or (hypothesis.confidence * 100 if hypothesis and hypothesis.confidence is not None else case.confidence or 50)
    )
    if case_confidence <= 1.0:
        case_confidence *= 100

    analyzer_buckets: dict[str, dict[str, Any]] = {}
    for atom in atoms:
        name = atom.detector_name or "unknown"
        bucket = analyzer_buckets.setdefault(name, {
            "analyzer": name,
            "supporting": 0,
            "contradictory": 0,
            "context": 0,
            "avg_strength": 0.0,
            "avg_confidence": 0.0,
        })
        classification = (atom.payload or {}).get("classification") or "context"
        bucket[classification] = int(bucket.get(classification, 0) or 0) + 1
        bucket["avg_strength"] += float(atom.strength or 0)
        bucket["avg_confidence"] += float(atom.confidence or 0)

    analyzer_breakdown = []
    score = _outcome_score(verdict)
    analyzer_bias_updates: dict[str, float] = {}
    for bucket in analyzer_buckets.values():
        total = max(1, bucket["supporting"] + bucket["contradictory"] + bucket["context"])
        avg_strength = bucket["avg_strength"] / total
        avg_confidence = bucket["avg_confidence"] / total
        hit_rate_hint = score if bucket["supporting"] >= bucket["contradictory"] else (1 - score)
        analyzer_breakdown.append({
            "analyzer": bucket["analyzer"],
            "supporting": bucket["supporting"],
            "contradictory": bucket["contradictory"],
            "context": bucket["context"],
            "avg_strength": round(avg_strength, 3),
            "avg_confidence": round(avg_confidence, 3),
            "regime_tone": tone,
            "hit_rate_hint": round(hit_rate_hint, 3),
        })
        analyzer_bias_updates[bucket["analyzer"]] = round((hit_rate_hint - 0.5) * 0.08, 4)

    twin_snapshot = case.twin_snapshot or {}
    twin_exposure_breakdown = []
    shared_relations = list(twin_snapshot.get("shared_relations") or [])
    if not shared_relations and hypothesis:
        shared_relations = list((hypothesis.payload or {}).get("shared_relations") or [])
    for relation in shared_relations[:8]:
        twin_exposure_breakdown.append({
            "name": relation,
            "crowding_risk": twin_snapshot.get("crowding_risk"),
            "impact": "drag" if verdict == "negative" else "tailwind" if verdict == "positive" else "mixed",
        })

    confidence_realized = round(score, 3)
    confidence_expected = round(case_confidence / 100.0, 3)
    calibration_gap = round(confidence_realized - confidence_expected, 3)

    action_effectiveness = {
        "primary_action": case.primary_action,
        "case_archetype": case.case_archetype or (hypothesis.archetype if hypothesis else "general"),
        "review_window": review.review_window,
        "verdict": verdict,
        "return_pct": return_pct,
        "regime_tone": tone,
        "utility_best_action": (case.utility_summary or {}).get("best_action"),
        "utility_best_score": (case.utility_summary or {}).get("best_score"),
    }
    confidence_calibration = {
        "expected_confidence": confidence_expected,
        "realized_outcome_score": confidence_realized,
        "gap": calibration_gap,
        "bucket": _confidence_bucket(case_confidence),
    }

    recommended_weight_updates = {
        "analyzer_bias": analyzer_bias_updates,
        "regime_bias": {tone: round((score - 0.5) * 0.05, 4)},
        "twin_bias": {
            item["name"]: round((-0.04 if verdict == "negative" else 0.02 if verdict == "positive" else 0.0), 4)
            for item in twin_exposure_breakdown[:4]
        },
    }

    attribution = OutcomeAttribution(
        user_id=case.user_id,
        case_id=case.case_id,
        hypothesis_id=case.primary_hypothesis_id,
        review_window=review.review_window,
        analyzer_breakdown=analyzer_breakdown,
        twin_exposure_breakdown=twin_exposure_breakdown,
        action_effectiveness=action_effectiveness,
        confidence_calibration=confidence_calibration,
        recommended_weight_updates=recommended_weight_updates,
        payload={
            "return_pct": return_pct,
            "regime_state": (review.regime_snapshot or case.regime_snapshot or {}).get("state"),
            "crowding_risk": twin_snapshot.get("crowding_risk"),
        },
    )
    db.add(attribution)
    await db.flush()

    await _update_calibration_profile(
        str(case.user_id),
        db,
        tone=tone,
        verdict=verdict,
        return_pct=return_pct,
        primary_action=case.primary_action or "monitor",
        archetype=case.case_archetype or (hypothesis.archetype if hypothesis else "general"),
        case_confidence=case_confidence,
        analyzer_breakdown=analyzer_breakdown,
        twin_exposure_breakdown=twin_exposure_breakdown,
        recommended_weight_updates=recommended_weight_updates,
    )
    return attribution
