# Stuckpoint design

Dec 24, 2026 · Approved (2026-12-24)

*Translated from Turkish on 29 December 2026. It is kept as it was approved, so some details have changed since. The README describes the current version.*

## In short

Stuckpoint lets synthetic personas try your site in a real browser and shows where they get stuck. You run it on your own computer just before you publish the site. You read the findings, fix them and try again.

The first version has two personas, a single task and a local screen that opens in the browser. It is free to use.

## Decisions you made

| Topic | Decision |
| --- | --- |
| Is the task done? | You write the success sign, the tool looks for it on the page |
| Personas | Nermin and Mert. Lena comes later |
| Use | A local screen that opens in the browser |
| Measuring | 3 small sites with defects planted on purpose |

The rest of the document is my proposal. Your approval covers it too, and we can change whatever you do not want.

## How it is used

1. You fill in the form: site address, task ("order 1 blue mug") and success sign (the text "Your order is placed", or an address).
2. Nermin and Mert try the site one after the other. On the screen you watch the browser picture and what they are thinking.
3. When both are done, you play the runs side by side and read the findings.
4. You fix the site and run the same task again with one button.

The personas take turns, because your computer can comfortably run only one model at a time.

## Synthetic personas

| Persona | Who | Limit enforced by the tool |
| --- | --- | --- |
| Nermin | 68, low vision | The model gets a blurred screenshot |
| Mert | A student in a hurry | Has fewer steps than Nermin |

We do not ask the model to respect the limits, the tool enforces them. The starting values are 10 steps for Mert and 20 for Nermin. We will tune the blur and the step counts in the first runs.

These personas do not replace real people. The report will say so clearly.

## What the tool decides and what the model decides

In a trial of 10 runs the model reached the checkout page every time, but completed the order in only 3. In all 7 failed runs it said "I finished". So the tool decides everything that can be measured.

| The tool measures | The model tells |
| --- | --- |
| Did the success sign appear on the page? | What does it see and think right now? |
| Did the page change after the click? | What does it want to click or type? |
| How often was the same place pressed? | Why did it struggle? |
| Did the steps run out? | What could be fixed? |

If the success sign is on the page before the task begins, the tool warns you and asks for another sign.

## Findings

Every finding has a screenshot, the persona's thought at that moment, the place of the problem and a suggested fix. It carries one of two labels:

- **Measured:** a problem the tool saw itself. Example: "The Complete order button was pressed 3 times and the page never changed."
- **Model's comment:** a problem that only the model reports. It can be wrong.

If the persona says it is done but the success sign is missing, that is a measured finding too.

## Choice of model

The default model is `qwen3-vl:8b` on Ollama. It is free, and the screenshots do not leave your computer.

You can connect your own API key if you like. [Ollama](https://docs.ollama.com/api/openai-compatibility) and [Gemini](https://ai.google.dev/gemini-api/docs/openai) support the same request format as OpenAI, including pictures. So one piece of connection code should be enough for all three. I leave Claude for later.

- The key stays only in a file on your computer that is not added to Git.
- When an outside model is chosen, the tool says that screenshots will go to that company.
- Models we have not tried are marked "not tested".

In the trial a step took 15 seconds in the median. The first thing I will try is [`qwen3-vl:8b-instruct`](https://ollama.com/library/qwen3-vl:8b-instruct), which does not think at length. If it is faster and navigates at least as well, I will suggest changing the default.

## Measuring accuracy

I will make three small sites, each in a faulty and a clean version.

| Site | Planted defect | Who it should trouble most |
| --- | --- | --- |
| Shop | With details missing, the button does not work and gives no warning | Both |
| Event registration | Important information is pale and small | Nermin |
| Appointment | Needlessly long and winding steps | Mert |

- **Hit:** on the faulty site, the report showed the planted defect in the right place.
- **False alarm:** on the clean site, the report showed a problem that is not there.

If each persona tries each version 3 times, that makes 36 runs. At 5 minutes per run it takes about 3 hours. We write the results in the README even if they are bad.

Three sites are too few for a general claim of success. 10 sites and a comparison with 5 of your friends belong to the next stage.

## Technical structure

- **Language:** Python. FastAPI for the local server, Playwright for the browser.
- **Screen:** a plain HTML and JavaScript page served by FastAPI.
- **Records:** every run has its own folder with the screenshots and a JSON file of the steps.
- **Tests:** they work with recorded model answers, so they run on GitHub for free and without a model.

The code has four parts: one drives the browser, one asks the model, one measures and one shows the screen.

## Safety limits

- Personas stay on the address of the site you entered and cannot go to another site.
- Only made-up details are typed into forms.
- The tool is only for your own site or sites you have permission to test.

## Not in the first version

- Lena and other personas
- Sites that need a login, and real payments
- The comparison with friends
- A public page to present the project

## Order of building

1. Compare `qwen3-vl:8b-instruct` on the existing trial site.
2. Write the part that drives the browser and measures, with its tests.
3. Add Nermin and Mert and tune their limits.
4. Make the local screen and the report.
5. Build the three sites, do the 36 runs, write down the results.
6. Try it on one of your own sites.

The code in the trial folder is not carried over into the product.

## Similar projects

The idea is not new. [UXAgent](https://arxiv.org/abs/2504.09407) and ux-validate do similar things, and the README will mention both. What sets Stuckpoint apart is that it separates measured problems from the model's comments and publishes its own accuracy.
