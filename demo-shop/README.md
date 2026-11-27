# TrailMart demo shop

v1 is the deliberately flawed target for PersonaPilot.

Run: `python -m http.server 8001 --directory v1`, then open http://localhost:8001

Journeys:
- Register: register.html
- Buy: index -> product -> cart -> checkout1..4 -> done

Planted flaws are marked `FLAW` in the source and listed in `planted_issues.json`. That file is the ground truth for checking what the agent finds.

A fixed `v2/` will be added later for the before/after comparison.
