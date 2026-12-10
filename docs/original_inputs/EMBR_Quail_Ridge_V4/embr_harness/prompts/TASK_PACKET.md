# Task / handoff contract
Lead to worker: gate ID; objective; why now; baseline revision and evidence; relevant MDs (only needed ones); allowed paths and forbidden paths; input spec/artifact IDs; measurable acceptance; exact or to-be-discovered test command; max time/steps; output path; reviewer assignment.

Worker to lead: task ID; verdict (PASS/PARTIAL/FAIL/BLOCKED); revision; inspected/changed paths; commands and exit codes; metrics with units; raw evidence paths; artifact SHA256; findings and confidence; deviations from rules; risks; next hypothesis. If needs another expert, request lead (no nested delegation). Lead checks scope and MD compliance before integration. Store handoff as `embr_harness/state/handoffs/<task-id>.md`, not large transcripts.
