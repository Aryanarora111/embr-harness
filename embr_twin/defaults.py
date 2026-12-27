"""The rover, the place and the world used when a caller names none.

Change them here and every command, the environment, the dashboard server and the viewers follow.
Studies, scenario files and tests that must stay comparable over time name their own.

When the physical rover has been weighed and measured, save it as a preset in rover/presets and put
its name in ROVER; when better ground or survey data arrives, do the same with a scene prior.
"""
ROVER = "embr_estimated"  # middle of the ranges in rover/budgets/embr_cad_v1.json, about 50 kg; nothing weighed
SITE = "quail_ridge"  # geo/sites, geo/routes and geo/weather have a file of this name; the code in geo/ names no place
TERRAINS = {"cop30": "quail_ridge_cop30", "hrdem1m": "quail_ridge_hrdem1m"}  # short names of the two grids every checkout has
PRIOR = "quail_ridge_corridor_v2"  # 1 m lidar ground of the forest between the campus and Quail Ridge
