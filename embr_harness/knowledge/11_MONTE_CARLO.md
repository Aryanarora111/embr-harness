# 11 — Monte Carlo scenarios and honest probabilities

## Scenario model (G_scenarios)
A scenario file (versioned JSON) declares: terrain id, start/goal, hotspot set (positions, temperatures, sizes), obstacle generators (rockfall, logs, blocked trail), friction field (low-traction zones), sensor degradations, weather proxies, and the **distributions** of every random parameter (uniform/normal/truncated with bounds and sources or "ASSUMED"). Scenario seed + scenario version + commit reproduce the episode exactly.

## Campaign (G_montecarlo)
- Sample N episodes; each records seed, sampled parameters, controller id + commit, outcome (SUCCESS, FAILED_TIP, FAILED_STUCK, FAILED_TIMEOUT, ABORTED_SAFETY, SIM_INVALID), metrics.
- Report k/N with Wilson 95% interval (`reference/stats.py: wilson`); Clopper–Pearson when k ≤ 5 or N − k ≤ 5. Example (VERIFIED in tests): 87/100 → 79.0%–92.2%.
- Planning: ±5% half-width at p = 0.5 needs 385 episodes (`n_for_halfwidth`).
- Comparisons: same seeds for both controllers → McNemar exact on discordant pairs; independent samples → Newcombe difference interval.
- Conditional metrics (e.g. median time of successful runs) state the conditioning and use bootstrap intervals.

## Wording rule (UI and reports)
"In simulation (model vX, parameter set Y, controller Z), 87 of 100 episodes succeeded (95% CI 79–92%)." Never "EMBR has an 87% chance". Sim-to-real error is unquantified until calibration (12).
