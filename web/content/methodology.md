### What is predicted

CSMPA predicts the winner of each S-tier CS2 series. This includes Majors and international LANs with at least $250,000 in prize money and four participating HLTV top-ten teams.

### Inputs available before a match

The player form index uses raw kills and deaths from earlier maps. It is calculated as `2 × (kills + 1) / (kills + deaths + 2)`. Equal kills and deaths score 1.00. Recent form averages the last ten maps. Longer-term skill weights recent maps and stronger opponents more heavily and shrinks small samples toward 1.00. This formula can be applied consistently to historical scoreboards, including matches played before HLTV Rating 3.0 existed.

Historical reports from the earlier model used retrospectively recalculated HLTV ratings. The database now archives the value, source version and collection time of each observed map rating. A point-in-time lookup returns unknown until a value was actually observed.

A complete lineup observed on the upcoming match page takes precedence. Otherwise the model uses the team's last completed five-player roster. Each forecast records the players and their source. A historical match with no saved forecast uses the last known five before kickoff. A team with no prior roster receives the model's unknown-lineup default.

### Maps and series

BO3 and BO5 forecasts combine five logistic models that use different sets of pre-match rankings, series Elo, team form and player data. Two members blend their series odds with simulated map odds. The model combines the five forecasts on the log-odds scale. Member selection and weights were set with 2025 data. BO1 forecasts use the original series and map models with equal weights.

The map model simulates 300 vetoes using prior ban and pick habits, map strength and the series format. For Major BO1s, the first team bans two maps, the other bans three, and the first team bans one. For Major BO3s, the first two bans and two picks alternate, then the second picker bans first. When the higher seed's choice of first actor is unknown, the simulation gives either team an equal chance. Other tournaments use the most common complete order observed earlier in the same event, stage and format, with a format default for opening matches.

### How performance is measured

**Historical development replay** uses matches before 3 December 2026 UTC. The current BO3/BO5 comparison refits before each month, then scores the same 573 S-tier matches for each model. The older benchmark covers all series formats. Results in this period informed earlier experiments, so both tables describe retrospective performance.

**Prospective evaluation** counts the first published BO3/BO5 forecast from the current revision for each eligible match beginning 4 December 2026 UTC. The first forecast deployed successfully to GitHub Pages before kickoff fixes the team IDs, lineup sources, input features, probabilities and the Elo and rank baselines. A rescheduled match is eligible when the deployment precedes both scheduled starts and both teams still match. The current revision uses frozen coefficients. Earlier forecasts are available in the track record.
