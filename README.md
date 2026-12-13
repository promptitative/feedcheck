# Feedcheck

[Open Feedcheck](https://promptitative.github.io/feedcheck/) to check claims about X’s For You feed against the [public source](https://github.com/xai-org/x-algorithm). An independent project by Promptitative.

- [Small accounts](https://promptitative.github.io/feedcheck/#cold) · Try a post just below or at the Home view cutoff.
- [Repeat media](https://promptitative.github.io/feedcheck/#repeat) · Compare matching media IDs and separate requests.
- [Engagement flags](https://promptitative.github.io/feedcheck/#bait) · See which predictions an input flag excludes.
- [Links](https://promptitative.github.io/feedcheck/#link) · Compare opening a link and copying a post link.

## Reading the evidence

Feedcheck compares 29 public settings across a rolling 30 days of commits. The chart distinguishes a change in value from the addition or removal of a setting. An absent flag and a disabled flag have different meanings. Click a value to inspect the original definition at that revision.

The results describe the public code. Actual experiments, private settings, user context and deployment dates are unknown. A passed filter cannot guarantee reach. [A worked example](https://promptitative.github.io/feedcheck/example.html) shows one way to interpret a change.

## Refresh and verification

A GitHub Pages workflow checks for updates daily at 07:23 UTC and on pushes to main. At build time it fetches public GitHub metadata and source files by commit ID. No X login or X API is involved. The page runs locally in the browser with no analytics or submission of form values.

The importer requires a continuous parent chain and a baseline in the most recent 100 revisions. It rejects missing current settings and unrecognized declarations. Three reviewed source files have pinned hashes. When one changes, its interpretation is withheld pending review. Changes elsewhere in the code can still affect behavior. A failed build leaves the previous site in place. The page warns after 48 hours.

Run with Python 3.11 or later and Node.js 20 or later for tests.

```sh
python3 -B build.py
python3 -B -m unittest -v
```

Open `_site/index.html` directly. Only the four files in `_site` are served.
