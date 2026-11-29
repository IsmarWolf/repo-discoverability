# repo-discoverability

A Claude Code skill that audits all your repositories and makes them easier to find on GitHub, in web search, and in AI search tools, without keyword stuffing and without touching anything until you approve.

## What it does

1. **Audits (read-only).** `audit.py` scans a folder of git repos (nested ones too) or your GitHub account and reports gaps: missing or thin README, no install/usage section, no license, no GitHub description, few topics, and signs of a live website (homepage, GitHub Pages, `CNAME`, Vercel/Netlify/Next/Astro config).
2. **Gives you a prioritized checklist** and stops for approval.
3. **Fixes GitHub discoverability:** clear description, valid topics, homepage URL, a README that says what the project is in its first lines.
4. **Fixes web and AI search for live sites:** hands off to an installed SEO skill if you have one, otherwise checks titles, meta descriptions, Open Graph, `robots.txt`, `sitemap.xml`, JSON-LD, and `llms.txt`.

## Safety rules built in

- Never adds `Co-authored-by:` trailers or any AI attribution to commits, PRs, or files, and verifies each commit.
- Skips repos you don't own (upstream or vendored clones), forks, archived repos, and repos with uncommitted changes.
- Never pushes, opens PRs, edits repo settings, or picks a license without your approval.

## Install

Copy the folder into your Claude Code skills directory:

```bash
git clone https://github.com/IsmarWolf/repo-discoverability ~/.claude/skills/repo-discoverability
```

Requires Python 3.8+ and, for GitHub metadata, the [GitHub CLI](https://cli.github.com/) logged in (`gh auth status`).

## Usage

Ask Claude:

> Use the repo-discoverability skill to audit all repos in `~/projects` and give me a prioritized checklist before editing anything.

Or run the scanner yourself:

```bash
python audit.py ~/projects --github   # local repos + GitHub metadata
python audit.py --gh-user <login>     # GitHub only, no clones
python audit.py --selftest            # verify the scanner
```

Output is one JSON object per repo with `gaps`, `score`, `site_signals`, `remote`, and `dirty_worktree`.

## License

[MIT](LICENSE)
