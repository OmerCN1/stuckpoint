"""Compares two runs of the same task: which problems are gone, which are still there.

A problem that does not come up again is not proof of a fix. The persona may simply have gone another
way. So "gone" needs something the tool saw in the later run, and everything else is "unproven".
A persona can have several tries in a run. A problem is still there if any of the later tries met it.
Works on the saved logs. No model is asked.
"""
from stuckpoint.keyboard import NOT_PRESSED, REACHED
from stuckpoint.measure import CONTROLS_SHOWN, MEASURED, look
from stuckpoint.text import fold, page_of

GONE, STILL, NEW, UNPROVEN = "gone", "still", "new", "unproven"
SAME_INPUT = ("url", "task", "sign", "provider", "model", "size")
# About how one persona fared, and not about one spot on the site.
PERSONAL = {"refilled", "loop", "step_limit", "gave_up", "external_link"}
SPOTS = {"repeated_click", "unseen_answer", "out_of_reach", "refilled", "external_link", "page_error"}
OUTCOMES = {
    "completed": "reached the success sign", "claimed_done": "said “done” without the success sign",
    "gave_up": "gave up", "step_limit": "ran out of steps",
}


def same_input(a: dict, b: dict) -> bool:
    return all(a.get(k) == b.get(k) for k in SAME_INPUT)


def comparable(before: dict, after: dict) -> list[tuple[list[dict], list[dict]]]:
    """All tries of each persona that took part in both runs with the same limits."""
    earlier, later = _tries(before), _tries(after)
    return [
        (earlier[who], logs) for who, logs in later.items()
        if who in earlier and _limits(logs[0]) == _limits(earlier[who][0])
    ]


def _tries(run: dict) -> dict[str, list[dict]]:
    found = {}
    for p in run["personas"]:
        if p["steps"]:
            found.setdefault(id_of(p), []).append(p)
    return found


def compare_runs(before: dict, after: dict) -> dict:
    pairs = comparable(before, after)
    old, new = [log for a, _ in pairs for log in a], [log for _, b in pairs for log in b]
    known, found = _problems(old), _problems(new)
    problems = []
    for key, (log, f) in known.items():
        if key in found:
            now_log, now = found[key]
            problems.append(_entry(STILL, now, "", _picture(log, f), _picture(now_log, now), _who(key, new, now_log)))
        else:
            gone, why, picture = _look_again(log, f, [p for p in new if _kit(p) == _kit(log)], old)
            problems.append(_entry(GONE if gone else UNPROVEN, f, why, _picture(log, f), picture, _who(key, old, log)))
    problems += [
        _entry(NEW, f, "", None, _picture(log, f), _who(key, new, log))
        for key, (log, f) in found.items() if key not in known
    ]
    problems += _texts(old, new)
    compared = {id_of(p) for p in new}
    others = {id_of(p): p["persona"] for run in (before, after) for p in run["personas"] if id_of(p) not in compared}
    return {
        "people": [
            {"persona": b[0]["persona"], "persona_id": id_of(b[0]), "before": _ending(a), "after": _ending(b)}
            for a, b in pairs
        ],
        "left_out": list(others.values()),
        "problems": problems,
    }


def _ending(tries: list[dict]) -> dict:
    return {
        "outcome": tries[0]["outcome"], "steps": len(tries[0]["steps"]),
        "tries": len(tries), "completed": _completed(tries),
    }


def _completed(tries: list[dict]) -> int:
    return sum(p["outcome"] == "completed" for p in tries)


# ---- Which problem is the same one


def id_of(log: dict) -> str:
    return log.get("persona_id") or log["persona"].lower()  # older runs only noted the name


def folder_of(log: dict) -> str:
    """Where this try is kept inside its run."""
    return log.get("folder") or id_of(log)


def _kit(log: dict) -> tuple:
    """A site can behave differently in another window or without a mouse."""
    return tuple(log.get("viewport") or ()), log.get("mouse", True)


def _limits(log: dict) -> tuple:
    return *_kit(log), log.get("blur"), log["step_limit"]


def _step(log: dict, f: dict) -> dict:
    return log["steps"][f["step"] - 1]


def _name(step: dict) -> str:
    """What to know a control by. Its place in the page only counts if the name does not single it out."""
    target = (step.get("result") or {}).get("target")
    if not target:
        return ""
    label = fold(target["label"])
    return label if label and not target.get("twins") else f"{label} {target['key']}"


def problem_key(log: dict, f: dict) -> tuple:
    spot = _name(_step(log, f)) if f["kind"] in SPOTS else ""
    if f["kind"] == "page_error":
        return "page_error", _kit(log), page_of(f["url"]), f["errors"][0], spot if f["place"] else ""
    who = id_of(log) if f["kind"] in PERSONAL else ""
    # Running out of steps can happen on any page and is still the same problem.
    page = "" if f["kind"] == "step_limit" else page_of(f["url"])
    return f["kind"], _kit(log), page, spot, who


def _problems(logs: list[dict]) -> dict[tuple, tuple[dict, dict]]:
    """Every problem of the site once, whoever met it first. Opinions and a persona's own slips are none."""
    found = {}
    for log in logs:
        for f in log["findings"]:
            if f["kind"] in ("comment", "hard_to_read") or f["persona_mistake"]:
                continue
            for one in _each_error(f) if f["kind"] == "page_error" else [f]:
                found.setdefault(problem_key(log, one), (log, one))
    return found


def _each_error(f: dict) -> list[dict]:
    when = f"When “{f['place']}” was used" if f["place"] else "On this page"
    # Runs from before the errors were kept apart only have the whole message.
    return [
        {**f, "errors": [text], "message": f"{when}, an error occurred: {text}."} for text in f.get("errors") or ()
    ] or [{**f, "errors": [f["message"]]}]


def _who(key: tuple, logs: list[dict], first: dict) -> list[str]:
    return list(dict.fromkeys(log["persona"] for log in logs if log is first or key in _problems([log])))


# ---- What the later run says about an earlier problem


def _look_again(log: dict, f: dict, later: list[dict], earlier: list[dict]) -> tuple[bool, str, dict | None]:
    if f["kind"] in PERSONAL:
        return _fared_better(log, f, later, earlier)
    gone, why, picture = _evidence(log, f, later)
    other_tries = [p for p in earlier if id_of(p) == id_of(log) and p is not log]
    if gone and any(_evidence(log, f, [p])[0] for p in other_tries):
        return False, why + " But it was also fine in another try of the earlier run, so it may come and go.", picture
    return gone, why, picture


def _evidence(log: dict, f: dict, later: list[dict]) -> tuple[bool, str, dict | None]:
    if f["kind"] == "out_of_reach":
        name = _name(_step(log, f))
        for p, s in _uses(later, f, name, None):
            if s["result"].get("reach") == REACHED:
                return True, "This time the keyboard got to it.", _picture_of(p, s)
        return False, "Nobody tried to get to it with the keyboard this time.", None
    if f["kind"] == "page_error" and not f["place"]:
        return _opened_again(f, later)
    return _used_again(log, f, later)


def _fared_better(log: dict, f: dict, later: list[dict], earlier: list[dict]) -> tuple[bool, str, dict | None]:
    tries, then = ([p for p in logs if id_of(p) == id_of(log)] for logs in (later, earlier))
    if len(tries) > 1 or len(then) > 1:
        return _fared_better_often(log, f, tries, then)
    (now,) = tries
    steps = len(now["steps"])
    how = f"This time {now['persona']} {OUTCOMES.get(now['outcome'], 'stopped')} after {steps} step{'' if steps == 1 else 's'}."
    if now["outcome"] != "completed":
        return False, how, None
    if f["kind"] == "refilled":
        fills = len(_uses([now], f, _name(_step(log, f)), "type"))
        if fills != 1:
            return False, how + (f" The field was filled in {fills} times." if fills else " The field was not used."), None
        how += " The field was filled in once."
    return True, how, _picture_of(now, None)


def _fared_better_often(log: dict, f: dict, now: list[dict], then: list[dict]) -> tuple[bool, str, dict | None]:
    """Luck alone can end well. So no try may fail now, and the problem must have been common before."""
    met = sum(problem_key(log, f) in _problems([p]) for p in then)
    how = f"This came up in {met} of {len(then)} tries before. This time {log['persona']} {OUTCOMES['completed']} in {_completed(now)} of {len(now)}."
    if _completed(now) < len(now):
        return False, how, None
    if f["kind"] == "refilled" and any(len(_uses([p], f, _name(_step(log, f)), "type")) != 1 for p in now):
        return False, how + " But the field was not filled in exactly once each time.", None
    if len(now) < len(then) or 2 * met < len(then):
        return False, how + " That is too few tries to rule out luck.", None
    return True, how, _picture_of(now[0], None)


def _opened_again(f: dict, later: list[dict]) -> tuple[bool, str, dict | None]:
    (text,) = f["errors"]
    if _has_error(text, later):
        return False, "The same error came up in another place.", None
    for p in later:
        for s in p["steps"]:
            if s["result"] and page_of(s["url"]) == page_of(f["url"]):
                return True, "The page was opened again without this error.", _picture_of(p, s)
    return False, "Nobody opened this page this time.", None


def _used_again(log: dict, f: dict, later: list[dict]) -> tuple[bool, str, dict | None]:
    """The same control, used after the same steps on that page: anything else may have hidden the problem."""
    name, kind = _name(_step(log, f)), _step(log, f)["kind"]
    first = next(s for s in log["steps"] if s is _step(log, f) or (
        s["kind"] == kind and page_of(s["url"]) == page_of(f["url"]) and _name(s) == name))
    uses = _uses(later, f, name, kind)
    if not uses:
        return False, "Nobody used this control this time.", None
    if f["kind"] == "page_error":
        (text,) = f["errors"]
        if _has_error(text, later):
            return False, "The same error came up in another place.", None
        better = "the error did not occur"
    else:
        # Once a warning is on the page, pressing again without a change is no sign of a dead control.
        uses = _first_in_each_state(uses, name)
        if any(not s["result"]["changed"] and not s["result"]["blocked_url"] for _, s in uses):
            return False, "It was pressed again and the page did not change, but too few times to count as a finding.", None
        if f["kind"] == "unseen_answer" and any(s["result"].get("unseen") for _, s in uses):
            return False, "The answer was outside the window again, but the persona found the way on.", None
        better = "the page changed" if f["kind"] == "repeated_click" else "the answer was not out of sight"
    before = _done_until(log, first, name)
    for p, s in uses:
        if _done_until(p, s, name) == before:
            return True, f"It was used again after the same steps on this page, and {better}.", _picture_of(p, s, 1)
    return False, f"It was used again and {better}, but the steps before it were different. The problem may still be there the other way.", None


def uses_of_spot(log: dict, f: dict, logs: list[dict]) -> list[tuple[dict, dict]]:
    """The steps in these logs that used the control this finding is about."""
    step = _step(log, f)
    return _uses(logs, f, _name(step), None if f["kind"] == "out_of_reach" else step["kind"])


def _uses(logs: list[dict], f: dict, name: str, kind: str | None) -> list[tuple[dict, dict]]:
    """The steps that used this control. With no kind given, attempts that never got there count too."""
    return [
        (p, s) for p in logs for s in p["steps"]
        if s["result"] and name and _name(s) == name and page_of(s["url"]) == page_of(f["url"])
        and (kind is None or s["kind"] == kind and s["result"].get("reach") not in NOT_PRESSED)
    ]


def _done_until(log: dict, step: dict, name: str) -> set[tuple]:
    """What the persona had filled in and switched on that page before this step."""
    done = set()
    for s in log["steps"][:step["number"] - 1]:
        r = s["result"]
        if not r or page_of(s["url"]) != page_of(step["url"]) or _name(s) == name:
            continue
        if s["kind"] == "type" and r["typed"]:
            done.add(("type", _name(s), fold(r["typed"])))
        elif s["kind"] == "choose" and r["changed"]:
            done.add(("choose", "", fold(s["text"])))
        elif s["kind"] == "click" and r["changed"] and r["target"] and not r["target"]["editable"] and not r["target"]["options"]:
            done.add(("click", _name(s), ""))
    return done


def _first_in_each_state(uses: list[tuple[dict, dict]], name: str) -> list[tuple[dict, dict]]:
    first = {}
    for p, s in uses:
        first.setdefault((folder_of(p), frozenset(_done_until(p, s, name))), (p, s))
    return list(first.values())


def _has_error(text: str, logs: list[dict]) -> bool:
    return any(
        e["text"] == text for p in logs for s in p["steps"] for e in (s["result"] or {}).get("errors") or ()
    )


# ---- Small and pale text: one entry for each outcome, because a site often repeats the same style


def _texts(old: list[dict], new: list[dict]) -> list[dict]:
    entries = []
    for kit in dict.fromkeys(_kit(p) for p in [*old, *new]):
        then, now = ([p for p in logs if _kit(p) == kit] for logs in (old, new))
        was, is_now = _hard(then), _hard(now)
        fine_then, fine_now = _readable(then), _readable(now)
        groups = {STILL: [], GONE: [], UNPROVEN: [], NEW: [k for k in is_now if k not in was]}
        for k in was:
            # A text that was also there in a readable form does not show which of the two was seen now.
            proven = k in fine_now and k not in fine_then
            groups[STILL if k in is_now else GONE if proven else UNPROVEN].append(k)
        for status, keys in groups.items():
            if not keys:
                continue
            source = was if status in (GONE, UNPROVEN) else is_now
            keys.sort(key=lambda k: (source[k][1]["contrast"] or 21, source[k][1]["px"]))
            shown, first = [look(source[k][1]) for k in keys[:CONTROLS_SHOWN]], keys[0]
            more = f" and {len(keys) - CONTROLS_SHOWN} more" if len(keys) > CONTROLS_SHOWN else ""
            f = {"label": MEASURED, "kind": "hard_to_read", "place": "", "fix": "",
                 "url": source[first][2]["url"], "message": f"Text that is hard to read: {', '.join(shown)}{more}."}
            why = {
                GONE: "The tool saw the same words again, now at least 12 px and with enough contrast.",
                UNPROVEN: "These words were not on screen again in a form the tool could judge.",
            }.get(status, "")
            before = _picture_of(was[first][0], was[first][2], spot=_xy(was[first][1])) if first in was else None
            after = None
            if status in (STILL, NEW):
                after = _picture_of(is_now[first][0], is_now[first][2], spot=_xy(is_now[first][1]))
            elif status == GONE:
                p, (number, *spot) = fine_now[first]
                after = _picture_of(p, p["steps"][number - 1], spot=spot)
            logs = then if status in (GONE, UNPROVEN) else now
            entries.append(_entry(status, f, why, before, after, list(dict.fromkeys(
                p["persona"] for p in logs if set(keys) & _hard([p]).keys()))))
    return entries


def _hard(logs: list[dict]) -> dict[tuple, tuple[dict, dict, dict]]:
    found = {}
    for p in logs:
        for s in p["steps"]:
            for t in s.get("hard_to_read") or ():
                found.setdefault((page_of(s["url"]), t["text"]), (p, t, s))
    return found


def _readable(logs: list[dict]) -> dict[tuple, tuple[dict, list[int]]]:
    found = {}
    for p in logs:
        for url, texts in p.get("readable", {}).items():
            for text, where in texts.items():
                if where[0] <= len(p["steps"]):  # a run can be cut off while the model thinks
                    found.setdefault((page_of(url), text), (p, where))
    return found


# ---- What the screen gets


def _xy(t: dict) -> list[int]:
    return [t["x"], t["y"]]


def _picture(log: dict, f: dict) -> dict:
    step = _step(log, f)
    return _picture_of(log, step, spot=[step["x"], step["y"]] if f["kind"] in SPOTS and step["x"] else None)


def _picture_of(log: dict, step: dict | None, later: int = 0, spot: list[int] | None = None) -> dict:
    """The screen at a step, or `later` steps after it. Without a step, the last screen."""
    at = step["number"] - 1 + later if step else len(log["steps"])
    name = log["steps"][at]["screenshot"] if at < len(log["steps"]) else "final.png"
    return {"persona": log["persona"], "persona_id": id_of(log), "folder": folder_of(log),
            "viewport": log.get("viewport"), "screenshot": name, "spot": spot}


def _entry(status: str, f: dict, why: str, before: dict | None, after: dict | None, who: list[str]) -> dict:
    return {"status": status, "label": f["label"], "message": f["message"], "place": f["place"],
            "page": page_of(f["url"]) or "/", "fix": f["fix"], "why": why, "who": who, "before": before, "after": after}
