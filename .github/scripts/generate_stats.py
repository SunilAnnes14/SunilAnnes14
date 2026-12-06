#!/usr/bin/env python3
"""Generate self-hosted GitHub profile cards (stats, languages, activity, pins).

Replaces the public github-readme-stats / activity-graph Vercel instances, which
are down or rate limited, so the README stopped showing current numbers.

Usage: GITHUB_TOKEN=... python generate_stats.py <username> <out_dir> [pinned repos...]
Uses only the Python standard library.
"""
import datetime as dt
import html
import json
import os
import sys
import urllib.request

API = "https://api.github.com/graphql"

# tokyonight palette on GitHub dark background
BG = "#0d1117"
TITLE = "#70a5fd"
TEXT = "#38bdae"
ICON = "#bf91f3"
MUTED = "#a9b1d6"
LINE = "#00D9FF"
FONT = "font-family:'Segoe UI',Ubuntu,'Helvetica Neue',Sans-Serif"


def gql(query, variables, token):
    req = urllib.request.Request(
        API,
        data=json.dumps({"query": query, "variables": variables}).encode(),
        headers={"Authorization": f"bearer {token}", "Content-Type": "application/json",
                 "User-Agent": "profile-stats-generator"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        payload = json.load(resp)
    if payload.get("errors"):
        raise RuntimeError(json.dumps(payload["errors"], indent=2))
    return payload["data"]


MAIN_QUERY = """
query($login: String!) {
  user(login: $login) {
    name
    login
    followers { totalCount }
    pullRequests { totalCount }
    issues { totalCount }
    repositoriesContributedTo(contributionTypes: [COMMIT, PULL_REQUEST, ISSUE, REPOSITORY]) { totalCount }
    contributionsCollection {
      contributionYears
      contributionCalendar {
        weeks { contributionDays { date contributionCount } }
      }
    }
    repositories(first: 100, ownerAffiliations: OWNER, isFork: false) {
      totalCount
      nodes {
        name
        description
        stargazerCount
        forkCount
        primaryLanguage { name color }
        languages(first: 10, orderBy: {field: SIZE, direction: DESC}) {
          edges { size node { name color } }
        }
      }
    }
  }
}
"""


def yearly_totals(login, years, token):
    """All-time contribution and commit totals, summed year by year."""
    parts = []
    for y in years:
        parts.append(
            f'y{y}: contributionsCollection(from: "{y}-01-01T00:00:00Z", to: "{y}-12-31T23:59:59Z") '
            "{ totalCommitContributions restrictedContributionsCount "
            "contributionCalendar { totalContributions } }"
        )
    query = "query($login: String!) { user(login: $login) { " + " ".join(parts) + " } }"
    data = gql(query, {"login": login}, token)["user"]
    contributions = sum(v["contributionCalendar"]["totalContributions"] for v in data.values())
    commits = sum(v["totalCommitContributions"] + v["restrictedContributionsCount"] for v in data.values())
    return contributions, commits


def esc(s):
    return html.escape(str(s), quote=True)


def fmt(n):
    return f"{n / 1000:.1f}k" if n >= 1000 else str(n)


def card(width, height, title, body):
    return f"""<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="{esc(title)}">
<style>
  .title {{ {FONT}; font-weight:600; font-size:18px; fill:{TITLE}; }}
  .label {{ {FONT}; font-weight:600; font-size:14px; fill:{TEXT}; }}
  .value {{ {FONT}; font-weight:700; font-size:14px; fill:{TEXT}; }}
  .muted {{ {FONT}; font-size:12px; fill:{MUTED}; }}
</style>
<rect x="0.5" y="0.5" rx="4.5" width="{width - 1}" height="{height - 1}" fill="{BG}"/>
<text x="25" y="35" class="title">{esc(title)}</text>
{body}
</svg>
"""


def stats_card(name, rows):
    body = []
    for i, (label, value) in enumerate(rows):
        y = 70 + i * 25
        body.append(
            f'<g class="fade" style="animation-delay:{150 + i * 120}ms">'
            f'<circle cx="31" cy="{y - 5}" r="5" fill="{ICON}"/>'
            f'<text x="46" y="{y}" class="label">{esc(label)}:</text>'
            f'<text x="300" y="{y}" class="value">{esc(value)}</text></g>'
        )
    height = 70 + len(rows) * 25 + 5
    return card(400, height, f"{name}'s GitHub Stats", "\n".join(body))


def langs_card(langs):
    total = sum(s for _, s, _ in langs) or 1
    body, x = [], 25
    bar = []
    for name, size, color in langs:
        w = 300 * size / total
        bar.append(f'<rect x="{x:.2f}" y="55" width="{w:.2f}" height="8" fill="{color}"/>')
        x += w
    body.append('<mask id="m"><rect x="25" y="55" width="300" height="8" rx="4" fill="#fff"/></mask>')
    body.append('<g mask="url(#m)">' + "".join(bar) + "</g>")
    for i, (name, size, color) in enumerate(langs):
        col, row = i % 2, i // 2
        cx, cy = 25 + col * 150, 90 + row * 25
        body.append(
            f'<g class="fade" style="animation-delay:{150 + i * 100}ms">'
            f'<circle cx="{cx + 5}" cy="{cy - 4}" r="5" fill="{color}"/>'
            f'<text x="{cx + 16}" y="{cy}" class="muted">{esc(name)} {size * 100 / total:.1f}%</text></g>'
        )
    height = 90 + ((len(langs) + 1) // 2) * 25
    return card(350, max(height, 140), "Most Used Languages", "\n".join(body))


def activity_card(days):
    w, h = 850, 300
    left, right, top, bottom = 60, 25, 60, 50
    pw, ph = w - left - right, h - top - bottom
    counts = [c for _, c in days]
    peak = max(4, -(-max(counts) // 4) * 4)  # round up to a multiple of 4 for even ticks
    n = len(days)
    pts = [(left + pw * i / (n - 1), top + ph - ph * c / peak) for i, c in enumerate(counts)]
    line = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
    area = f"{left},{top + ph} " + line + f" {left + pw},{top + ph}"
    body = [f'<polygon points="{area}" fill="{LINE}" fill-opacity="0.15"/>',
            f'<polyline points="{line}" fill="none" stroke="{LINE}" stroke-width="2"/>']
    for x, y in pts:
        body.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="3" fill="#FFFFFF"/>')
    for k in range(5):
        v = peak * k / 4
        y = top + ph - ph * k / 4
        body.append(f'<line x1="{left}" x2="{left + pw}" y1="{y:.1f}" y2="{y:.1f}" stroke="{MUTED}" stroke-opacity="0.15"/>')
        body.append(f'<text x="{left - 10}" y="{y + 4:.1f}" class="muted" text-anchor="end">{v:.0f}</text>')
    for i, (date, _) in enumerate(days):
        if i % 3 == 0 or i == n - 1:
            x = pts[i][0]
            body.append(f'<text x="{x:.1f}" y="{top + ph + 22}" class="muted" text-anchor="middle">{date[8:]}</text>')
    body.append(f'<text x="{left + pw / 2}" y="{h - 8}" class="muted" text-anchor="middle">Days</text>')
    title = f"Contribution Graph ({days[0][0]} to {days[-1][0]})"
    return card(w, h, title, "\n".join(body))


def pin_card(repo):
    desc = repo["description"] or "No description provided"
    if len(desc) > 110:
        desc = desc[:107] + "..."
    # wrap to two lines of ~55 chars
    words, lines, cur = desc.split(), [], ""
    for word in words:
        if len(cur) + len(word) + 1 > 55 and cur:
            lines.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}".strip()
    lines.append(cur)
    body = [f'<text x="25" y="{62 + i * 18}" class="muted">{esc(t)}</text>' for i, t in enumerate(lines[:2])]
    lang = repo["primaryLanguage"]
    x = 25
    if lang:
        body.append(f'<circle cx="{x + 6}" cy="111" r="6" fill="{lang["color"] or MUTED}"/>')
        body.append(f'<text x="{x + 18}" y="116" class="muted">{esc(lang["name"])}</text>')
        x += 30 + 8 * len(lang["name"])
    body.append(f'<text x="{x}" y="116" class="muted">★ {fmt(repo["stargazerCount"])}</text>')
    body.append(f'<text x="{x + 55}" y="116" class="muted">⑂ {fmt(repo["forkCount"])}</text>')
    return card(400, 140, repo["name"], "\n".join(body))


def main():
    if len(sys.argv) < 3:
        sys.exit("usage: generate_stats.py <username> <out_dir> [pinned repos...]")
    login, out_dir, pins = sys.argv[1], sys.argv[2], sys.argv[3:]
    token = os.environ.get("GITHUB_TOKEN") or sys.exit("GITHUB_TOKEN is not set")
    os.makedirs(out_dir, exist_ok=True)

    user = gql(MAIN_QUERY, {"login": login}, token)["user"]
    if user is None:
        sys.exit(f"user {login} not found")
    cc = user["contributionsCollection"]
    total_contributions, total_commits = yearly_totals(login, cc["contributionYears"], token)
    repos = user["repositories"]["nodes"]
    stars = sum(r["stargazerCount"] for r in repos)

    rows = [
        ("Total Contributions", fmt(total_contributions)),
        ("Total Commits", fmt(total_commits)),
        ("Total Stars Earned", fmt(stars)),
        ("Total PRs", fmt(user["pullRequests"]["totalCount"])),
        ("Total Issues", fmt(user["issues"]["totalCount"])),
        ("Contributed to", fmt(user["repositoriesContributedTo"]["totalCount"])),
    ]

    langs = {}
    for r in repos:
        for e in r["languages"]["edges"]:
            name = e["node"]["name"]
            size, color = langs.get(name, (0, e["node"]["color"] or MUTED))
            langs[name] = (size + e["size"], color)
    top = sorted(((n, s, c) for n, (s, c) in langs.items()), key=lambda t: -t[1])[:8]

    days = [(d["date"], d["contributionCount"])
            for w in cc["contributionCalendar"]["weeks"] for d in w["contributionDays"]]
    today = dt.date.today().isoformat()
    days = [d for d in days if d[0] <= today][-31:]

    files = {
        "stats.svg": stats_card(user["name"] or user["login"], rows),
        "top-langs.svg": langs_card(top),
        "activity-graph.svg": activity_card(days),
    }
    by_name = {r["name"].lower(): r for r in repos}
    for p in pins:
        repo = by_name.get(p.lower())
        if repo:
            files[f"pin-{p}.svg"] = pin_card(repo)
        else:
            print(f"warning: repo {p} not found, skipping pin card")

    for fname, svg in files.items():
        with open(os.path.join(out_dir, fname), "w", encoding="utf-8") as f:
            f.write(svg)
        print(f"wrote {fname}")
    print("stats:", dict(rows))


if __name__ == "__main__":
    main()
