# TrailMart demo shop

v1 is the deliberately flawed target for PersonaPilot.

Run: `python -m http.server 8001 --directory v1`, then open http://localhost:8001

Journeys:
- Register: register.html
- Buy: index -> product -> cart -> checkout1..4 -> done

Planted flaws are marked `FLAW` in the source and listed in `planted_issues.json`. That file is the ground truth for checking what the agent finds.

`v2/` is the same shop with the v1 flaws fixed, for the before/after comparison.
