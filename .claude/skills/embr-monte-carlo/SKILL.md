---
name: embr-monte-carlo
description: Design and analyse EMBR Monte Carlo scenario campaigns (sampling, seeds, intervals, paired comparisons). Use for G_scenarios, G_montecarlo, G_replay_compare.
when_to_use: Any success-probability, risk or controller-comparison claim.
allowed-tools: Read, Bash, Write, Edit
---
Load `embr_harness/knowledge/11_MONTE_CARLO.md`. Use `embr_harness/reference/stats.py`.
- Every episode stores: scenario seed, sampled parameters, controller id + commit, outcome category, metrics. Failed or crashed episodes are outcomes, not dropped rows.
- Report k/N with Wilson 95% (Clopper–Pearson when k ≤ 5 or N − k ≤ 5). Plan N with `n_for_halfwidth` (±5% needs 385).
- Compare controllers on the same seeds and use `mcnemar_exact`; independent samples use `newcombe_diff`.
- State the conditioning in every report: simulator version, parameter distributions, controller version. Never call it a real-world probability.
