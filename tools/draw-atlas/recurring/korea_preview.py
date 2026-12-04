"""Prepare the next Korean 6/45 draw from completed rounds, with explicit source provenance."""

import argparse
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
from html import escape
from http.client import IncompleteRead
from importlib import import_module
from itertools import combinations
import json
from pathlib import Path
import random
import sys
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

import discover_asia
from blogger_api import BloggerClient, BloggerError, PublicationWindowClosed


KST = timezone(timedelta(hours=9))
GAME = {"country": "kr", "gameKey": "lotto-645"}
FEED = import_module("feed-check")
CACHE_COLLECTION = "projects/lotto-80259/databases/lotto/documents/lotto_history"
CACHE_URL = "https://firestore.googleapis.com/v1/" + CACHE_COLLECTION
CACHE_QUERY = urlencode([("orderBy", "round desc"), ("pageSize", "10"),
                         *(("mask.fieldPaths", field) for field in ("round", "drawDate", "numbers", "bonus"))])
REFERENCE_DRAW = (date(2026, 11, 28), 1252)  # Verified Donghaeng Saturday draw.


def publication_window(now):
    if now.tzinfo is None:
        raise ValueError("A timezone-aware publication time is required")
    local = now.astimezone(KST)
    target = local.date() + timedelta(days=(5 - local.weekday()) % 7)
    # Use the earlier Saturday sales cutoff, before the approximately 20:35 broadcast.
    closes = datetime.combine(target, time(20), KST)
    return target, closes


def official_window(rows, target):
    last = target - timedelta(days=7)
    days = [last - timedelta(weeks=i) for i in reversed(range(10))]
    source = {}
    for row in rows:
        day = date.fromisoformat(row["date"])
        if day >= target:
            raise ValueError("Official results already include the target or a later draw")
        if day not in days:
            continue
        if day in source:
            raise ValueError("Conflicting official draw dates")
        raw_id = str(row["drawNo"])
        if not raw_id.isascii() or not raw_id.isdigit() or int(raw_id) < 1:
            raise ValueError("Invalid official draw number")
        if int(raw_id) != REFERENCE_DRAW[1] + (day - REFERENCE_DRAW[0]).days // 7:
            raise ValueError("Draw number does not match its Saturday date")
        rounds = row["rounds"]
        if not isinstance(rounds, list) or len(rounds) != 1:
            raise ValueError("Expected one Korean draw per date")
        main, bonus = rounds[0]["main"], rounds[0]["extra"]
        if not isinstance(main, list) or len(main) != 6 or not isinstance(bonus, list) or len(bonus) != 1:
            raise ValueError("A 6/45 line needs six main numbers and one bonus")
        balls = main + bonus
        if any(type(n) is not int or not 1 <= n <= 45 for n in balls) or len(set(balls)) != 7:
            raise ValueError("Invalid main numbers or bonus number")
        source[day] = (int(raw_id), tuple(sorted(main)))
    if any(day not in source for day in days):
        raise ValueError("Official results must cover all ten weeks through the previous Saturday")
    draws = [source[day] for day in days]
    if any(b[0] != a[0] + 1 for a, b in zip(draws, draws[1:])):
        raise ValueError("Official draw numbers are not consecutive")
    return draws


def cached_history(target):
    address = CACHE_URL + "?" + CACHE_QUERY
    with urlopen(Request(address, headers={"Accept": "application/json", "User-Agent": "DrawAtlas/1.0"}), timeout=15) as response:
        if response.geturl() != address:
            raise ValueError("Unexpected draw cache redirect")
        payload = json.load(response)
    documents = payload.get("documents")
    if not isinstance(documents, list) or len(documents) != 10:
        raise ValueError("The draw cache must return exactly ten documents")

    def integer(field):
        value = field["integerValue"]
        if not isinstance(value, str) or not value.isascii() or not value.isdecimal() or str(int(value)) != value:
            raise ValueError("Invalid Firestore integer")
        return int(value)

    rows = []
    for i, document in enumerate(documents, 1):
        fields = document["fields"]
        serial = integer(fields["round"])
        day = fields["drawDate"]["stringValue"]
        if document.get("name") != f"{CACHE_COLLECTION}/{serial}" or day != (target - timedelta(weeks=i)).isoformat():
            raise ValueError("Unexpected cached document path, draw date or order")
        values = fields["numbers"]["arrayValue"]["values"]
        rows.append({"date": day, "drawNo": str(serial), "rounds": [
            {"main": [integer(n) for n in values], "extra": [integer(fields["bonus"])]}]})
    return rows


def load_history(target):
    try:
        return discover_asia.history(GAME, target - timedelta(weeks=10)), "dhlottery"
    except HTTPError as error:
        if error.code not in (408, 429) and not 500 <= error.code <= 599:
            raise
        reason = f"HTTP {error.code}"
    except (URLError, TimeoutError, ConnectionError, IncompleteRead) as error:
        reason = type(error).__name__
    print(f"Official draw source unavailable ({reason}); reading the Korean app's public draw cache", file=sys.stderr)
    return cached_history(target), "lottogold_cache"


def numbers(values):
    return "·".join(map(str, sorted(values)))


def number_row(values):
    content = " ".join(f'<span class="atlas-ball atlas-ball-main atlas-band-{(n + 9) // 10}" data-number="{n}">{n}</span>'
                       for n in sorted(values))
    return f'<span class="atlas-ball-group atlas-main-group" role="group" aria-label="번호" style="--atlas-count:6">{content}</span>'


def prepare(rows, target, source="dhlottery"):
    if source not in ("dhlottery", "lottogold_cache"):
        raise ValueError("Unrecognized draw history source")
    draws = official_window(rows, target)
    previous_id, latest = draws[-1]
    serial = previous_id + 1
    current = set(latest)
    carry = sorted(current.intersection(draws[-2][1]))
    returns = (current - set(draws[-2][1])).intersection(draws[-3][1])
    counts = Counter(n for _, line in draws for n in line)
    supports = {p: [k for k, line in draws if set(p).issubset(line)] for p in combinations(latest, 2)}
    pair = min(supports, key=lambda p: (-len(supports[p]), -int(set(p) <= returns), p))
    observed = supports[pair]
    if len(carry) == 1:
        number = carry[0]
        streak = 0
        for _, line in reversed(draws):
            if number not in line:
                break
            streak += 1
        if streak == 2:
            carry_copy = (f"{previous_id - 1}·{previous_id}회에 {number}번이 연달아 나왔습니다. "
                          f"{serial}회에서도 나오면 세 회 연속입니다.")
        else:
            carry_copy = (f"확인한 기록에서는 {previous_id - streak + 1}회부터 {previous_id}회까지 "
                          f"{number}번이 {streak}회 연속 나왔습니다. {serial}회에서도 이어질지 살펴보세요.")
    elif carry:
        carry_copy = (f"{previous_id - 1}회와 {previous_id}회에 공통으로 나온 본번호는 {numbers(carry)}입니다. "
                      f"{serial}회 결과가 공개되면 이 가운데 세 회차 연속으로 이어진 번호가 있는지 비교해 보세요.")
    else:
        carry_copy = (f"{previous_id - 1}회와 {previous_id}회는 본번호가 하나도 겹치지 않았습니다. "
                      f"{serial}회에서도 여섯 숫자가 모두 바뀌는지, 직전 번호가 다시 나오는지 확인할 수 있습니다.")
    pair_copy = (f"{pair[0]}·{pair[1]} 두 번호는 최근 10회 중 {len(observed)}회에 함께 나왔습니다"
                 f"({numbers(observed)}회). {serial}회 발표 뒤에는 두 번호가 모두 나왔는지, 하나만 나왔는지 따로 기록해 보세요.")
    if set(pair) <= returns:
        pair_copy += (f" 두 번호 모두 {previous_id - 2}회에 뽑혔고, {previous_id - 1}회를 한 번 건너뛴 뒤 "
                      f"{previous_id}회에 돌아왔습니다.")
    peak = max(counts.values())
    leaders = sorted(n for n in counts if counts[n] == peak)
    frequency = (f"{draws[0][0]}~{previous_id}회 본번호에서 가장 많이 보인 번호는 {numbers(leaders)}"
                 f"({'각 ' if len(leaders) > 1 else ''}{peak}회)입니다. 보너스는 제외했습니다. 출현 횟수는 이 기간의 기록이며 다음 회차 확률을 높여주지는 않습니다.")
    cells = []
    for n in range(1, 46):
        mark = ' data-current="true"' if n in current else ''
        cells.append(f'<li data-level="{min(counts[n], 4)}"{mark}><b>{n}</b> <small>{counts[n]}회</small></li>')
    catch = f"{numbers(carry)}번, 이번 주에도 이어질까" if carry else "직전 회차 번호가 다시 나올까"
    title = f"로또 6/45 {serial}회 대비 | {catch}"
    key = f"atlas-kr-lotto-645-preview-{target.isoformat()}"
    cached = source == "lottogold_cache"
    attribution = "한국 앱에 보관된 회차별 기록에서" if cached else "동행복권에서"
    lead = (f"{target.month}월 {target.day}일 토요일 추첨 예정인 {serial}회를 앞두고, "
            f"{attribution} 확인한 마지막 결과인 {previous_id}회와 앞선 9회를 살펴봤습니다. "
            f"아래 당첨번호는 이미 끝난 회차의 기록입니다.")
    cache_link = ""
    if cached:
        document = f"{CACHE_URL}/{previous_id}?" + urlencode([
            ("mask.fieldPaths", k) for k in ("round", "drawDate", "numbers", "bonus")])
        cache_link = f'<li><a href="{escape(document, quote=True)}">한국 앱에 보관된 회차별 기록 · {previous_id}회</a> (이번 분석에 사용한 자료)</li>'
    # Reproducible examples tied to the two stated conditions, never upcoming results.
    rng = random.Random(serial)
    first = sorted([*pair, *rng.sample(sorted(set(range(1, 46)) - set(pair)), 4)])
    second = sorted(rng.sample(sorted(set(range(1, 46)) - current), 6))
    sample = ""
    for note, line in [(f"{pair[0]}·{pair[1]} 포함", first), (f"{previous_id}회 본번호 제외", second)]:
        sample += f'<p><strong>{note}</strong><br/>{number_row(line)}</p>'
    body = f'''<div class="atlas-draw {key}" data-draw-atlas-id="{key}"><div class="atlas-report atlas-preview atlas-draw-preview atlas-edition-kr atlas-game-lotto-645" lang="ko" data-country="kr" data-game="lotto-645" data-article-type="preview">
<p class="atlas-report-lead">{lead}</p>
<table class="atlas-report-draws atlas-no-extra"><caption>비교 기준이 되는 지난 두 회차</caption><thead><tr><th scope="col">지난 회차</th><th scope="col">본번호</th></tr></thead><tbody>
{''.join(f'<tr><th scope="row">{k}회</th><td class="atlas-main-cell" data-label="본번호">{number_row(line)}</td></tr>' for k, line in reversed(draws[-2:]))}</tbody></table>
<section class="atlas-report-section"><h2>{serial}회 관전 포인트 · 이월수</h2><p>{carry_copy}</p></section>
<section class="atlas-report-section"><h2>두 번호가 다시 만날까</h2><p>{pair_copy}</p></section>
<section class="atlas-report-section atlas-editorial-detail" data-atlas-editorial="v1"><h2>최근 10회의 출현 빈도</h2><p>{frequency}</p>
<figure><figcaption>1~45번 출현 횟수 <small>숫자 밑은 최근 10회 중 본번호로 나온 횟수입니다. 굵은 테두리는 {previous_id}회 본번호를 표시합니다.</small></figcaption><ol class="atlas-number-map">{''.join(cells)}</ol></figure></section>
<section class="atlas-report-section"><h2>조건을 달리한 연습용 조합 두 가지</h2><p>두 가지 조건으로 각각 한 줄을 만들어 보았습니다. 아직 뽑히지 않은 {serial}회 당첨번호를 예측한 값이 아닙니다.</p>{sample}</section>
<section class="atlas-report-sources"><h2>자료 출처</h2><ul>{cache_link}<li><a href="https://www.dhlottery.co.kr/lt645/result?ltEpsd={previous_id}">동행복권 {previous_id}회 추첨 결과와 회차별 이력</a></li><li><a href="https://www.dhlottery.co.kr/guide/wnrGuide">로또 6/45 추첨 시간 안내</a></li></ul></section>
</div></div>'''
    if not FEED.DRAW_ID.fullmatch(key):
        raise ValueError("Preview identifier is not valid for the Blogger inventory")
    return {"key": key, "title": title, "labels": ["KR", "로또 645", "추첨 전 분석"], "content": body,
            "targetDate": target.isoformat(), "targetDraw": serial, "latestConfirmedDraw": previous_id,
            "historySource": source}


def run(publish=False, output=None, clock=None, only_date=None):
    clock = clock or (lambda: datetime.now(timezone.utc))
    now = clock()
    target, closes = publication_window(now)
    if now >= closes or (only_date is not None and target != only_date):
        print("Skipped: outside the requested Korean pre-draw window")
        return "skipped"
    key = f"atlas-kr-lotto-645-preview-{target.isoformat()}"
    client = BloggerClient.from_env() if publish else None
    if client:
        existing = client.inventory().get(key)
        if existing:
            if existing.get("status") != "LIVE":
                raise BloggerError("A non-live preview with this identity needs editorial review")
            print("existing", key, existing.get("url", ""))
            return "existing"
    rows, source = load_history(target)
    post = prepare(rows, target, source)
    if output is not None:
        Path(output).write_text(json.dumps(post, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if clock() >= closes:
        print("Skipped: pre-draw window closed while reading the official results")
        return "skipped"
    if not client:
        print("preview", key, post["title"])
        print("Latest confirmed draw:", post["latestConfirmedDraw"], "source:", post["historySource"])
        return "preview"
    try:
        saved = client.publish_once(post["key"], post["title"], post["labels"], post["content"], before=closes)
    except PublicationWindowClosed:
        print("Skipped: draw closed before the publication request")
        return "skipped"
    print(saved["outcome"], key, saved["url"])
    return saved["outcome"]


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--publish", action="store_true", help="Publish before Saturday 20:00 KST")
    cli.add_argument("--output", "--output-json", metavar="FILE", help="Save the generated title, body and marker as JSON")
    cli.add_argument("--target-date", type=date.fromisoformat, metavar="YYYY-MM-DD", help="Skip if this is no longer the upcoming draw")
    try:
        args = cli.parse_args()
        run(args.publish, args.output, only_date=args.target_date)
    except (BloggerError, KeyError, OSError, RuntimeError, TypeError, ValueError) as error:
        sys.exit(str(error))
