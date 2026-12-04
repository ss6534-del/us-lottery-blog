"""Publish one verified weekly Draw Atlas briefing per country."""

import argparse
from datetime import date, datetime, timedelta, timezone
from importlib import import_module
from http.client import IncompleteRead
import json
import os
from pathlib import Path
import sys
from urllib.error import HTTPError, URLError
from zoneinfo import ZoneInfo

import discover_asia
import discover_west
from blogger_api import BloggerClient, BloggerError, PublicationWindowClosed
from draw_calendar import next_target
import korea_preview
from weekly_html import render_weekly
from weekly_model import draw_order, make_weekly_report
from weekly_news import SOURCES, collect_news


HERE = Path(__file__).resolve().parent
FEED = import_module("feed-check")
COUNTRIES = tuple(FEED.SEED_GAMES)


def local_week(now, zone):
    """Use each edition's calendar week, independent of the runner's timezone."""
    today = now.astimezone(ZoneInfo(zone)).date()
    return today, today - timedelta(days=today.weekday())


def recent_history(game, week_start, target):
    country = game["country"]
    if country == "kr":
        rows, source = korea_preview.load_history(target.date)
        korea_preview.official_window(rows, target.date)
        if source == "lottogold_cache":
            fields = "&".join(f"mask.fieldPaths={field}" for field in ("round", "drawDate", "numbers", "bonus"))
            rows = [{**r, "sourceUrl": f"{korea_preview.CACHE_URL}/{r['drawNo']}?{fields}"}
                    for r in reversed(rows)]
    else:
        # Kerala's rolling public index is shorter than the international archives.
        since = week_start - timedelta(days=21 if country == "in" else 42)
        archive = discover_asia if country in {"in", "jp"} else discover_west
        rows = archive.history(game, since)
    if not rows or rows != sorted(rows, key=draw_order):
        raise ValueError(f"Incomplete or unsorted verified history for {country}")
    if len({(row["date"], row.get("drawSlot", "")) for row in rows}) != len(rows):
        raise ValueError(f"Duplicate verified draw in {country} history")
    latest = list(reversed(rows[-(6 if country == "in" else 10):]))
    if country == "in":
        latest = [discover_asia.hydrate(game, row) for row in latest]
    return latest


def historical_news(country, report):
    try:
        return collect_news(country, date.fromisoformat(report["newsFrom"]),
                            date.fromisoformat(report["newsThrough"]))
    except (HTTPError, URLError, TimeoutError, ConnectionError, IncompleteRead) as error:
        # The Korean operator can reject connections from overseas runners. A
        # confirmed archive still supports the preview, but never claim no news.
        if country != "kr" or (isinstance(error, HTTPError) and error.code not in (408, 429)
                               and not 500 <= error.code < 600):
            raise
        report["unavailableNewsSource"] = SOURCES[country][0]
        print(f"kr: official news unavailable ({type(error).__name__}); article includes a source notice",
              file=sys.stderr)
        return []


def weekly_candidates(games, as_of, today, monday, problems):
    """Prefer the representative draw, then another verified draw this week.

    Only look ahead to a new edition on Sunday and only after checking whether
    any local game can still support a preview for the current week.
    """
    following = []
    for game in games:
        try:
            target = next_target(game, as_of)
        except (OSError, RuntimeError, ValueError, KeyError, TypeError) as error:
            problems.append(f"{game['gameKey']}: {error}")
            continue
        if not target or target.cutoff <= as_of:
            continue
        week = target.date - timedelta(days=target.date.weekday())
        if week == monday:
            yield game, target, week
        elif today.weekday() == 6 and week == today + timedelta(days=1):
            following.append((game, target, week))
    yield from following


def prepare_edition(games, edition, existing, as_of):
    country = games[0]["country"]
    today, monday = local_week(as_of, edition["timeZone"])
    key = f"atlas-{country}-weekly-preview-{monday}"
    if key in existing and today.weekday() != 6:
        return key, None, None
    problems, waiting = [], []
    for game, target, week in weekly_candidates(games, as_of, today, monday, problems):
        key = f"atlas-{country}-weekly-preview-{week}"
        if key in existing:
            return key, None, None
        try:
            draws = recent_history(game, week, target)
            latest = (draws[0]["date"], draws[0].get("drawSlot", ""))
            if latest != target.previous:
                waiting.append(f"{game['gameKey']}: waiting for {target.previous}, archive through {latest}")
                continue
            return key, make_weekly_report(game, edition, draws, week, target, as_of), target
        except (OSError, RuntimeError, ValueError, KeyError, IndexError, TypeError) as error:
            problems.append(f"{game['gameKey']}: {error}")
    if problems:
        raise ValueError("; ".join(problems))
    reason = ", ".join(waiting) or "no confirmed open draw in the publication week"
    return f"{country} ({reason})", None, None


def run(publish=False, now=None, clock=None):
    if clock is None:
        clock = (lambda: now) if now is not None else (lambda: datetime.now(timezone.utc))
    if clock().tzinfo is None:
        raise ValueError("The weekly runner requires a timezone-aware time")
    config = json.loads((HERE / "games.json").read_text(encoding="utf-8"))
    client = BloggerClient.from_env() if publish else None
    existing = set(client.inventory() if client else FEED.inventory(None)[0])
    summary = {"preview": [], "published": [], "existing": [], "deferred": [], "errors": []}

    for country in COUNTRIES:
        try:
            edition = config["editions"][country]
            as_of = clock()
            games = sorted((g for g in config["games"] if g["country"] == country),
                           key=lambda g: g["gameKey"] != FEED.SEED_GAMES[country])
            key, report, target = prepare_edition(games, edition, existing, as_of)
            if report is None:
                summary["existing" if key in existing else "deferred"].append(key)
                continue
            report["newsItems"] = historical_news(country, report)
            if report["weeklyId"] != key or report["labels"][0] != country.upper():
                raise ValueError(f"Weekly article identity differs from {key}")
            body = render_weekly(report)
            markers = FEED.DrawMarkers()
            markers.feed(body)
            markers.close()
            if markers.ids != {key}:
                raise ValueError(f"Weekly article marker differs from {key}")
            if clock() >= target.cutoff:
                summary["deferred"].append(f"{key} (publication deadline passed)")
            elif client is None:
                summary["preview"].append(key)
                print("Preview:", key, report["title"], f"official_news={len(report['newsItems'])}")
            else:
                saved = client.publish_once(key, report["title"], report["labels"], body, before=target.cutoff)
                existing.add(key)
                summary[saved["outcome"]].append(key)
                print(saved["outcome"], key, saved["url"])
        except PublicationWindowClosed:
            summary["deferred"].append(f"{country} (publication deadline passed)")
        except (BloggerError, KeyError, IndexError, OSError, RuntimeError, TypeError, ValueError) as error:
            summary["errors"].append(country)
            print(f"{country}: {type(error).__name__}: {error}", file=sys.stderr)

    totals = ", ".join(f"{name}={len(items)}" for name, items in summary.items())
    print(totals)
    if os.getenv("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as output:
            print("## Draw Atlas weekly\n", totals, file=output)
            for name, values in summary.items():
                if values:
                    print(f"\n**{name}**\n", ", ".join(values), file=output)
    return int(bool(summary["errors"]))


if __name__ == "__main__":
    # Windows terminals may default to a code page without Malayalam or Japanese.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="backslashreplace")
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--publish", action="store_true", help="Publish one weekly briefing per country")
    try:
        sys.exit(run(cli.parse_args().publish))
    except (BloggerError, OSError, ValueError, RuntimeError) as error:
        sys.exit(str(error))
