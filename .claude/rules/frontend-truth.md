---
paths:
  - "embr_autonomy/twin/web/**"
---
# Frontend truth
- Never render a literal number as telemetry, probability, battery, temperature or distance. Values come from the backend stream with `provenance`; absent values show "—" and a status badge.
- Illustrative content is labelled ILLUSTRATIVE in the UI itself.
- Coordinates convert with the shared ENU→three mapping (x, z, −y); never re-derive it per component.
