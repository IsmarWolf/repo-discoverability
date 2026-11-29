"""Read-only discoverability audit for a folder of git repos and/or a GitHub account.

Never writes, commits, or edits anything. Prints one JSON object per repo.
Finds repos up to 3 levels deep. With --github, repos owned by someone else
(vendored or upstream clones) are reported as not_owned and skipped.
Usage:
  python audit.py <repos_dir> [--github]
  python audit.py --gh-user <login>
  python audit.py --selftest
"""
import json
import subprocess
import sys
import tempfile
from pathlib import Path

SITE_FILES = ["CNAME", "vercel.json", "netlify.toml", "mkdocs.yml", "_config.yml"]
SITE_GLOBS = ["astro.config.*", "next.config.*", "docusaurus.config.*", "nuxt.config.*", "svelte.config.*"]
SKIP_DIRS = {"node_modules", ".git", "venv", ".venv", "dist", "build", "target", "__pycache__"}
README_DIRS = ["", ".github", "docs"]  # GitHub renders the first README found in these
MANIFESTS = ["package.json", "pyproject.toml", "Cargo.toml", "go.mod", "setup.py", "composer.json", "Gemfile"]


def gh_json(args):
    try:
        out = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=60)
        return json.loads(out.stdout) if out.returncode == 0 and out.stdout.strip() else None
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return None


def remote_slug(repo):
    try:
        url = subprocess.run(["git", "-C", str(repo), "remote", "get-url", "origin"],
                             capture_output=True, text=True, timeout=10).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return None
    if "github.com" not in url:
        return None
    slug = url.split("github.com", 1)[1].lstrip(":/")
    return slug[:-4] if slug.endswith(".git") else slug


def gh_meta(slug):
    data = gh_json(["api", f"repos/{slug}"])
    if not data or "full_name" not in data:
        return None
    return {"slug": data["full_name"], "owner": data["owner"]["login"],
            "description": data.get("description") or "", "homepage": data.get("homepage") or "",
            "topics": data.get("topics") or [], "fork": data.get("fork"), "archived": data.get("archived"),
            "pages": bool(data.get("has_pages")), "stars": data.get("stargazers_count", 0),
            "pushed": data.get("pushed_at")}


def find_repos(root, depth=3):
    """Yield git repos under root (root included), up to `depth` levels, including repos nested in repos."""
    root = Path(root).expanduser()
    if (root / ".git").exists():
        yield root
    if depth == 0:
        return
    try:
        kids = sorted(p for p in root.iterdir() if p.is_dir() and p.name not in SKIP_DIRS)
    except OSError:
        return
    for kid in kids:
        yield from find_repos(kid, depth - 1)


def dirty(repo):
    try:
        out = subprocess.run(["git", "-C", str(repo), "status", "--porcelain"],
                             capture_output=True, text=True, timeout=30)
        return bool(out.stdout.strip())
    except (OSError, subprocess.TimeoutExpired):
        return None


def audit_local(repo):
    readme = next((p for d in README_DIRS if (repo / d).is_dir() for p in sorted((repo / d).iterdir())
                   if p.is_file() and p.name.lower().startswith("readme")), None)
    text = readme.read_text(encoding="utf-8", errors="ignore") if readme else ""
    low = text.lower()
    lines = [l for l in text.splitlines() if l.strip()]
    site_hits = [f for f in SITE_FILES if (repo / f).exists()]
    site_hits += [p.name for g in SITE_GLOBS for p in repo.glob(g)]
    pkg = repo / "package.json"
    if pkg.exists():
        try:
            if json.loads(pkg.read_text(encoding="utf-8", errors="ignore")).get("homepage"):
                site_hits.append("package.json:homepage")
        except ValueError:
            pass
    gaps = []
    if not readme:
        gaps.append("no README")
    elif len(text) < 300:
        gaps.append("README very short (<300 chars)")
    head = lines[:40]  # many READMEs open with centered logo/GIF HTML before the title
    if readme and not any(l.startswith("# ") or "<h1" in l.lower() for l in head) \
            and not any(set(l.strip()) == {"="} for l in head):
        gaps.append("README missing H1 title near top")
    if readme and not any(k in low for k in ("install", "getting started", "quick start", "setup")):
        gaps.append("README missing install/quick start")
    if readme and not any(k in low for k in ("usage", "example", "```")):
        gaps.append("README missing usage/example")
    if not any(p.name.lower().startswith(("license", "licence", "copying")) for p in repo.iterdir()):
        gaps.append("no LICENSE")
    return {"repo": repo.name, "path": str(repo), "readme": str(readme.relative_to(repo)) if readme else None,
            "dirty_worktree": dirty(repo),
            "manifests": [m for m in MANIFESTS if (repo / m).exists()],
            "site_signals": site_hits, "gaps": gaps}


def add_meta(result, meta, wanted_github=True):
    result["github"] = meta
    if wanted_github and not meta:
        result["gaps"].append("GitHub metadata unavailable (no GitHub remote, private, or gh failed)")
    if meta:
        if meta["pages"]:
            result["site_signals"].append("github:pages")
        if not meta["description"]:
            result["gaps"].append("no GitHub description")
        if len(meta["topics"]) < 3:
            result["gaps"].append(f"few GitHub topics ({len(meta['topics'])})")
        if meta["homepage"]:
            result["site_signals"].append("github:homepage")
        elif result["site_signals"]:
            result["gaps"].append("site signals but no GitHub homepage URL")
    result["live_site_likely"] = bool(result["site_signals"])
    result["score"] = max(0, 100 - 12 * len(result["gaps"]))
    return result


def scan_dir(root, use_github):
    me = (gh_json(["api", "user"]) or {}).get("login") if use_github else None
    for repo in find_repos(root):
        slug = remote_slug(repo)
        meta = gh_meta(slug) if use_github and slug else None
        if meta and (meta["fork"] or meta["archived"]):
            continue  # skip forks/archived by default
        if meta and me and meta["owner"].lower() != me.lower():
            yield {"repo": repo.name, "path": str(repo), "not_owned": meta["slug"]}  # upstream/vendored clone
            continue
        row = add_meta(audit_local(repo), meta, wanted_github=use_github)
        row["remote"] = slug
        yield row


def scan_user(login):
    repos = gh_json(["repo", "list", login, "--limit", "200", "--source", "--no-archived", "--json", "nameWithOwner"]) or []
    for r in repos:
        meta = gh_meta(r["nameWithOwner"])
        yield add_meta({"repo": r["nameWithOwner"], "path": None, "readme": "unknown (not cloned)",
                        "manifests": [], "site_signals": [], "gaps": []}, meta)
        # shortcut: README/license gaps need a clone; --gh-user reports GitHub metadata only


def selftest():
    with tempfile.TemporaryDirectory() as d:
        good, bad = Path(d, "good"), Path(d, "bad")
        html, nested = Path(d, "group", "html"), Path(d, "good", "vendor", "nested")
        for r in (good, bad, html, nested):
            (r / ".git").mkdir(parents=True)
        (html / ".github").mkdir()
        (html / ".github" / "README.md").write_text('<p align="center"><img src="x.png"></p>\n\n<h1>Html</h1>\n')
        (html / "COPYING").write_text("GPL")
        (good / "README.md").write_text("# Good\n\nA tool.\n\n## Install\n\npip install good\n\n## Usage\n\n```\ngood run\n```\n" + "x" * 300)
        (good / "LICENSE").write_text("MIT")
        (good / "CNAME").write_text("good.dev")
        res = {r["repo"]: r for r in scan_dir(d, use_github=False)}
        assert res["good"]["gaps"] == [], res["good"]
        assert res["good"]["live_site_likely"] is True
        assert "no README" in res["bad"]["gaps"] and "no LICENSE" in res["bad"]["gaps"]
        assert res["bad"]["score"] < res["good"]["score"]
        assert res["html"]["readme"].replace("\\", "/") == ".github/README.md", res["html"]
        assert "README missing H1 title near top" not in res["html"]["gaps"]
        assert "no LICENSE" not in res["html"]["gaps"]
        assert "nested" in res, "nested repo not found"
    print("selftest ok")


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] in ("-h", "--help"):
        sys.exit(__doc__)
    if a[0] == "--selftest":
        selftest()
    elif a[0] == "--gh-user":
        for row in scan_user(a[1]):
            print(json.dumps(row))
    else:
        for row in scan_dir(a[0], "--github" in a):
            print(json.dumps(row))
