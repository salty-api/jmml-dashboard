# JMML live site (SOURCE OF TRUTH)

This repo is the live JMML site (jmml.whohashim.com). Work here, not in `~/claude-code-projects/jmml` (stale copy).

- Source: `build/scripts/` (build_data.py, fetch_live.py, validate_build.py), `build/dashboard/template.html`, `build/data/`.
- Build: `cd build && python3 scripts/fetch_live.py && python3 scripts/build_data.py && python3 scripts/validate_build.py`, then copy `build/dashboard/index.html` to `index.html`, `playoffs/index.html` (title swapped) and `build/dashboard/data.json` to `data.json`. The Action does exactly this.
- The Action (`.github/workflows/live-scores.yml`) re-downloads the Google Sheet xlsx and rebuilds, so data fixes must live in `build_data.py` (see `RECORD_OVERRIDES`, `FINISH_OVERRIDES`, `patch_matchups`) or in the Google Sheet, not in a local xlsx.
- Never copy a build from another folder over `index.html`.
