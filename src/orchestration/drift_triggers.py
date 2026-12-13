"""Monitoring and continual-learning triggers.

The drift monitor (drift_monitor.py) already compares two feature releases
record by record. This module puts it to work, along with checks for the
kinds of drift the brief names:

* feature release drift: compare_releases() between two pipeline runs
* evolving JDs: the latest approved JD for a target role is newer than the
  version a plan was built on
* changing promotion bars: target levels moved for a promotion journey
* new tech stacks / PoCs: PoC briefs, KT notes or new JDs mention tools that
  aren't in the skills taxonomy or the course catalogue
* recurring schedule slippage: replans that push completion out, or leave
  learning unallocated
* stale evidence: competency evidence older than the freshness half-life

All of these are plain functions over data the pipeline already produced,
and none of them changes a plan. A trigger names an owner and an action;
people decide whether to publish a new release and replan. Thresholds live
in config/drift_triggers.yaml.
"""
import json
import re
from pathlib import Path

import yaml

from src.features.publication import registry
from src.orchestration.drift_monitor import compare_releases

PROJECT_ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = PROJECT_ROOT / "config" / "drift_triggers.yaml"


def load_config(path=CONFIG_PATH):
    return yaml.safe_load(Path(path).read_text(encoding="utf-8"))


def trigger(kind, subject, detail, section, severity="review", affected=()):
    return {
        "type": kind,
        "subject": subject,
        "detail": detail,
        "severity": severity,
        "affected_journeys": sorted(set(affected)),
        "owner": section["owner"],
        "action": section["action"],
    }


# Feature releases -----------------------------------------------------------

def load_release(directory):
    directory = Path(directory)
    return {
        name: json.loads((directory / f"{name}.json").read_text(encoding="utf-8"))
        for name in registry()
    }


def release_triggers(baseline_dir, candidate_dir, config):
    report = compare_releases(load_release(baseline_dir), load_release(candidate_dir))
    section = config["feature_release"]
    population = max(report["baseline_records"], report["candidate_records"], 1)
    pct = round(100 * report["affected_records"] / population, 2)
    triggers = []
    if report["drift_detected"]:
        triggers.append(trigger(
            "FEATURE_RELEASE_DRIFT",
            ", ".join(report["drifted_families"]),
            f"{report['affected_records']} of {population} records changed ({pct}%)",
            section,
            "alert" if pct > section["max_affected_record_pct"] else "review",
        ))
    return report, triggers


# JDs, promotion bars and new skills ----------------------------------------

def _version_key(version):
    return tuple(int(part) for part in re.findall(r"\d+", str(version)))


def latest_approved(jds, as_of):
    latest = {}
    for jd in jds:
        if jd.get("status") != "APPROVED" or str(jd.get("effective_from")) > as_of:
            continue
        current = latest.get(jd["role_id"])
        if current is None or _version_key(jd["jd_version"]) > _version_key(current["jd_version"]):
            latest[jd["role_id"]] = jd
    return latest


def jd_triggers(journeys, jds, skills, as_of, config):
    """journeys: journey_contexts rows the stored plans were built on."""
    pinned = {(jd["role_id"], str(jd["jd_version"])): jd for jd in jds}
    latest = latest_approved(jds, as_of)
    known_skills = {s["skill_id"] for s in skills}
    triggers = []

    for journey in journeys:
        role = journey["target_role_id"]
        used = str(journey["target_jd_version"])
        newest = latest.get(role)
        if newest is None or str(newest["jd_version"]) == used:
            continue
        jid = journey["journey_id"]
        triggers.append(trigger(
            "JD_EVOLVED", f"{role} {used} -> {newest['jd_version']}",
            f"{jid} was planned on JD {used}; {newest['jd_version']} is approved "
            f"from {newest['effective_from']}",
            config["jd_change"], affected=[jid],
        ))

        before = {r["skill_id"]: r["target_level"]
                  for r in (pinned.get((role, used)) or {}).get("requirements", [])}
        after = {r["skill_id"]: r["target_level"] for r in newest.get("requirements", [])}

        if journey.get("journey_type") == "PROMOTION":
            moved = [f"{sid} {before.get(sid, 0)}->{level}"
                     for sid, level in sorted(after.items()) if before.get(sid, 0) != level]
            if moved:
                triggers.append(trigger(
                    "PROMOTION_BAR_CHANGED", role, "; ".join(moved),
                    config["promotion_bar"], affected=[jid],
                ))

        unknown = sorted(set(after) - known_skills)
        if unknown:
            names = [r.get("skill_name", r["skill_id"]) for r in newest["requirements"]
                     if r["skill_id"] in unknown]
            triggers.append(trigger(
                "NEW_TECH_STACK", ", ".join(names),
                f"JD {role} {newest['jd_version']} requires skills missing from the taxonomy",
                config["new_tech_stack"], "alert", affected=[jid],
            ))
    return triggers


def new_tech_triggers(documents, skills, modules, journeys_by_employee, config):
    """Scan sanitized PoC briefs, KT notes and Week-1 notes for unknown tools."""
    section = config["new_tech_stack"]
    vocabulary = " ".join(
        [s["skill_name"] for s in skills] + [m.get("module_name", "") for m in modules]
    ).lower()
    hits = {}
    for doc in documents:
        if doc.get("source_type") not in {"POC_BRIEF", "KT_DOCUMENT", "WEEK1_NOTES"}:
            continue
        text = (doc.get("text") or "").lower()
        for term in section["watchlist"]:
            count = len(re.findall(r"\b" + re.escape(term) + r"\b", text))
            if count:
                entry = hits.setdefault(term, {"count": 0, "docs": set(), "employees": set()})
                entry["count"] += count
                entry["docs"].add(doc["source_id"])
                entry["employees"].add(doc.get("employee_id"))

    triggers = []
    for term, entry in sorted(hits.items()):
        known = re.search(r"\b" + re.escape(term) + r"\b", vocabulary)
        if known or entry["count"] < section["min_mentions"]:
            continue
        affected = [j for e in entry["employees"] for j in journeys_by_employee.get(e, [])]
        triggers.append(trigger(
            "NEW_TECH_STACK", term,
            f"mentioned {entry['count']}x in {', '.join(sorted(entry['docs']))}; "
            "no taxonomy skill or catalogue module covers it",
            section, affected=affected,
        ))
    return triggers


# Schedule slippage ----------------------------------------------------------

def slippage_triggers(impacts, config):
    """impacts: replanning impact summaries (one per replanned journey)."""
    section = config["schedule_slippage"]
    slipped, events_per_employee = [], {}
    for impact in impacts:
        delay = (impact.get("completion_anchor_change") or {}).get("delta_days")
        short = impact.get("after_unallocated_hours") or 0
        if (delay is not None and delay >= section["slip_days"]) or short > 0:
            slipped.append(impact["journey_id"])
        events_per_employee.setdefault(impact["employee_id"], set()).update(
            impact.get("event_ids") or [])

    triggers = []
    rate = len(slipped) / len(impacts) if impacts else 0.0
    if impacts and rate >= section["portfolio_rate_alert"]:
        triggers.append(trigger(
            "SCHEDULE_SLIPPAGE", "portfolio",
            f"{len(slipped)} of {len(impacts)} replanned journeys slipped "
            f">= {section['slip_days']} days or were left short",
            section, "alert", affected=slipped,
        ))
    for employee, events in sorted(events_per_employee.items()):
        if len(events) >= section["recurring_events"]:
            affected = [i["journey_id"] for i in impacts if i["employee_id"] == employee]
            triggers.append(trigger(
                "RECURRING_SLIPPAGE", employee,
                f"{len(events)} capacity events in the current horizon",
                section, affected=affected,
            ))
    return {"slipped_journeys": slipped, "slip_rate": round(rate, 3)}, triggers


# Evidence freshness ---------------------------------------------------------

def freshness_triggers(competency_rows, config):
    section = config["evidence_freshness"]
    observed = [r for r in competency_rows if r.get("freshness") is not None]
    stale = [r for r in observed if r["freshness"] < section["min_freshness"]]
    share = len(stale) / len(observed) if observed else 0.0
    triggers = []
    if observed and share > section["max_stale_share"]:
        triggers.append(trigger(
            "STALE_EVIDENCE", f"{len(stale)} of {len(observed)} skill observations",
            f"{share:.0%} of evidence is older than the freshness half-life",
            section,
        ))
    return {"observed": len(observed), "stale": len(stale), "stale_share": round(share, 3)}, triggers
