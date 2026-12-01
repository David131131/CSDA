### What is predicted

The winner of every **S-tier** Counter-Strike 2 match: every Major, plus every international event with a prize pool of at least $250,000 that drew at least four HLTV top-10 teams. Smaller events are still scraped, because they tell the model how teams are playing, but they are not scored.

### Data

All data comes from public [HLTV](https://www.hltv.org) match pages, scraped politely (one page every few seconds, cached) from October 2023 onwards. At launch (December 2026) that was 2,317 finished matches and 5,062 played maps across 84 events, with 16,198 veto steps and 73,720 player stat lines.

### Features

Everything the model sees is computed **only from matches played before the one being predicted**.

- **Map pool and expected veto.** Each team's pick and ban habits over the last 180 days are used to simulate the veto 300 times. Combined with each team's Elo on each map, this gives the chance of winning the series as it is most likely to be played.
- **Player skill.** Each player's HLTV rating, adjusted for the strength of the opponents faced and shrunk towards average when there are few maps. Until HLTV posts the lineup for an upcoming match, each team's most recent lineup is assumed. The team's supporting cast (everyone except the best player) turned out to matter more than the star.
- **Form and context.** Player form over the last 10 maps, form at the current event, big-event experience over 180 days and how many maps the team played in the last week.

Twenty candidate features were built. Thirteen were dropped by backward elimination because they did not improve the validation score, including head-to-head record, HLTV rank, rest days and CT/T-side round rates.

### Model

A logistic regression, trained so that swapping team 1 and team 2 exactly flips the prediction. Recent matches count more (180-day half-life), and the output is calibrated with a temperature fitted on a validation period. Elo settings, regularisation and feature selection were all tuned on a validation period before the test period, and the test period was scored only once at the end.

### How good is it?

The table above is recomputed with every update. At launch (December 2026), on 679 S-tier test matches from December 2025 to December 2026, the model picked the winner **67.6%** of the time (log loss 0.618). Simply backing the higher HLTV-ranked team got 66.0%, and a well-tuned Elo got 66.3%. Counter-Strike is noisy: even a 150-point Elo favourite loses about one match in five, so gains over a strong baseline are small by nature.

A single split leaves too few matches to tell a 1-point edge from luck, so the model is also checked walk-forward: retrained before every month since January 2025 and scored on that month (1,375 matches). There it reaches 66.9% against 66.2% for the HLTV ranking, an edge of +0.7 points with a 95% interval from −1.3 to +2.7. In plain words: **the model is not yet clearly better than the ranking**, and this page says so rather than hiding it. The month-by-month chart is on the Analysis page.

The live track record, built from predictions published before each match starts, is the honest number and grows over time.

### A leak worth knowing about

An early version reached a suspicious 75.6%. The cause: the Valve (VRS) ranking shown on an HLTV match page is recomputed daily, so for a finished match it can already include that day's result. The fix was to use only the ranking from an earlier calendar day, and a test now plants a perfectly leaky ranking to make sure it can never be used again. Accuracy fell back to a believable 67 to 68%.
