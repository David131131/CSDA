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

The published probability is the average of two models, both trained so that swapping team 1 and team 2 exactly flips the prediction, and both weighting recent matches more (180-day half-life).

- **Match model.** A logistic regression with one row per series and the seven features above, calibrated with a temperature fitted on a validation period.
- **Map model.** A logistic regression with one row per played map (about twice as many rows): overall Elo gap, each team's strength and record on that specific map, who picked the map, and the player and form features. To get a series probability, the veto is simulated 300 times and the map model is applied to every map that comes up, with the right picker. The map forecast on each match card comes from this model.

Settings were tuned on a validation period before the test period, and the test period was scored only once at the end.

### How good is it?

The table above is recomputed with every update. Counter-Strike is noisy: even a 150-point Elo favourite loses about one match in five, so gains over a strong baseline are small by nature.

A single split leaves too few matches to tell a 1-point edge from luck, so the model is also checked walk-forward: retrained before every month since January 2025 and scored on that month (1,375 matches). At launch (December 2026) the published ensemble reached 66.8% against 66.5% for Elo and 66.2% for the HLTV ranking. The edge over the ranking is +0.6 points with a 95% interval from −1.5 to +2.6. In plain words: **the model is not yet clearly better at picking winners than the ranking**, and this page says so rather than hiding it. Where it does help is in the probabilities themselves: its log loss is 0.608 against 0.614 for Elo, and on single maps the map model's log loss is 0.647 against 0.660 for Elo. The month-by-month chart is on the Analysis page.

One finding from the map model: once overall strength is known, a team's "strong maps" and "weak maps" add very little. The best teams are favourites on almost every map.

Role matchups (comparing the two AWPers, the riflers, and the best rifler on each side) were also tested. They did not help on 2026 matches: accuracy dropped by 1 to 2 points and log loss stayed flat. How good a team's riflers are is almost the same information as the supporting-cast feature the model already uses, so they were left out.

The live track record, built from predictions published before each match starts, is the honest number and grows over time.

### A leak worth knowing about

An early version reached a suspicious 75.6%. The cause: the Valve (VRS) ranking shown on an HLTV match page is recomputed daily, so for a finished match it can already include that day's result. The fix was to use only the ranking from an earlier calendar day, and a test now plants a perfectly leaky ranking to make sure it can never be used again. Accuracy fell back to a believable 67 to 68%.
