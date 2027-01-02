# Stuckpoint

[![Tests](https://github.com/OmerCN1/stuckpoint/actions/workflows/tests.yml/badge.svg?branch=main)](https://github.com/OmerCN1/stuckpoint/actions/workflows/tests.yml)

**AI personas try a task on your website in a real browser, and Stuckpoint shows you where they get stuck.** You run it on your own computer before you publish. With a local model it is free, and screenshots never leave your machine. Or use a model you already have a key for.

![Stuckpoint replaying a run in which two personas press “Book table” again and again, because the answer appears outside the window](docs/images/demo.gif)

*Two personas try to book a table on a practice site. The table has just been taken, but the message appears out of sight, so they keep pressing. (Recorded answers of `gemini-3.5-flash-lite`, 3× speed.)*

**[Open a sample report](https://omercn1.github.io/stuckpoint/sample-report/)** in your browser, without installing anything. It is the run above: step through what each persona saw and what the tool measured.

- **The tool measures, the model only acts.** In early trials the vision model claimed success in nearly every run, including the failed ones. So Stuckpoint checks for itself whether the task was done and which presses changed nothing, and keeps the model's opinion apart.
- **Personas have real limits.** One sees blurred screenshots, one has few steps, one has a phone screen, one has no mouse.
- **It checks your fix.** Run the task again, and the report says which problems are gone, and which only did not come up.
- **Its accuracy is published, bad numbers included.** In 36 test runs it found 7 of 9 planted defects at least once. [More below](#how-accurate-is-it).

Built with Python, Playwright and FastAPI, and plain HTML and JavaScript for the screen. Works with local models in Ollama, or with your own key for OpenAI, Claude, Gemini, OpenRouter and compatible servers.

## What you get

You enter an address, a task and a **success sign**: text or an address that appears only when the task is done. The personas then try it one after another while you watch. The report replays the runs side by side and lists the findings.

![The report: two runs side by side, and two findings about an answer that appeared outside the window after “Book table” was pressed](docs/images/report.png)

*The report of the same run. The red bars grow while a persona keeps pressing without any change.*

Each finding says how sure the tool is:

| Label | Meaning |
| --- | --- |
| Measured | The tool saw it itself. For example: a control pressed three times with no change, an answer that appeared outside the window, a persona going round in circles, an error in the page, text that is too small or pale |
| Unclear | Something went wrong, but it may not be the site's fault. For example: the persona gave up and the tool does not know why |
| Persona's mistake | The persona named one control and pressed somewhere else, or stopped too early |
| Model's comment | Only the model says so, and it is often wrong. If it complains only about small or pale text and the measurements contradict it, it is listed apart and not counted |

### What nobody tried

Personas only find what they come across. Below the findings, the report lists the buttons, links and fields that were on the pages and that no persona used, and says which of them never came onto the screen without scrolling. This is no list of problems. It shows where "no findings" means nothing, so that you can look there yourself or write another task.

Controls with the same name on a page are counted together ("1 of 3 with this name used"), and links to one address count once for the whole site. What is inside an embedded page is not listed, and a screen that changes without a new address counts as the same page.

### Several tries

A persona rarely does the same thing twice, so one try can miss a problem or meet it by chance. On the start page you choose how often each persona tries the task, from once (the usual) to 5 times. The report then says things like "Seen in 3 of 5 tries" and "Reached the success sign in 2 of 5 tries", and you can replay every try.

For a problem with a button, a link or a field, it also says what happened in the other tries: whether the same control worked, was pressed in vain but too few times to count, or was not used at all.

- More tries cost more. Five tries take five times as long and send up to five times as many requests. The start page shows both before you begin.
- Five tries are still few. Read the numbers as a hint, not as a rate.
- Each try gets a fresh browser, but your site keeps what it has saved. If a task can only be done once, such as booking the last table, reset the site between runs or try once.
- A try that was cut off, because you stopped it or the model did not answer, is not counted.

### Before and after a fix

Repair your site and press **Run again**. The new report starts with what changed:

![The comparison: one problem is gone, with a picture from before and after the fix](docs/images/comparison.png)

*The practice site from above, before and after its fix. The first run replays recorded answers; the steps of the second were written by hand for this picture.*

| Group | Meaning |
| --- | --- |
| Gone | The tool looked at the same spot again, and this time it was fine |
| Still there | The same problem came up again |
| New in this run | It is new, or nobody came across it before |
| Not seen again, but not proven | It did not come up, but nothing shows that it is fixed |

The last group is there because a persona rarely does the same thing twice. If it takes another way and never meets the broken button, finishing the task proves nothing about that button. "Gone" therefore needs evidence: the same control responded after the same steps, or the same words are now readable.

You can choose which earlier run to compare with. It has to have the same address, task, success sign, model and screen. The number of tries may differ. With several tries, a problem is still there if any of the new tries met it, and it is not called gone if the same control had also worked in another try of the same persona before the fix.

### Send the report to someone

**Download report** saves the whole report as one HTML file, replay and comparison included. It opens in any browser, without Stuckpoint and without the internet. The [sample report](https://omercn1.github.io/stuckpoint/sample-report/) is such a file, with a short note added at the top. Nothing is uploaded: you decide who gets the file. It holds every screenshot of the run, the site's address and what the personas typed, so look through it before you send it.

## Personas

What makes a persona different is a limit that the tool enforces, not the description:

| Persona | Enforced limit | Tried with a real model |
| --- | --- | --- |
| Nermin, 68, low vision | The model gets blurred screenshots | Yes |
| Mert, 20, a student in a hurry | 10 steps instead of 20 | Yes |
| Elif, 24, on her phone | Phone-sized screen | Not yet |
| Deniz, 35, cannot use a mouse | Real key presses only, the pointer never moves | Not yet |

**Deniz finds what the keyboard cannot reach.** Some people cannot use a mouse, and a button that works with a click may be impossible to get to with keys. Deniz picks a control on the screenshot, and the tool then presses Tab and the arrow keys until the focus is on it. If the focus goes all the way round the page without stopping there, the report says that the keyboard cannot reach that control. A focus that is hard to see, and keys that a site invents for itself, are not checked.

You can add your own persona with a blur level, a step limit, a screen size, and with or without a mouse. It is kept in a file on your computer.

![The four built-in personas, and making a new one with a live preview of the blur](docs/images/personas.png)

## How it works

1. **Look.** Playwright opens the site and takes a screenshot. Low-vision personas get it blurred.
2. **Ask.** The model answers with one action (click, type, scroll, and so on) and a short thought.
3. **Act.** The tool performs it. Personal fields only ever receive the persona's made-up details, whatever the model asked for. The persona cannot leave your site.
4. **Measure.** The tool compares the page before and after, ignoring parts that move by themselves. It compares what the persona said it would press with what was really under the pointer, and looks for the success sign. It also checks every page the persona sees for text under 12 px or below the WCAG AA contrast, and for script and server errors.

The server listens on `127.0.0.1` only.

## How accurate is it?

To find out, nine small sites were built, each in a version with one planted defect and a clean version. Two personas tried each version once: 36 runs with `gemini-3.5-flash-lite`. The [scoring rules](benchmark/RULES.md) were committed before the runs.

| | Hit the defect, 18 runs on faulty sites | False alarm, 18 runs on clean sites |
| --- | --- | --- |
| Tool: a persona is stuck | 2 | 0 |
| Tool: a fault in the page, such as pale text | 6 | 0 |
| Model's comment | 8 | 7 |
| At least one of the three | 11 | 7 |

What this says, and what it does not:

- **What the tool measures can be trusted more than what the model says.** The tool raised no false alarm in these runs. The model's comments did in 7 of 18.
- **It misses a lot.** 7 of the 9 defects were found at least once, two of them only by the model's comment. Only 2 runs measured that a persona was stuck, and all 6 page faults were small or pale text, which a static checker could find too.
- **It is a small test.** One run per persona and version, on sites made by the same project, and no comparison with real people yet.
- **It was measured on an earlier, Turkish version.** The current English version has not been measured.

On two real websites it found no problem that was clearly worth fixing. In the first tries most of what it reported was the tool's own fault, including 3 false alarms among 4 measured findings on one site. That led to fixes. **[docs/accuracy.md](docs/accuracy.md)** has every number, what was found on each site, the earlier rounds and the list of what is not tested.

Synthetic personas do not replace real people. Treat a finding as a reason to look, and "nothing found" as no proof that all is well.

## Run it

You need [uv](https://docs.astral.sh/uv/).

```bash
uvx stuckpoint
```

The screen opens at `http://127.0.0.1:8765`. The first start downloads the Chromium browser that the personas use. Then choose a model: a local one, or one you have a key for.

### A local model, free

Install [Ollama](https://ollama.com) and download a model that reads pictures:

```bash
ollama pull qwen3-vl:8b-instruct
```

This one is about 6 GB. Other vision models in Ollama appear on the start page too. On the Mac used for development a step took about 11 seconds, so a run with two personas takes up to about 6 minutes.

Runs, settings and your own personas are kept in `.stuckpoint` in your home folder, wherever you start it. `uvx stuckpoint@latest` gets the newest version.

Use it only on your own sites, or on sites you have permission to test. Sites that need a login are not supported.

### Your own key, nothing to download

Press *Use another model* on the start page, choose a provider, type the model's name and paste your key. Stuckpoint then sends one small request to see whether the key works and whether the model points at the right place in a test picture.

| Provider | Tried with a real key |
| --- | --- |
| Gemini, which has a free tier | 3.5 Flash-Lite only |
| OpenAI | Not yet |
| Claude | Not yet |
| OpenRouter, which offers models of many companies | Not yet |
| Another address: LM Studio, vLLM or any server that takes the same requests as OpenAI's chat completions | Not yet |

"Not yet" means that the connection follows the provider's documentation and is tested with made-up answers only. The model has to read pictures and support structured outputs. How well each one finds problems has not been measured.

- **Your key stays on your computer**, in a file that only your user account can read (on Windows, the usual rules of your home folder apply). It is sent only to the address you entered it for, and never appears in a report or on the screen.
- **Screenshots go to the provider.** Use made-up data, and only sites whose pictures you may share.
- **It may cost money.** The start page shows how many requests a run sends at most. If your credit runs out, the run ends as unfinished.

### Gemini's free tier

Gemini 3.5 Flash-Lite and 3.8 Flash are always on the list. Get a [key](https://aistudio.google.com/apikey) and add it as above, or create a text file named `gemini-key.txt` in `~/.stuckpoint` with one line in it: `GEMINI_API_KEY=` and your key right after it.

On the free tier Google may use them to improve its products. The tool spaces out its requests and counts them, but Google does not guarantee its limits. A run that hits the daily limit ends as unfinished, which is never counted against the site or the persona.

Models can also be set in a file: save [`stuckpoint.example.toml`](stuckpoint.example.toml) as `~/.stuckpoint/stuckpoint.local.toml` and edit it.

### From the command line

`stuckpoint run` tries a task without opening the screen, for use in a script:

```bash
uvx stuckpoint run http://localhost:3000 --task "Book a table for two" --success "Your table is booked" \
  --json result.json --report report.html
```

It prints who reached the success sign and what was found. `--json` saves the same as JSON, `--report` saves the one-file report. The personas are Nermin and Mert unless you name others with `--persona`, `--tries 3` lets each of them try three times, and `--model gemini-3.5-flash-lite` uses Gemini. A model you added on the start page works by its name too; without `--model`, the local one or the one in the settings file is used. `uvx stuckpoint run --help` lists every option.

| Exit code | Meaning |
| --- | --- |
| 0 | Every persona had its turn and nothing was measured |
| 1 | The tool measured at least one problem |
| 2 | The run could not start or did not finish |
| 130 | You stopped it with Ctrl+C |

Only findings labelled "Measured" lead to 1. The model's comments, unclear findings and a persona's own mistakes are listed, but they are too often wrong to fail a script. So 0 does not mean that the task was done: look at `completed` in the JSON for that. In the JSON, `counts` marks the findings behind the exit code, `untried` lists the controls that no persona used, which never changes the exit code, and `version` goes up if the format changes.

With several tries, one try that meets a measured problem is enough for 1. In the JSON, `seen_in` and `of_tries` say how often it came up.

The run is kept in `~/.stuckpoint/runs` like any other. Once it has ended, you find it on the screen too.

## Development

```bash
git clone https://github.com/OmerCN1/stuckpoint.git
cd stuckpoint
uv run playwright install chromium
uv run pytest
uv run stuckpoint
```

Started from a clone, Stuckpoint keeps runs, settings and keys in the current folder instead of `~/.stuckpoint`. Git ignores them there.

More than 500 tests use recorded model answers and need no model. GitHub runs them for every pull request and every change to `main`. Some test pages and recordings are in Turkish on purpose: the recordings are real, and sites in other languages have to work too.

The sample report is made from recorded answers, without a model. To make it again after a change to the report:

```bash
uv run python -m sample.make
```

To release a version, raise `version` in `pyproject.toml`, run `uv lock`, and publish a GitHub release whose tag is `v` and that version. A workflow then builds the package, tries it out and uploads it to [PyPI](https://pypi.org/project/stuckpoint/).

The benchmark now has 11 sites, two of them not tried by any model yet. To run it (132 runs, about four hours with the local model; it resumes if interrupted):

```bash
uv run python -m benchmark.run
```

The [design document](docs/superpowers/specs/2026-12-24-stuckpoint-design.md) shows what was decided before the first line of the product was written.

## Related work

The idea is not new. [UXAgent](https://arxiv.org/abs/2504.09407) and ux-validate also let simulated users try websites. Stuckpoint concentrates on separating what the tool measured from what the model says, and on publishing its own accuracy.

## License

[MIT](LICENSE)
