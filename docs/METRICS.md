# Channel metrics (downloads / reach)

There is **no single “user count.”** Track each distribution surface, then roll up weekly. Downloads ≠ unique people (CI, mirrors, and retries inflate package stats).

## Surfaces

| Channel | Metric | Where to read it |
| --- | --- | --- |
| PyPI (`pip` / `uv` / `uvx`) | Downloads (not unique users) | [pypistats.org](https://pypistats.org/packages/academic-studio) after first upload; BigQuery public `pypi` dataset for deeper cuts |
| GitHub Release | Wheel / sdist / `.mcpb` `download_count` | [Releases](https://github.com/vaibhav11123/academic-studio/releases) or GitHub API |
| GitHub repo | Clones, unique cloners, views | Insights → Traffic (≈14-day window) |
| MCP Registry | Listing presence; download telemetry is limited | [Registry search](https://registry.modelcontextprotocol.io/?q=academic-studio); treat `.mcpb` Release downloads as the install proxy |
| Public site (Pages) | Visits / referrers | Add privacy-friendly analytics (Plausible / Umami) when ready — **not wired yet** |
| In-product | Runs that actually start | Opt-in anonymous ping only — **not built**; default remains local-first with no phone-home |

## Recommended weekly rollup

1. PyPI last-7-day downloads (when live).
2. Sum of Release asset downloads for the current tag (wheels + `.mcpb`).
3. Site uniques (once analytics exist).
4. Note GitHub unique cloners as a secondary “developer install” signal.

Do not ship silent telemetry in the free Studio binary without an explicit privacy disclosure and opt-in.

## Related

- [PYPI_PUBLISH.md](PYPI_PUBLISH.md)
- [MCP_REGISTRY.md](MCP_REGISTRY.md)
- [LAUNCH_GATES.md](LAUNCH_GATES.md)
