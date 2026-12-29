"""Runs one session per cell with Gemini 3.5 Flash-Lite: 44 in all.

uv run python -m benchmark.gemini          shows the plan and sends nothing
uv run python -m benchmark.gemini --start  runs it; start it again to carry on, also on another day

Earlier versions of the tool: 12 on three sites are in results-gemini.json, 36 on nine sites in
results-gemini-2.json. One session per cell is few.
"""
import argparse
import json

from benchmark.run import DONE, ROOT, jobs, run_all
from stuckpoint.config import BASE_URLS, GEMINI, ConfigError, Settings, read_gemini_key
from stuckpoint.model import ModelClient
from stuckpoint.usage import Usage

MODEL = "gemini-3.5-flash-lite"
FOLDER = ROOT / "runs-benchmark" / "gemini-3.5-flash-lite-round-3"


def plan(folder=FOLDER, usage=None) -> dict:
    """What is left to do. The comment after each session is one more request."""
    left = [j for j in jobs(1) if not (folder / f"{j[0].name}-{j[1]}-{j[2].name.lower()}-{j[3]}" / DONE).exists()]
    local = json.loads((ROOT / "benchmark" / "results.json").read_text())["runs"]
    usual = {}
    for r in local:
        usual.setdefault((r["site"], r["version"], r["persona"]), []).append(r["steps"] + 1)
    every = [n for v in usual.values() for n in v]  # a guess for the sites that were never run
    likely = sum(sum(v) / len(v) for v in (usual.get((s.name, ver, p.name.lower()), every) for s, ver, p, _ in left))
    preset = GEMINI[MODEL]
    most = sum(p.step_limit + 1 for _, _, p, _ in left)
    return {
        "left": len(left), "likely_requests": round(likely), "most_requests": most,
        "left_today": max(0, preset.per_day - (usage or Usage(ROOT / "model-usage.local.json")).used(MODEL)),
        "least_minutes": round(likely / preset.per_minute),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", action="store_true", help="send the requests")
    args = parser.parse_args()
    p = plan()
    print(f"{p['left']} of {len(jobs(1))} sessions left. About {p['likely_requests']} requests, {p['most_requests']} at most. "
          f"Roughly {p['left_today']} left today. At least {p['least_minutes']} minutes.")
    if not args.start:
        print("Nothing was sent. Add --start to run it.")
        return
    try:
        key = read_gemini_key(ROOT / "gemini-key.txt")
    except ConfigError as e:
        raise SystemExit(str(e)) from None
    usage = Usage(ROOT / "model-usage.local.json")
    run_all(FOLDER, ModelClient(Settings("gemini", MODEL, BASE_URLS["gemini"], key), usage=usage), jobs(1))
    print("ALL DONE")


if __name__ == "__main__":
    main()
