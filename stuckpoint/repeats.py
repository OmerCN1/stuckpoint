"""Puts several tries of the same persona side by side: how often it got there, and how often it met each problem.

Works on the saved logs. No model is asked.
"""
from stuckpoint.compare import PERSONAL, SPOTS, id_of, problem_key, uses_of_spot
from stuckpoint.keyboard import REACHED
from stuckpoint.measure import MEASURED

CUT_OFF = (None, "stopped", "model_error", "model_stop")  # says nothing about the site, so it is not counted


def repeated(logs: list[dict]) -> dict:
    """`seen` and `of` count finished tries. A finding points at the clearest example among the logs."""
    people, findings = [], []
    for persona_id in dict.fromkeys(map(id_of, logs)):
        tries = [log for log in logs if id_of(log) == persona_id]
        finished = [log for log in tries if log["outcome"] not in CUT_OFF]
        people.append({
            "persona": tries[0]["persona"], "persona_id": persona_id, "finished": len(finished),
            "completed": sum(log["outcome"] == "completed" for log in finished),
        })
        findings += _problems(persona_id, tries, finished)
    return {"people": people, "findings": findings}


def _problems(persona_id: str, tries: list[dict], finished: list[dict]) -> list[dict]:
    groups: dict[tuple, list[tuple[dict, int]]] = {}
    for log in tries:
        for i, f in enumerate(log["findings"]):
            if not f.get("set_aside"):
                groups.setdefault(_key(log, f, i), []).append((log, i))
    entries = []
    for found in groups.values():
        log, i = min(found, key=_clearest)
        met = {one["try"] for one, _ in found}
        seen = [t["try"] for t in finished if t["try"] in met]
        f = log["findings"][i]
        entries.append({
            "persona_id": persona_id, "try": log["try"], "finding": i, "tries": sorted(met),
            "seen": len(seen), "of": len(finished),
            "others": _others(log, f, [t for t in finished if t["try"] not in met]),
            "opinion": f["kind"] == "comment", "mistake": f["persona_mistake"],
        })
    return sorted(entries, key=lambda e: (e["opinion"], e["mistake"], -e["seen"]))


def _key(log: dict, f: dict, index: int) -> tuple:
    if f["kind"] == "comment":  # two opinions are never known to be the same one
        return "comment", log["try"], index
    place = f["place"] if f["kind"] in ("missed_click", "hard_to_read") else ""
    return problem_key(log, f), f["persona_mistake"], place


def _clearest(found: tuple[dict, int]) -> tuple:
    log, i = found
    f = log["findings"][i]
    return log["outcome"] in CUT_OFF, f["label"] != MEASURED, not f["comment"], log["try"]


def _others(log: dict, f: dict, others: list[dict]) -> dict | None:
    """What the same control did in the other tries, which says whether the problem comes and goes.

    `vain` are presses that changed nothing either, but too few for a finding. None if it is not about a control.
    """
    if f["kind"] not in SPOTS - PERSONAL or f["kind"] == "page_error" and not f["place"]:
        return None
    count = {"fine": 0, "vain": 0, "unused": 0}
    for other in others:
        results = [s["result"] for _, s in uses_of_spot(log, f, [other])]
        if f["kind"] == "out_of_reach":
            results = [r for r in results if r.get("reach") == REACHED]
        vain = f["kind"] == "repeated_click" and not any(r["changed"] or r["blocked_url"] for r in results)
        count["unused" if not results else "vain" if vain else "fine"] += 1
    return count
