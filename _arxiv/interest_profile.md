# Paul's arXiv interest profile

Sources: pbousquet.com (research list, Dec 2026) and github.com/paulbousquet/papers (README reading lists, misc/*.md notes, twitter.md). Rebuild if either changes a lot.

## His own papers
- How Central Bank Announcements Affect Expectations (JMP)
- What is a Monetary Policy Shock?
- Estimating Impulse Responses to Bundled Forward Guidance
- Uncovering What Policy Effects Depend on Using "Shocks" (nonlinear/state-dependent effects)
- What Policy Surprises Reveal About the Policy Rule
- Where Do Price and Output Puzzles Come From?
- Identifying Monetary Policy Effects Through the Dual Mandate
- The News Response to Fed: A New Information Effect
- Code: SmoothLP (smooth local projections in Stata), MPsurprise (MP shock data)

## Tier A (score 9-10): his own questions
- Monetary policy shocks/surprises, high-frequency identification, event studies around FOMC/ECB announcements
- Central bank information effect, Fed response to news, forward guidance, central bank communication
- Identifying the policy rule / systematic monetary policy; policy counterfactuals
- Local projections, impulse response estimation (smooth LP, LP vs VAR, LP inference), proxy/external-instrument SVARs
- Nonlinear or state-dependent effects of policy estimated with shocks; price/output puzzles

## Tier B (score 7-8): what he actively reads
- Expectation formation: survey/professional forecasts, forecast errors, disagreement, learning, information frictions, beliefs about rates/inflation
- Monetary transmission through yields, term premia, rate expectations, asset prices
- Dynamic causal effects in macro time series: misspecification of VARs/DSGE, controls vs shocks, instrument validity, weak IV in macro
- DML / semiparametric methods applied to impulse responses or time series
- Optimal monetary policy under uncertainty, gradualism, rate smoothing, policy under misspecification/ambiguity, dual mandate
- Model misspecification, learning and equilibrium, robust/misspecification-averse estimation

## Tier C (score 6): adjacent econometrics/macro he reads
- Cross-sectional causal inference with a twist he notes: treatment intensity, regression weights, rich covariates, endogenous heteroskedasticity, DML theory, treatment changes
- ML/deep learning to solve or estimate macro models (DSGE, HA, sequence space), RL in macro
- AI and the macroeconomy (inflation, growth, debt, monetary policy)
- Heterogeneous agents and monetary policy, fiscal-monetary interaction, financial stability and MP
- Macro forecasting methods (PCA/factors with nonstationary data, scenario analysis)

## Low (score 0-5)
- Pure micro theory, mechanism design, social choice, fair division, auctions
- Labor/IO/development/health applied micro without a macro or time-series identification angle
- Finance/OR/physics papers cross-listed to econ, LLM-as-participant experiments, crypto

## Threshold
Flag if score >= 6 and not marked low confidence. Scores only; no written reasons on the page. Revisions can be flagged like any other listing.

## Calibration and storage
Use a direct integer 0–10 rating based on the abstract; never add subscores, apply a quota, or use publication type and prestige as a multiplier. A 6 means there is a concrete reason to open an adjacent paper. A 7 requires a clearly transferable result or a close fit to a research question; a shared method or topic alone does not qualify. Keep the original site design and listing sections. Rate every distinct ID; no abstract means 0–3 and never flag. Save `{"rubric":"ten-point-v1","papers":{"<id>":{"score":6}}}`. All rows must have a single score; no public reasons or feedback.

Judge relevance separately from confidence in the contribution. If the relevance score is 6 or higher but the paper provides too little credible support for its central claim, add the optional boolean `"low_confidence":true` to its score row. For example, a model decomposition may attribute effects to channels that change with an arbitrary calculation convention, or an ambitious empirical claim may lack an informative benchmark. Use the separate section only when the weakness is concrete, not for every adjacent or unflagged paper. Do not infer AI authorship from style. Omit this field for title-only records.

Concrete 6 anchors: serious contamination bias, regression weights, or misspecification for multi-valued/continuous treatments even in a cross-sectional application; empirical measurement error from LLM or automated labeling when the paper quantifies error and downstream inferential bias. Generic AI, transformer theory, or literature-review automation without measurement/identification is not an automatic flag.

## Full archive calibration (archive commit 3fe3f541ef92f4f622645d1548076d937e156a33)
Review covered all 13 text entries and the title/front matter or opening of all four bundled PDFs; this is a reading archive, not a claim to have read every linked paper. Separate the reading history from the user's own public drafts.
- Forecasts: survey revisions/bias, disagreement, subjective models and higher-order beliefs.
- Learning and equilibrium: credibility, misspecification, uncertainty and ambiguity, and gradualism (including Cukierman and Goodhart). Finance is relevant when it bears on monetary transmission or communication; the archive's Greenspan long-rate clipping is a concrete example.
- Dynamics and identification: state/sign/size dependence, VAR invertibility, policy-rule counterfactuals, multiple and continuous treatments, instruments, and weighted estimands. A readily reusable result can merit 6 without a monetary or time-series application. Bundled forward guidance gives a concrete bridge for multi-treatment contamination.
- Statistical and computational methods: influence functions, DML, GMM, weak overlap, bootstrap inference and measurement/validation of generated labels; structural/filtering/solution methods for DSGE and HANK when empirically useful. Pay particular attention to methods the abstracts make directly transportable, not just shared terminology or AI.
- Direct score: 9–10 adds directly to an active design or major claim, 7–8 closely addresses the problem/method, 6 has a credible one-step use for an active or repeatedly saved topic, 4–5 is relevant but lacks that bridge, and 0–3 is incidental or unrelated. Do not penalize a revision or cross-list.
