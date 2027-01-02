# How accurate is Stuckpoint?

Every number behind the short version in the [README](../README.md#how-accurate-is-it), including the bad ones, and what has not been tested.

- [The 36 runs of 29 December 2026](#the-36-runs-of-29-december-2026)
- [Added since, and not measured with a model](#added-since-and-not-measured-with-a-model)
- [Earlier rounds](#earlier-rounds)
- [What two real sites taught us](#what-two-real-sites-taught-us)
- [Not tested yet](#not-tested-yet)

**All numbers below were measured with the Turkish version.** The practice sites, the prompts and the reports were in Turkish then and were translated on 29 December 2026. The English version has not been measured, so the texts in the results files are in Turkish. The recording and the report pictured in the README, and the sample report it links to, come from one demonstration run of the English version, made on 29 December 2026 on the faulty restaurant site. It is not part of any number here.

## The 36 runs of 29 December 2026

We built nine small sites, each in a faulty version with one planted defect and a clean version. Two personas tried each version once: 36 runs with `gemini-3.5-flash-lite` on 29 December 2026, commit `ddfba94`. The [scoring rules](../benchmark/RULES.md) were committed before the runs. Every text and score is in [results-gemini-2.json](../benchmark/results-gemini-2.json).

Three of the sites (museum, restaurant, parking) were held out: nobody looked at findings on them while the measuring rules were written.

| | All 9 sites | The 3 held-out sites |
| --- | --- | --- |
| Finished the task, clean sites | 18 of 18 | 6 of 6 |
| Finished the task, faulty sites | 8 of 18 | 0 of 6 |
| Stuck findings that hit the defect | 2 of 18 | 1 of 6 |
| Stuck findings, false alarms | 0 of 18 | 0 of 6 |
| Page checks that hit the defect | 6 of 18 | 2 of 6 |
| Page checks, false alarms | 0 of 18 | 0 of 6 |
| Model's comments that hit the defect | 8 of 18 | 3 of 6 |
| Model's comments, false alarms | 7 of 18 | 2 of 6 |
| Clicks and typing that landed on nothing | 1 of 167 | 0 of 45 |

Hits are counted on faulty runs, false alarms on clean runs. At least one of the three kinds hit the defect in 11 of 18 faulty runs, and in 4 of 6 on the held-out sites. Another 3 stuck findings showed only a consequence of the defect, and 1 was unclear. On clean sites 5 comments were unclear: they named something that is really there but that we had not planted.

**Stuck findings and page checks are counted apart** because they answer different questions. A stuck finding needs a persona who gets stuck. A page check is true of the page whether or not anyone struggles, so a tool without personas could find it too.

What found each planted defect, out of 2 runs each:

- **Shop**, the order button silently does nothing: **not found**. Both personas ticked the box first, so they never met it.
- **Event**, a needed code is small and pale: page check 2, comment 1.
- **Appointment**, a needlessly long path: stuck finding 1, comment 1.
- **Library**, a wrong date only gets "invalid value": comment 2. One stuck finding said that the field was filled in 7 times, which we scored as unclear.
- **Return**, the confirm button is pale on white: page check 2, comment 1. Nobody got stuck on it.
- **Course**, a button fails because a file is missing: **not found**. Both personas took the direct link to the form and never pressed the button.
- **Museum** (held out), tickets are hidden under "Corporate" in the menu: comment 1. Both personas gave up after 3 steps, and the tool measured nothing.
- **Restaurant** (held out), the warning appears out of sight: stuck finding 1, comment 1.
- **Parking** (held out), the rule for the plate is tiny and pale: page check 2, comment 1.

What limits these numbers:

- **It rarely measures that someone is stuck.** Only 2 of 18, and the appointment hit follows from the setup: Mert's 10 steps cannot cover a 13-step path.
- **All 6 page-check hits are tiny or pale text,** on three sites. Any static checker could find those.
- **A defect that a persona does not run into stays invisible,** as in the shop and the course.
- **It blamed a persona for the site's defect.** In the restaurant Mert did not see the warning and thought the table was booked. The tool said this was possibly the persona's own mistake.
- **The model's comments are weak evidence.** All 7 false alarms came from Nermin's runs. In 5 of them the report added that no hard-to-read text was measured. The model also sees the tool's stuck findings when it writes a comment, so its hits are not independent.
- **One run per cell is very few,** and nobody compared the results with real users.
- **The same project made the sites, the rules and the scores.** Holding out three sites is not real blinding. Their results have now been looked at, so they no longer count as held out for any later rule.

## Added since, and not measured with a model

Two rules were written **after seeing the restaurant and museum results above**, to answer them:

- An answer that appears only outside the window is a measured finding, if the persona then presses the same control again or stops.
- Giving up is reported as unclear, unless a stuck finding on that page already explains it. It counts neither as a hit nor as a false alarm.

We replayed the recorded actions of the 36 runs through the new version, without a model. Both restaurant runs now get the out-of-sight finding, and Mert is no longer blamed. Both museum runs, and one library run, now say that the persona gave up. None of the 18 clean runs got a new finding. This only shows that the rules do what they were written for, on the runs they were written from. The demonstration run in the pictures shows the first rule with a real model, but on the same restaurant site, so it is no independent test either. The table above still belongs to commit `ddfba94`.

The benchmark now has 11 sites. The two new ones, a bike repair shop and a gym, were made before the rules and are held out. No model has tried them.

**Comments that the measurement contradicts** are no longer findings. This rule too was written **after seeing the results above**, to answer Nermin's false alarms. A comment is set aside only if small or pale text is all it complains about, and the tool could judge all text on every page of the run, the last one included. If any text is over a picture, faded or inside a frame, or if the comment also says that something could not be found or did not respond, it stays a finding.

We replayed Nermin's 18 recorded runs through this rule, without a model. The rule reads English and the recorded comments are Turkish, so we translated the comments for this check:

| Nermin's comments in the 36 runs | As published | With this rule |
| --- | --- | --- |
| False alarms, 9 clean runs | 7 | 3 |
| Hits, 9 faulty runs | 5 | 5 |

Of the 3 that remain, one also says that a time was taken, one is about finding fields rather than text, and one uses words that the rule does not know. On the faulty sites 2 more comments were set aside, neither of them a hit. This shows what the rule does to the runs it was written from; how often it is right on new runs is not known. **The table of the 36 runs above is unchanged** and still counts these comments the old way.

## Earlier rounds

**These numbers belong to earlier versions of the tool**, on the first three sites only (shop, event, appointment). They cannot be compared directly with the round above, or with each other: the tool changed, the window was smaller in the local round, and the number of runs differs.

| | Local `qwen3-vl:8b-instruct` | Gemini 3.5 Flash-Lite |
| --- | --- | --- |
| Date and commit | 24 December 2026, `828a4da` | 25 December 2026, `fda4c44` |
| Runs | 36, three per cell | 12, one per cell |
| Finished, clean sites | 15 of 18 | 6 of 6 |
| Finished, faulty sites | 9 of 18 | 4 of 6 |
| Measured findings that hit the defect | 6 of 18 | 1 of 6 |
| Measured false alarms | 0 of 18 | 0 of 6 |
| Comments that hit the defect | 4 of 18 | 2 of 6 |
| Comments with a false alarm | 6 of 18 | 3 of 6 |
| Clicks and typing that landed on nothing | 17 of 319 | 0 of 78 |
| Texts and scores | [results.json](../benchmark/results.json) | [results-gemini.json](../benchmark/results-gemini.json) |

Three of the six measured hits in the local round, and the only one in the Gemini round, follow from the same 10-step setup.

## What two real sites taught us

We also tried it on local copies of two real websites, six runs each, with the local model on 24 December 2026. It found **no problem that was clearly worth fixing**, and most of what it reported was the tool's own fault:

- On the first site no run finished. The task was unnatural for that site, the window was narrower than a laptop so the menu was hidden, and the tool counted a correct link to another site as a failure.
- On the second, with a natural task and those faults fixed, five of six runs finished. Three of the four measured findings were false alarms: the model named the right menu item but pointed far below it.

The recordings suggest where that fault comes from. The menu items were at height 42 of 1000, and the model wrote values from 370 to 465 in 22 of 29 tries, with the horizontal position right each time. The same arithmetic handles both directions, so the tool's scaling is not the cause. Of 984 recorded heights only 8 had two digits: the model seems to prefer three-digit numbers. That is an explanation that fits, not a proof.

It also led to the comparison between what a persona names and what it hits. Replaying the old recordings under the new rule, without a model, turned those three false alarms into persona's mistakes and kept all three findings about the dead shop button. This is a replay of old recordings, not a new measurement.

**The second site once more, with Gemini.** On 29 December 2026 we repeated that task with the English version and `gemini-3.5-flash-lite`: Nermin and Mert, three runs each. All six finished, in 3 steps each, and the tool reported nothing measured. Nermin's three comments all called the text small and pale, and all three were false alarms: the smallest text was 14 px and the contrast was fine. The rule about contradicted comments was added after this. The site, the model and the tool had all changed since the first try, so the two tries cannot be compared.

## Not tested yet

- The accuracy of the current version, which is the first in English, including the two newest rules and the two newest sites, and more than one run per cell with Gemini
- The comparison of two runs with a real model. In the tests it is tried with recorded answers and made-up steps
- The check for page errors in a run with a real model that meets one: in the benchmark nobody pressed the failing button
- The checks for page errors and hard-to-read text on a real website that has such a problem. On the one real site tried since they were added, they found nothing. Text over pictures and inside frames is not checked
- Any comparison with real people
- Elif, the phone persona, Deniz, the persona without a mouse, and personas you make yourself. In the tests the keyboard gets through the clean version of nine practice sites, but there the steps are written by us and not chosen by a model
- Gemini 3.8 Flash, OpenAI, Claude, OpenRouter and other addresses: the connections are written, but have never run with a real key
- Drop-down lists with a real model
- Sites that need a login, which are not supported
