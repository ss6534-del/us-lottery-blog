"""Upcoming Draw Atlas editions, using local publication cutoffs and operator notices."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
import json
import re
from zoneinfo import ZoneInfo

import discover_asia
from discover_west import CA_DRAW_DAYS, ZONES, _get as _schedule_page


NY = "https://nylottery.ny.gov/draw-games/"
ONTARIO = "https://www.olg.ca/en/lottery/terminal-hours-and-information.html"
DONGHAENG = "https://www.dhlottery.co.kr/guide/wnrGuide"
LOTTERYWEST = "https://api.lotterywest.wa.gov.au/api/v1/games"
LOTIS = "https://www.lotteryagent.kerala.gov.in/"
RAKUTEN = "https://takarakuji.rakuten.co.jp/loto/"
UK = "https://www.national-lottery.co.uk/games/"
TIME_ZONES = {**ZONES, "in": "Asia/Kolkata", "jp": "Asia/Tokyo", "kr": "Asia/Seoul"}

# Use the operator's sales close as a conservative publication deadline. It is
# not the draw time. New York's two Take 5 slots have independent deadlines.
ALL_DAYS = tuple(range(7))
REGULAR = {
    ("us", "powerball"): ((0, 2, 5), (("", time(22)),), NY),
    ("us", "mega-millions"): ((1, 4), (("", time(22)),), NY),
    ("us", "ny-lotto"): ((2, 5), (("", time(20)),), NY),
    ("us", "millionaire-for-life"): (ALL_DAYS, (("", time(22, 15)),), NY),
    ("us", "take-5"): (ALL_DAYS, (("midday", time(14, 15)), ("evening", time(22, 20))), NY),
    **{("ca", key): (weekdays, (("", time(22, 30)),), ONTARIO)
       for key, weekdays in CA_DRAW_DAYS.items()},
    ("kr", "lotto-645"): ((5,), (("", time(20)),), DONGHAENG),
}
UK_GAMES = {"lotto": (6, (2, 5)), "euromillions": (33, (1, 4)),
            "thunderball": (4, (1, 2, 4, 5))}


@dataclass(frozen=True)
class DrawTarget:
    date: date
    slot: str
    cutoff: datetime
    previous: tuple[str, str]
    source: str
    draw_no: str | None = None
    operator_announced: bool = False

    @property
    def stamp(self):
        return self.date.isoformat(), self.slot


def _regular(game, local):
    days, slots, source = REGULAR[(game["country"], game["gameKey"])]
    previous = None
    for offset in range(-7, 8):
        day = local.date() + timedelta(days=offset)
        if day.weekday() not in days:
            continue
        for slot, limit in slots:
            cutoff = datetime.combine(day, limit, local.tzinfo)
            if cutoff > local:
                return DrawTarget(day, slot, cutoff, previous, source)
            previous = day.isoformat(), slot
    raise ValueError("No upcoming draw in weekly schedule")


def _announced(cutoff, local, previous, source, serial=None):
    if cutoff.tzinfo is None:
        raise ValueError("The announced draw has no time zone")
    cutoff = cutoff.astimezone(local.tzinfo)
    if cutoff <= local:
        return None
    if cutoff.date() > local.date() + timedelta(days=28) or previous >= cutoff.date():
        raise ValueError("Invalid previous draw or announced draw date")
    return DrawTarget(cutoff.date(), "", cutoff, (previous.isoformat(), ""), source, serial,
                      operator_announced=True)


def _australia(game, local):
    row = json.loads(_schedule_page(LOTTERYWEST))["data"][game["archive"]]
    upcoming = row["upcoming_draw"]
    if not upcoming:
        return None
    cutoff = datetime.fromisoformat(upcoming["sales_close"])
    serial = int(upcoming["draw_number"])
    past = max(row["results"], key=lambda r: r["draw_date"])
    if serial <= int(past["draw_num"]):
        raise ValueError("Lotterywest has not advanced beyond the last result")
    return _announced(cutoff, local, date.fromisoformat(past["draw_date"]),
                      LOTTERYWEST, str(serial))


def _uk(game, local):
    key = game["gameKey"]
    expected_id, days = UK_GAMES[key]
    url = UK + key
    raw = _schedule_page(url).replace(r'\"', '"')
    match = re.search(r'"gameData":(\{"gameId":)', raw)
    if not match:
        raise ValueError("Missing game schedule in the UK operator page")
    obj, _ = json.JSONDecoder().raw_decode(raw[match.start(1):])
    if obj["gameId"] != expected_id:
        raise ValueError("Unexpected UK game in the operator notice")
    cutoff, draw = (datetime.fromisoformat(obj[k]) for k in ("sellEndDate", "drawDate"))
    if draw.tzinfo is None or cutoff.tzinfo is None or cutoff > draw or (
            cutoff.astimezone(local.tzinfo).date() != draw.astimezone(local.tzinfo).date()):
        raise ValueError("Unexpected deadline in the UK operator notice")
    day = draw.astimezone(local.tzinfo).date()
    previous = day - timedelta(days=1)
    while previous.weekday() not in days:
        previous -= timedelta(days=1)
    serial = str(obj["nextDrawNo"])
    if not serial.isascii() or not serial.isdecimal() or int(serial) < 1:
        raise ValueError("Invalid UK draw number")
    return _announced(cutoff, local, previous, url, str(int(serial)))


def _india(game, local):
    code = game["archive"]
    raw = _schedule_page(LOTIS)
    tables = [t for t in re.findall(r"<table\b[^>]*>(.*?)</table\s*>", raw, re.I | re.S)
              if "Draw Date and Time" in discover_asia._text(t) and "Draw Venue" in discover_asia._text(t)]
    if len(tables) != 1:
        raise ValueError("Missing or ambiguous LOTIS draw schedule")
    upcoming = {}
    for row in re.split(r"</tr\s*>", tables[0], flags=re.I):
        cells = discover_asia._cells(row)
        if len(cells) < 3:
            continue
        draw = re.search(r"\((" + re.escape(code) + r")-(\d+)\)$", cells[1])
        if not draw:
            continue
        cutoff = datetime.strptime(cells[2], "%d-%m-%Y %I:%M %p").replace(tzinfo=local.tzinfo)
        if cutoff > local:
            number = int(draw[2])
            if number <= 0 or number in upcoming and upcoming[number] != cutoff:
                raise ValueError("Conflicting LOTIS draw notice")
            upcoming[number] = cutoff
    if not upcoming:
        return None
    serial = min(upcoming, key=upcoming.get)
    prior_id = f"{code}-{serial - 1}"
    prior = {r[0] for r in discover_asia._kerala_index() if r[1] == code and r[2] == prior_id}
    if not prior:
        return None  # May be between the preceding draw and its result notice.
    if len(prior) != 1:
        raise ValueError("Conflicting previous Kerala issue dates")
    return _announced(upcoming[serial], local, prior.pop(), LOTIS, f"{code}-{serial}")


def _japan(game, local):
    # The sale page names the actual issue and handles the New Year suspension.
    product = {"loto6": "loto6", "loto7": "loto7", "mini-loto": "miniloto"}[game["gameKey"]]
    raw = _schedule_page(RAKUTEN)
    card = re.search(r'<div class="purchase-item purchase-' + product +
                     r'">\s*<div class="purchase-header">(.*?)</div>', raw, re.S)
    if not card:
        raise ValueError("Missing Rakuten purchase schedule for " + product)
    notice = re.search(r"第(\d+)回\s*(\d{4})年(\d+)月(\d+)日\s*\([月火水木金土日]\)\s*(\d+):(\d+)締切",
                       discover_asia._text(card[1]))
    if not notice:
        raise ValueError("Unrecognized Rakuten draw deadline")
    number, year, month, day, hour, minute = map(int, notice.groups())
    cutoff = datetime(year, month, day, hour, minute, tzinfo=local.tzinfo)
    if cutoff <= local:
        return None
    # Draw dates can move over public holidays. Find the actual preceding
    # issue in the same bank's results, rather than subtracting weekdays.
    archive = discover_asia._japan(game["archive"], local.date() - timedelta(days=16), local.date())
    previous = {date.fromisoformat(row["date"]) for row in archive if int(row["drawNo"]) == number - 1}
    if not previous:
        return None
    if len(previous) != 1:
        raise ValueError("Conflicting Japanese draw dates")
    return _announced(cutoff, local, previous.pop(), RAKUTEN, str(number))


def next_target(game, now):
    """Return the next still-open draw. The latest historical stamp must match .previous."""
    if now.tzinfo is None or now.utcoffset() is None:
        raise ValueError("Expected a timezone-aware publication time")
    country = game["country"]
    local = now.astimezone(ZoneInfo(TIME_ZONES[country]))
    special = {"au": _australia, "in": _india, "jp": _japan, "uk": _uk}
    return special.get(country, _regular)(game, local)
