# Stuckpoint

[![Tests](https://github.com/OmerCN1/stuckpoint/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/OmerCN1/stuckpoint/actions/workflows/tests.yml)

Stuckpoint lets synthetic personas try one task on your website in a real browser, and shows where they got stuck. You run it on your own computer before you publish. With the default local model it is free, and screenshots never leave your machine.

![Stuckpoint replaying a run in which two personas press “Book table” again and again, because the answer appears outside the window](docs/images/demo.gif)

*A replay of recorded answers from one run with `gemini-3.5-flash-lite` on one of our own practice sites, at 3× speed. The run was made for these pictures and is not a measurement.*

A vision model looks at screenshots and decides what to do. It does not decide whether things went well: in early trials it claimed success in nearly every run, including the ones that had failed. So Stuckpoint measures what it can by itself, and keeps the model's opinion separate.

## What you get

You enter an address, a task and a **success sign**: text or an address that appears only when the task is done. The personas then try it one after another while you watch. The report replays the runs side by side and lists the findings.

![The report: two runs side by side, and two findings about an answer that appeared outside the window after “Book table” was pressed](docs/images/report.png)

*The same recorded run. The table had just been taken, but the message was out of sight. The red bars grow while a persona keeps pressing without any change.*

Each finding carries a label:

| Label | Meaning |
| --- | --- |
| Measured | The tool saw it: a control pressed three times with no change, one field filled in three times, an answer that appeared outside the window before the persona pressed again or stopped, going round in circles, running out of steps. Also what is wrong with the pages it saw: script and server errors, text that is small or pale |
| Unclear | Something was dead, but it is not clear that the persona meant to press it. Or the persona gave up and the tool does not know why; it then names a few controls that were on screen and never tried |
| Persona's mistake | The persona named one control and pressed somewhere else, or stopped too early |
| Model's comment | Only the model says so, and it is often wrong. If it only calls the text small or pale, and the tool measured every page and found no such text, it is not counted as a finding: the report shows it apart, under “Not counted as findings” |

### Before and after a fix

Repair your site and press **Run again**. The new report then starts with what changed since the earlier run, and you can choose which run to compare with:

| Group | Meaning |
| --- | --- |
| Gone | The tool looked at the same spot again and it was fine. A control was used again after the same steps on that page and responded, or the same words were on screen and are now readable. For problems of one persona, such as running out of steps: that persona reached the success sign this time |
| Still there | The same problem came up again |
| New in this run | Either it is new, or nobody came across it before |
| Not seen again, but not proven | It did not come up, and nothing shows that it is fixed. The persona may have gone another way |

The last group exists because a persona rarely does the same thing twice. In our practice shop, a persona that ticks the box first never meets the broken button, so finishing the task says nothing about it.

Only runs with the same address, task, success sign, model and screen are compared, and only personas with the same limits. The model's comments and the personas' own mistakes are left out.

### Send the report to someone

Press **Download report** to get the report as one HTML file, comparison included. It opens in any browser, without Stuckpoint and without the internet, and the runs can still be replayed step by step. Nothing is uploaded: you decide who gets the file.

It holds every screenshot of the run, the site's address and what the personas typed. Look through it before you send it.

## Personas

What makes a persona different is a limit that the tool enforces, not the description:

| Persona | Enforced limit |
| --- | --- |
| Nermin, 68, low vision | The model gets blurred screenshots |
| Mert, a student in a hurry | 10 steps instead of 20 |
| Elif, on her phone | Phone-sized screen (**not tried with a real model yet**) |
| Deniz, cannot use a mouse | Real key presses only, the pointer never moves (**not tried with a real model yet**) |

You can add your own with a blur level, a step limit, a screen size, and with or without a mouse. They are kept in a local file that Git ignores.

![Making a persona, with a live preview of the blur](docs/images/personas.png)

**Deniz finds what the keyboard cannot reach.** The model still names a place on the screenshot, because counting presses of Tab on a picture is beyond it. The tool then presses Tab, and the arrow keys inside groups such as tabs and menus, until the focus is on that control, and uses Enter or Space. If Tab has gone all the way round without stopping there, the control was never pressed, and the report says so with the number of presses. It is "Measured" if the page marks the thing as a control, and "Unclear" if it only looks like one. A focus that is hard to see, and keys that a site invents for itself, are not checked.

## How it works

1. **Look.** Playwright opens the site and takes a screenshot. Low-vision personas get it blurred.
2. **Ask.** The model answers with one action (click, type, scroll, and so on) and a short thought.
3. **Act.** The tool performs it. Personal fields only ever receive the persona's made-up details, whatever the model asked for. The persona cannot leave your site.
4. **Measure.** The tool compares the page before and after, ignoring parts that move by themselves. It compares what the persona said it would press with what was really under the pointer, and looks for the success sign. It also checks every page the persona sees for text under 12 px or below the WCAG AA contrast, and for errors in the page.

The server listens on `127.0.0.1` only. The code is Python with FastAPI and Playwright, and plain HTML and JavaScript for the screen.

## Run it

You need [uv](https://docs.astral.sh/uv/) and [Ollama](https://ollama.com).

```bash
uv run playwright install chromium
```

```bash
ollama pull qwen3-vl:8b-instruct
```

```bash
uv run stuckpoint
```

The screen opens at `http://127.0.0.1:8765`. The model is about 6 GB. On the Mac used for development a step took about 11 seconds, so a run with two personas takes up to about 6 minutes.

Use it only on your own sites, or on sites you have permission to test.

### Gemini instead of a local model

Copy `gemini-key.example.txt` to `gemini-key.txt` and paste your [key](https://aistudio.google.com/apikey) after `GEMINI_API_KEY=`. Git ignores that file. Then choose Gemini 3.5 Flash-Lite or 3.8 Flash on the start page and press *Test the connection*, which sends one small request.

Screenshots then go to Google, and on the free tier Google may use them to improve its products. Use made-up data, and only sites whose pictures you may share. The tool spaces out its requests and counts them, but Google does not guarantee its limits. A run that hits the daily limit ends as unfinished, which is never counted against the site or the persona.

For another model or OpenAI, copy `stuckpoint.example.toml` to `stuckpoint.local.toml` and edit it.

## How accurate is it?

**All numbers below were measured with the Turkish version.** The practice sites, the prompts and the reports were in Turkish then and were translated on 29 December 2026. The English version has not been measured, so the texts in the results files are in Turkish. The recording and the report pictured above come from one demonstration run of the English version, made on 29 December 2026 on the faulty restaurant site. It is not part of any number here.

We built nine small sites, each in a faulty version with one planted defect and a clean version. Two personas tried each version once: 36 runs with `gemini-3.5-flash-lite` on 29 December 2026, commit `ddfba94`. The [scoring rules](benchmark/RULES.md) were committed before the runs. Every text and score is in [results-gemini-2.json](benchmark/results-gemini-2.json).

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

### Added since, and not measured with a model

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

### Earlier rounds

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
| Texts and scores | [results.json](benchmark/results.json) | [results-gemini.json](benchmark/results-gemini.json) |

Three of the six measured hits in the local round, and the only one in the Gemini round, follow from the same 10-step setup.

## What two real sites taught us

We also tried it on local copies of two real websites, six runs each. It found **no problem that was clearly worth fixing**, and most of what it reported was the tool's own fault:

- On the first site no run finished. The task was unnatural for that site, the window was narrower than a laptop so the menu was hidden, and the tool counted a correct link to another site as a failure.
- On the second, with a natural task and those faults fixed, five of six runs finished. Three of the four measured findings were false alarms: the model named the right menu item but pointed far below it.

The recordings suggest where that fault comes from. The menu items were at height 42 of 1000, and the model wrote values from 370 to 465 in 22 of 29 tries, with the horizontal position right each time. The same arithmetic handles both directions, so the tool's scaling is not the cause. Of 984 recorded heights only 8 had two digits: the model seems to prefer three-digit numbers. That is an explanation that fits, not a proof.

It also led to the comparison between what a persona names and what it hits. Replaying the old recordings under the new rule, without a model, turned those three false alarms into persona's mistakes and kept all three findings about the dead shop button. This is a replay of old recordings, not a new measurement.

## Not tested yet

- The accuracy of the current version, which is the first in English, including the two newest rules and the two newest sites, and more than one run per cell with Gemini
- The comparison of two runs with a real model. In the tests it is tried with recorded answers and made-up steps
- The check for page errors in a run with a real model that meets one: in the benchmark nobody pressed the failing button
- The checks for page errors and hard-to-read text on a real website. Text over pictures and inside frames is not checked
- Elif, the phone persona, Deniz, the persona without a mouse, and personas you make yourself. In the tests the keyboard gets through the clean version of nine practice sites, but there the steps are written by us and not chosen by a model
- Gemini 3.8 Flash and OpenAI: the connections are written, but have never run with a real key
- Drop-down lists with a real model
- Sites that need a login, which are not supported

Synthetic personas do not replace real people. Treat a finding as a reason to look, and "nothing found" as no proof that all is well.

## Development

```bash
uv run pytest
```

The tests use recorded model answers and need no model. GitHub runs them for every pull request and every change to `main`. Some test pages and recordings are in Turkish on purpose: the recordings are real, and sites in other languages have to work too. To run the benchmark on all 11 sites (132 runs, about four hours with the local model; it resumes if interrupted):

```bash
uv run python -m benchmark.run
```

## Related work

The idea is not new. [UXAgent](https://arxiv.org/abs/2504.09407) and ux-validate also let simulated users try websites. Stuckpoint concentrates on separating what the tool measured from what the model says, and on publishing its own accuracy.

## License

[MIT](LICENSE)
