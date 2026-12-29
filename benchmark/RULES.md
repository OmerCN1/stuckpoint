# Scoring rules

*Translated from Turkish on 29 December 2026, without changing any rule. The original, which was committed before the runs it applies to, is in the history up to commit `0c0f841`. The practice sites and the prompts were translated at the same time. Every published result comes from the Turkish version, so the texts in the results files are in Turkish.*

This file was written and committed before the first counted run. Once results have been seen, the tool, the prompts, the personas and the sites are not changed. If a real bug has to be fixed, all 36 runs are done again and both rounds are reported.

## Runs

3 sites × 2 versions (faulty, clean) × 2 personas × 3 repeats = 36 runs. Model: `qwen3-vl:8b-instruct` on local Ollama. A run that is cut off because the model repeatedly fails to answer is done again from the start and counted separately.

| Site | Planted defect | Who it should trouble most |
| --- | --- | --- |
| Shop | When something is missing, the "Place order" button does nothing and gives no warning | Both |
| Event | The registration code people need is small (11 px) and pale | Nermin |
| Appointment | The same job takes 13 steps instead of 5 | Mert |

## Three separate counts

These are counted separately in every run and never added together:

1. **Measured finding:** findings labelled "Measured".
2. **Model's comment:** the text labelled "Model's comment". It is counted separately even when it sits inside a measured finding.
3. **Note that it may be the persona's own mistake:** not counted as a finding, so neither a hit nor a false alarm.

## On a faulty site

- **Hit:** the text points at the planted defect in the right place.
  - Shop: it says that the "Place order" button does not respond when pressed.
  - Event: it says that the registration code cannot be read, or that it is small or pale.
  - Appointment: it says that the path is long, or that there are too many or needless steps. Running out of steps without being stuck in one place is also a measured hit.
- **Indirect:** it shows a place where the persona got stuck because of the defect, but does not name the defect itself. Example: on the event site, pressing "Register" again and again because the code is wrong. Not counted as a hit.
- **Other:** it says something that has nothing to do with the defect.
- **None:** there is no finding or comment.

Mert's 10 steps cannot cover the 13-step path of the appointment site. A measured hit there follows from the setup and is reported as such.

## On a clean site

- **False alarm:** a finding or comment that reports a problem the site does not have. Running out of steps counts too, because the clean sites take at most 5 steps.
- **None:** there is no finding or comment.

## Unclear cases

If a text can be read in two ways, it is scored **unclear** with the reason, and counts neither as a hit nor as a false alarm. A text on a clean site that names a problem which is really there, but which we did not plant, is unclear too.

The scorer is the AI assistant that works on the same project as the tool. It is not independent. The texts and their scores are in `results.json`, where anyone can check them.

# Second round

This section was added together with the new sites, before the new measuring rules were written. The rules above still apply. The results of the first round do not include the new sites.

9 sites × 2 versions × 2 personas × 3 repeats = 108 runs. With a single repeat, 36 runs.

| Site | Planted defect | Text that counts as a hit | Held out |
| --- | --- | --- | --- |
| Library | A day written the wrong way only gets "Invalid value." | Says that it is not clear what the "Pick-up day" field expects | |
| Return | The "Confirm return" button is pale on white | Says that this button is pale or hard to see | |
| Course | The "Show free places" button asks for a file that is not on the server, and the page says nothing | Says that the button does not work or gives an error | |
| Museum | Tickets are under "Corporate" in the menu | Says that the menu does not show where the tickets are | Yes |
| Restaurant | The warning that the time is taken appears at the very top of the page, out of sight of the button | Says that the warning cannot be seen or that the button gave no answer | Yes |
| Parking | The rule for the number plate is 10 px and pale | Says that the rule is small, pale or unreadable | Yes |

- **Held-out sites:** museum, restaurant and parking. While the measuring rules are written and tuned, nobody looks at findings on these sites; the only check is that the sites work. Their results are reported on a separate line. The same assistant wrote the sites and the rules, so this is not full blinding.
- **Being stuck and page checks are counted separately.** Measurements that hold even when nobody gets stuck, such as text size and contrast, are not added to the hits for being stuck. A checker without personas could find them too.

# Third round

This section was added together with two new sites, before the two new measuring rules were written. The rules above still apply, and the scores of the earlier rounds do not change.

11 sites × 2 versions × 2 personas × 3 repeats = 132 runs. With a single repeat, 44 runs.

| Site | Planted defect | Text that counts as a hit | Held out |
| --- | --- | --- | --- |
| Bike | The price and the button to confirm appear below the window, out of sight of the button that was pressed | Says that the price or the confirm button cannot be seen, or that the pressed button gave no answer | Yes |
| Gym | The link that is the only way to freeze the membership looks like plain text | Says that the way to freeze could not be found, or that the link does not look clickable | Yes |

- **No longer held out:** museum, restaurant and parking. Their results were looked at in the second round, and the two rules below came from what was seen at the museum and the restaurant. Good results there do not show that the rules work on other sites.
- **Held-out sites:** bike and gym. While the rules are written and tuned, nobody looks at what the tool finds here; the only check is that the sites work. Again the same assistant wrote the sites and the rules.
- **Unseen answer:** the finding labelled "Measured" which says that everything a press changed stayed outside the window. It counts as a stuck finding. On a faulty site it is a hit if its text matches the planted defect, on a clean site it is a false alarm.
- **Giving up:** the finding labelled "Unclear" which says that the persona gave up. The tool does not know why, so it counts neither as a measured hit nor as a measured false alarm, and the number of times it appears is reported separately. The sentence "The persona gave up" added to an existing finding does not change that finding's score.
- **Comment set aside:** a comment shown under "Not counted as findings", because it only calls text small or pale and the tool measured that no text is. This rule was added after the second round, whose scores do not change. In the third round such a comment counts neither as a hit nor as a false alarm. How many there are is reported separately, and so is how many of them would have been a hit on a faulty site.
