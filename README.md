# Stuckpoint

Stuckpoint lets synthetic personas try one task on your website in a real browser, and shows where they got stuck. You run it on your own computer before you publish. With the default local model it is free, and screenshots never leave your machine.

![Stuckpoint replaying a run in which a persona presses a dead button again and again](docs/images/demo.gif)

*A replay of recorded model answers on one of our own practice sites, at 3× speed. The interface is in Turkish.*

A vision model looks at screenshots and decides what to do. It does not decide whether things went well: in early trials it claimed success in nearly every run, including the ones that had failed. So Stuckpoint measures what it can by itself, and keeps the model's opinion separate.

## What you get

You enter an address, a task and a **success sign**: text or an address that appears only when the task is done. The personas then try it one after another while you watch. The report replays the runs side by side and lists the findings.

![The report: two runs side by side, and a finding about a button that was pressed 11 times without effect](docs/images/report.png)

*The same recorded run. The red bars grow while a persona keeps pressing the same dead spot.*

Each finding carries a label (shown in Turkish on the screen):

| Label | Meaning |
| --- | --- |
| Measured (*Ölçüldü*) | The tool saw it: a control pressed three times with no change, one field filled in three times, going round in circles, running out of steps. Also what is wrong with the pages it saw: script and server errors, text that is small or pale |
| Unclear (*Belirsiz*) | Something was dead, but it is not clear that the persona meant to press it |
| Persona's mistake (*Kişinin hatası*) | The persona named one control and pressed somewhere else, or stopped too early |
| Model's comment (*Modelin yorumu*) | Only the model says so, and it is often wrong. If it complains about hard-to-read text and the tool measured none, the report says so |

## Personas

What makes a persona different is a limit that the tool enforces, not the description:

| Persona | Enforced limit |
| --- | --- |
| Nermin, 68, low vision | The model gets blurred screenshots |
| Mert, a student in a hurry | 10 steps instead of 20 |
| Elif, on her phone | Phone-sized screen (**not tried with a real model yet**) |

You can add your own with a blur level, a step limit and a screen size. They are kept in a local file that Git ignores.

![Making a persona, with a live preview of the blur](docs/images/personas.png)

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

Copy `gemini-key.example.txt` to `gemini-key.txt` and paste your [key](https://aistudio.google.com/apikey) after `GEMINI_API_KEY=`. Git ignores that file. Then choose Gemini 3.5 Flash-Lite or 3.8 Flash on the start page and press *Bağlantıyı dene*, which sends one small request.

Screenshots then go to Google, and on the free tier Google may use them to improve its products. Use made-up data, and only sites whose pictures you may share. The tool spaces out its requests and counts them, but Google does not guarantee its limits. A run that hits the daily limit ends as unfinished, which is never counted against the site or the persona.

For another model or OpenAI, copy `stuckpoint.example.toml` to `stuckpoint.local.toml` and edit it.

## How accurate is it?

> These numbers belong to an **earlier version** (commit `828a4da`). Several things have changed since, and the current version has not been measured again. Six more sites are ready for the next round, three of them [held out](benchmark/RULES.md) while the new rules were written.

We built three small sites, each in a faulty version with one planted defect and a clean version. Two personas tried each version three times: 36 runs with `qwen3-vl:8b-instruct`, 63 minutes, on 24 December 2026. The [scoring rules](benchmark/RULES.md) (in Turkish) were committed before the first counted run. Every text and score is in [results.json](benchmark/results.json).

| | Measured findings | Model's comments |
| --- | --- | --- |
| Pointed at the planted defect (18 faulty runs) | 6 | 4, and 2 unclear |
| False alarms (18 clean runs) | 0 | 6, and 1 unclear |

Per defect, out of 3 runs each:

| Planted defect | Persona | Finished the task | Measured hits | Comment hits |
| --- | --- | --- | --- | --- |
| Shop: the order button silently does nothing | Nermin | 2 | 3 | 2 |
| | Mert | 3 | 0 | 0 |
| Event: a needed code is small and pale | Nermin | 0 | 0 | 2 |
| | Mert | 3 | 0 | 0 |
| Appointment: a needlessly long path | Nermin | 1 | 0 | 0 |
| | Mert | 0 | 3 | 0 |

- **It misses more than it finds.** Measured findings pointed at the defect in a third of the faulty runs. Three of those six hits follow from the setup: Mert's 10 steps cannot cover a 13-step path.
- **A defect that a persona does not run into stays invisible.** Mert ticked the box before pressing the order button, so the silent button never showed.
- **Pale text did stop the low-vision persona:** 0 of 3 sign-ups with the pale code, 3 of 3 with the readable one. We could not show that the long path was harder for Mert in particular.
- **The model's comments are weak evidence.** All six false alarms came from Nermin's runs on clean sites. The model also sees the tool's measurements when it writes a comment, so its hits are not independent.

Three sites and three runs per cell are few. The same project made the sites, the tool and the scores, and nobody compared the results with real users.

### A first look at Gemini 3.5 Flash-Lite

One run per cell on the same sites and rules, 12 in all, on 25 December 2026 with commit `fda4c44`. The texts and scores are in [results-gemini.json](benchmark/results-gemini.json). **This is not a clean comparison:** the local runs used an earlier version of the tool and a smaller window, and one run per cell is very few.

| | Gemini 3.5 Flash-Lite | Local `qwen3-vl:8b-instruct` |
| --- | --- | --- |
| Finished, clean sites | 6 of 6 | 15 of 18 |
| Finished, faulty sites | 4 of 6 | 9 of 18 |
| Measured findings that hit the defect | 1 of 6 | 6 of 18 |
| Measured false alarms | 0 of 6 | 0 of 18 |
| Comments that hit the defect | 2 of 6 | 4 of 18 |
| Comments with a false alarm | 3 of 6 | 6 of 18 |
| Clicks and typing that landed on nothing | 0 of 78 | 17 of 319 |
| Median time for the model's answer | 3.8 s | 8.2 s |

- **It uses websites better,** which also means it is stopped by fewer defects. Both personas ticked the box before pressing the silent order button, so that defect went unseen.
- **Two comments named the defect clearly:** the code that is too small and pale, and the needless pages.
- **Nermin's comments are still unreliable.** On all three clean sites she complained about small text that was not small. They echo the way the persona is described to the model.

## What two real sites taught us

We also tried it on local copies of two real websites, six runs each. It found **no problem that was clearly worth fixing**, and most of what it reported was the tool's own fault:

- On the first site no run finished. The task was unnatural for that site, the window was narrower than a laptop so the menu was hidden, and the tool counted a correct link to another site as a failure.
- On the second, with a natural task and those faults fixed, five of six runs finished. Three of the four measured findings were false alarms: the model named the right menu item but pointed far below it.

The recordings suggest where that fault comes from. The menu items were at height 42 of 1000, and the model wrote values from 370 to 465 in 22 of 29 tries, with the horizontal position right each time. The same arithmetic handles both directions, so the tool's scaling is not the cause. Of 984 recorded heights only 8 had two digits: the model seems to prefer three-digit numbers. That is an explanation that fits, not a proof.

It also led to the comparison between what a persona names and what it hits. Replaying the old recordings under the new rule, without a model, turned those three false alarms into persona's mistakes and kept all three findings about the dead shop button. This is a replay of old recordings, not a new measurement.

## Not tested yet

- The current version on the benchmark, the six new sites with any model, and Gemini with more than one run per cell
- The checks for page errors and hard-to-read text on a real website. Text over pictures and inside frames is not checked
- Elif, the phone persona, and personas you make yourself
- Gemini 3.8 Flash and OpenAI: the connections are written, but have never run with a real key
- Drop-down lists with a real model
- Sites that need a login, which are not supported

Synthetic personas do not replace real people. Treat a finding as a reason to look, and "nothing found" as no proof that all is well.

## Development

```bash
uv run pytest
```

The tests use recorded model answers and need no model. To run the benchmark on all nine sites (108 runs, about three hours with the local model; it resumes if interrupted):

```bash
uv run python -m benchmark.run
```

## Related work

The idea is not new. [UXAgent](https://arxiv.org/abs/2504.09407) and ux-validate also let simulated users try websites. Stuckpoint concentrates on separating what the tool measured from what the model says, and on publishing its own accuracy.
