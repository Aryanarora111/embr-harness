# Source registry (V5, accessed 2026-12-04 unless noted)

Status: **READ** = fetched and read in this build; **BLOCKED** = fetch refused from the build container (proxy 403 or JS-only portal), needs re-check on the Mac; **SEARCH** = seen only as a search result, not relied on for any number. Offline copies of the Claude Code docs and MuJoCo XML reference are not committed (third-party text); run `python3 embr_harness/research/fetch_snapshots.py` to download them into `snapshots/` (git-ignored; re-fetch before relying on a detail).

## Claude Code and agent-harness design
| Source | Status | Used for |
|---|---|---|
| https://code.claude.com/docs/en/sub-agents | READ (snapshot) | Agent frontmatter keys, `Agent(type)` restriction, nesting depth, `CLAUDE_CODE_MAX_SUBAGENT_SPAWN_DEPTH` |
| https://code.claude.com/docs/en/cli-reference | READ (snapshot) | `-p`, `--agent`, `--effort`, `--max-turns`, `--output-format stream-json`, `--fallback-model`, `--permission-mode`, `--max-budget-usd` |
| code.claude.com/docs/en/headless | READ (snapshot) | stream-json event types, `system/api_retry` with `rate_limit` |
| code.claude.com/docs/en/hooks | READ (snapshot) | PreToolUse exit 2 blocks, SessionStart stdout becomes context, matchers |
| code.claude.com/docs/en/permissions, permission-modes | READ (snapshot) | allow/ask/deny rules, `disableBypassPermissionsMode`, modes list |
| code.claude.com/docs/en/sandboxing | READ (snapshot) | macOS Seatbelt sandbox, `filesystem.denyRead`, `network.allowedDomains`, `allowUnsandboxedCommands` |
| code.claude.com/docs/en/settings, settings reference | READ (snapshot) | settings.json schema and precedence |
| code.claude.com/docs/en/skills | READ (snapshot) | SKILL.md keys (`when_to_use`, `allowed-tools`, `context: fork`, `paths`) |
| code.claude.com/docs/en/memory | READ (snapshot) | CLAUDE.md imports (`@path`), `.claude/rules/` with `paths:` |
| code.claude.com/docs/en/agent-teams, costs | READ (snapshot) | Agent teams experimental, token cost multiplier; reason not to use teams by default |
| code.claude.com/docs/en/model-config, checkpointing, common-workflows | READ (snapshot) | effort levels, worktrees, checkpoints are not git |
| https://www.anthropic.com/research/effective-harnesses-for-long-running-agents | READ | Initializer + coding agent, JSON feature list, progress file, "premature victory" failure mode |
| https://www.anthropic.com/research/harness-design-long-running-apps | READ | Planner/generator/evaluator; evaluator leniency; cost of harness vs solo |
| https://github.com/anthropics/cwc-long-running-agents | READ | Default-FAIL test-results contract, evaluator that cannot edit, hooks |
| https://www.anthropic.com/engineering/building-effective-agents | READ | Prefer simple workflows; add agents only where they pay |
| https://www.anthropic.com/engineering/multi-agent-research-system | READ | ~15× tokens vs chat; good for breadth research, poor for tightly coupled coding |
| https://www.anthropic.com/engineering/effective-context-engineering-for-ai-agents | READ | Compaction, structured notes, just-in-time context |
| https://ghuntley.com/ralph/ | READ | Ralph loop (bash loop over a fixed prompt); anecdotal evidence only |
| https://cognition.ai/blog/dont-build-multi-agents | READ | Context fragmentation risk in parallel sub-agents |
| reddit.com/r/ClaudeCode threads (3) | BLOCKED | Not read; nothing taken from them |

## Existing rover (HEATRobotics/EMBR-AutoBot, read-only)
| Source | Status | Used for |
|---|---|---|
| https://github.com/HEATRobotics/EMBR-AutoBot (git clone, main b5c751fd94420957d58d67257eaeb34b9c277340) | READ | Simulator code, tests (141 pass), CAD geometry json, modelling decisions |
| PR heads 13, 77, 82, 84, 85, 87, 88, 90, 92 via `git fetch pull/N/head` | READ | See `knowledge/embr/PR_SOURCE_AUDIT.md` |
| https://github.com/Thanmay30/EMBR-AutoBot branch autonomy/mujoco-baseline | READ | Same commit as PR 13 head (0c8e78a5…) |
| GitHub REST API (PR state, reviews) | BLOCKED | PR open/closed state inferred from `refs/pull/N/merge` presence and the recovery doc; confirm on the Mac with `gh pr view` |

## MuJoCo, RL, frontend, backend
| Source | Status | Used for |
|---|---|---|
| https://raw.githubusercontent.com/google-deepmind/mujoco/main/doc/XMLreference.rst | READ (snapshot) | hfield `size`, normalisation, runtime row order, contact limits |
| https://mujoco.readthedocs.io/en/stable/computation/ and /modeling.html | READ | solref/solimp, cones, integrators |
| https://stable-baselines3.readthedocs.io/en/master/modules/ppo.html | READ | PPO defaults |
| https://stable-baselines3.readthedocs.io/en/master/guide/rl_tips.html | READ | VecNormalize, separate eval env, multiple seeds |
| https://gymnasium.farama.org/api/env/ | READ | terminated vs truncated, `reset(seed=)` |
| https://r3f.docs.pmnd.rs/advanced/scaling-performance | READ | `frameloop="demand"`, instancing, draw-call budget |
| https://viser.studio/main/ | READ | Viser API (used upstream for the dev viewer) |
| https://rasterio.readthedocs.io/en/stable/topics/reproject.html | READ | Reprojection approach |
| https://playwright.dev/docs/test-snapshots | READ | Screenshot comparison in e2e |
| PyPI JSON / npm registry for versions in `knowledge/16_MAC_M2_OPERATIONS.md` | READ | Latest versions on 2026-12-04 (pins are a choice, see that doc) |

## Hardware datasheets
| Source | Status | Used for |
|---|---|---|
| https://www.maxongroup.com/maxon/view/product/667065 (EC-i 52, 420 W, 24 V) | READ | Motor constants in the registry |
| https://www.maxongroup.com/maxon/view/product/gear/planetary/GPX/GPX52/GPX52-2-Stufig-UP/GPX52UPKLSL21D0SQSC | READ | GPX 52 UP 21:1 ratio, torque, efficiency, power limits |
| https://oem.flir.com/about/news/teledyne-flir-introduces-lepton-3.1r-radiometric-thermal-camera-module-for-integrators, https://groupgets.com/products/flir-lepton-31r, https://www.mouser.com/catalog/specsheets/Teledyne_Lepton_Series_7-28-23.pdf | READ | Lepton 3.1R resolution, FOV, frame rate, accuracy |

## Geography and data
| Source | Status | Used for |
|---|---|---|
| https://www2.gov.bc.ca/gov/content/data/geographic-data-services/topographic-data/lidarbc | READ | LidarBC products and licence (OGL-BC); page gives no resolution/datum per tile |
| https://lidar.gov.bc.ca/ | BLOCKED (JS portal) | Tile coverage for Kelowna unknown |
| https://www2.gov.bc.ca/gov/content/data/geographic-data-services/topographic-data/elevation | READ | TRIM/CDED 25 m fallback |
| https://open.canada.ca/data/en/dataset/957782bf-847c-4644-a757-e383c0057995 (HRDEM) | READ | 1–2 m DTM/DSM, NAD83(CSRS) UTM, CGVD2013, OGL-Canada, no edge matching |
| https://datacube.services.geo.ca/stac/api/search?collections=hrdem-lidar | BLOCKED | Coverage query to run on the Mac |
| https://download-telecharger.services.geo.ca/pub/elevation/dem_mne/highresolution_hauteresolution/dtm_mnt/ | BLOCKED | Direct GeoTIFF directory |
| https://www.kelowna.ca/city-services/maps-open-data/orthophotos | READ | Orthophoto years 2015–2021, ECW mosaic, OGL |
| https://opendata.kelowna.ca/datasets/kelowna%3A%3Acontour-1m-2023/explore?layer=0 | READ (metadata) | 2023 1 m contours derived from 2023 DEM |
| https://students.ok.ubc.ca/new-to-ubc/residence-housing/off-campus-housing-support/off-campus-housing-guide/neighbourhood-overview/ | READ | Quail Ridge "25-minute walk (Pine Trail)" from campus |
| openstreetmap.org / overpass-api.de / nominatim | BLOCKED | Route geometry and AOI coordinates not retrieved |
| Tourism/trail sites (tourismkelowna, trailforks, hiketheokanagan) | SEARCH | Not relied on |
