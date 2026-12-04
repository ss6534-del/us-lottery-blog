"""A pre-draw reading guide, dated for a specific future draw, using completed results only."""

from collections import Counter
from datetime import date
from html import escape
from itertools import combinations
import re
from urllib.parse import urlsplit

from daily_editorial import display, main_numbers, prize_section
from discover_asia import JP_BALLS
from discover_west import AU_RULES, CA_RULES, US_RULES
from weekly_html import WORDS, _draw_table, _sources
from write_report import localized, name_for


SLOTS = {"": 0, "midday": 1, "evening": 2}
EXTRA_FROM_MAIN_POOL = {"lotto-649", "lotto-max", "ny-lotto", "lotto",
                        "saturday-lotto", "weekday-windfall", "loto6", "loto7", "mini-loto"}
PREVIEW_WORDS = {
    "en": ("Completed draws used for comparison", "Official draw schedule", "Pre-draw guide"),
    "fr": ("Tirages terminés servant à la comparaison", "Calendrier officiel des tirages", "Avant le tirage"),
    "ja": ("比較に使った過去の抽せん結果", "抽せん日程", "抽せん前の見どころ"),
    "ml": ("താരതമ്യത്തിനായി എടുത്ത മുൻ നറുക്കെടുപ്പുകൾ", "നറുക്കെടുപ്പ് സമയക്രമം", "നറുക്കെടുപ്പിന് മുമ്പ്"),
}


def _ball_rules(game):
    country, key = game["country"], game["gameKey"]
    if country == "us":
        return US_RULES[key][1:]
    if country == "ca":
        return CA_RULES[key]
    if country == "au":
        return AU_RULES[game["archive"]]
    if country == "jp":
        main_count, extra_count, maximum = JP_BALLS[game["archive"]]
        return main_count, maximum, extra_count, maximum
    return {"lotto": (6, 59, 1, 59), "euromillions": (5, 50, 2, 12), "thunderball": (5, 39, 1, 14)}[key]


def _valid_balls(values, count, maximum):
    return (isinstance(values, list) and len(values) == count
            and all(type(n) is int and 1 <= n <= maximum for n in values) and len(set(values)) == count)


def _check_history(game, target, draws):
    if game["country"] not in {"us", "ca", "uk", "au", "jp", "in"} or len(draws) < 2:
        raise ValueError("A preview requires a supported game and two completed results")
    if not isinstance(target.date, date):
        raise ValueError("Expected a local calendar date for the planned draw")
    allowed_slots = game.get("slots") or [""]
    slot = target.slot or ""
    if slot not in allowed_slots:
        raise ValueError("Target slot does not belong to this game")
    previous = (target.date, SLOTS[slot])
    expected = getattr(target, "previous", None)
    if expected is not None and expected != (draws[0]["date"], draws[0].get("drawSlot") or ""):
        raise ValueError("The operator's preceding draw does not match the latest result")
    rules = None if game["country"] == "in" else _ball_rules(game)
    for row in draws:
        if row.get("gameKey", game["gameKey"]) != game["gameKey"] or row.get("country", game["country"]) != game["country"]:
            raise ValueError("History belongs to another game")
        day = date.fromisoformat(row["date"])
        current_slot = row.get("drawSlot") or ""
        if current_slot not in allowed_slots:
            raise ValueError("History slot does not belong to this game")
        stamp = day, SLOTS[current_slot]
        if stamp >= previous:
            raise ValueError("Draw history must strictly precede the target in newest-first order")
        previous = stamp
        if game["country"] == "in":
            ticket = row.get("ticket", {})
            if (not re.fullmatch(r"[A-Z]{2}", str(ticket.get("series", "")))
                    or not isinstance(ticket.get("number"), str) or not re.fullmatch(r"[0-9]{6}", ticket["number"])):
                raise ValueError("Expected two series letters and six ticket digits, with leading zeros preserved")
        else:
            rounds = row.get("rounds")
            if not isinstance(rounds, list) or not rounds or (len(rounds) > 1 and (game["country"], game["gameKey"]) != ("uk", "lotto")):
                raise ValueError("Unexpected number of rounds for this game")
            for line in rounds:
                main, extras = line.get("main"), line.get("extra")
                if not _valid_balls(main, rules[0], rules[1]) or not _valid_balls(extras, rules[2], rules[3]):
                    raise ValueError("Completed result does not match the game's number pools")
                if game["gameKey"] in EXTRA_FROM_MAIN_POOL and set(main).intersection(extras):
                    raise ValueError("Bonus appears twice in the same number pool")


def _announced_serial(game, target, latest):
    serial = getattr(target, "draw_no", None)
    if serial is None:
        return None
    country = game["country"]
    hosts = {"uk":"www.national-lottery.co.uk", "au":"api.lotterywest.wa.gov.au",
             "jp":"takarakuji.rakuten.co.jp", "in":"www.lotteryagent.kerala.gov.in"}
    if country not in hosts or urlsplit(target.source or "").hostname != hosts[country]:
        raise ValueError("Unknown origin for an announced draw number")
    prior = str(latest.get("drawNo", ""))
    pattern = re.escape(game["archive"]) + r"-([1-9][0-9]*)" if country == "in" else r"([1-9][0-9]*)"
    then, upcoming = re.fullmatch(pattern, prior), re.fullmatch(pattern, str(serial))
    if not then or not upcoming:
        raise ValueError("Announced and completed draw numbers must identify the same game")
    gap = int(upcoming[1]) - int(then[1])
    if gap <= 0 or (country in {"jp","in"} and gap != 1):
        raise ValueError("Announced draw number does not follow the completed result")
    return str(serial)


def _day_label(row):
    return " ".join(filter(None, (row["date"], (row.get("drawSlot") or "").title())))


def _facts(draws):
    lines = [main_numbers(r) for r in draws]
    latest, previous = lines[:2]
    counts = Counter(n for line in lines for n in line)
    highest = max(counts.values())
    # A pair needs a second occurrence in the sample to merit a retrospective comparison.
    pairs = {pair: sum(set(pair) <= line for line in lines) for pair in combinations(sorted(latest), 2)}
    pair = min(pairs, key=lambda p: (-pairs[p], p)) if pairs else ()
    return {"latest": latest, "shared": sorted(latest & previous),
            "leaders": sorted(n for n, count in counts.items() if count == highest),
            "peak": highest, "pair": pair if pair and pairs[pair] > 1 else (),
            "pairHits": pairs.get(pair, 0), "multiRound": any(len(row["rounds"]) > 1 for row in draws)}


def _english(game, name, target, draws, facts, marker, serial):
    current, previous = draws[:2]
    last, before = _day_label(current), _day_label(previous)
    shared = facts["shared"]
    slot = (target.slot or "").title()
    when = " ".join(filter(None, (target.date.isoformat(), slot)))
    round_scope = " Round 1 is compared only with Round 1." if facts["multiRound"] else ""
    if shared:
        hook = f"Will {display(shared, ' and ')} carry over again?" if len(shared) <= 2 else f"Will any of the {len(shared)} repeats return?"
        overlap = f"{display(shared)} appeared among the main numbers on both {before} and {last}."
    else:
        hook = "Will a main number carry over this time?"
        overlap = f"No main number was common to {before} and {last}."
    subject = f"{name} draw {serial}" if serial else name
    scheduled = f"{name} draw {serial}" if serial else f"The next {name} draw"
    title = f"{subject} preview for {when} | {hook}"
    lead = (f"{scheduled} is scheduled for {when}. The latest completed draw in this guide was {last}. "
            f"The numbers below belong to past draws.{round_scope}")
    sections = [("What to compare when the numbers arrive",
                 overlap + f" Once the {when} line is published, compare its main numbers against {last}.")]
    extra = set(current["rounds"][0]["extra"])
    prior_extra = set(previous["rounds"][0]["extra"])
    if extra:
        role = f"{marker} on {last}: {display(extra)}. On {before}: {display(prior_extra)}."
        if game["gameKey"] in EXTRA_FROM_MAIN_POOL:
            promoted = facts["latest"] & prior_extra
            if promoted:
                role += f" From the earlier bonus numbers into the later main line: {display(promoted)}."
            role += " Keep the main and bonus columns separate when checking the new draw."
        else:
            role += f" Compare {marker} with the same field in the new draw; a matching main number is a different result."
        sections.append((f"A separate look at {marker}", role))
    else:
        ordered = sorted(facts["latest"])
        pairs = [f"{a}–{b}" for a, b in zip(ordered, ordered[1:]) if b == a + 1]
        text = (f"The five-number line on {last} ran from {ordered[0]} to {ordered[-1]}. "
                + ("Consecutive pairs in that line: " + ", ".join(pairs) + "." if pairs
                   else "It contained no consecutive pair."))
        sections.append(("Inside the previous Take 5 line", text))
    return title, lead, sections


def _french(game, name, target, draws, facts, marker):
    current, previous = draws[:2]
    last, before, when = current["date"], previous["date"], target.date.isoformat()
    shared = facts["shared"]
    if shared:
        hook = f"Le {shared[0]} reviendra-t-il encore ?" if len(shared) == 1 else "Quels numéros reviendront encore ?"
        continuity = f"Les deux tirages du {before} et du {last} avaient en commun les numéros principaux suivants : {display(shared)}."
    else:
        hook = "Un numéro du dernier tirage reviendra-t-il ?"
        continuity = f"Les tirages du {before} et du {last} n’avaient aucun numéro principal en commun."
    title = f"{name} | Avant le tirage du {when} : {hook}"
    lead = (f"Le prochain tirage de {name} est prévu le {when}. Le plus récent résultat disponible pour cette analyse "
            f"est celui du {last}. Les numéros du tableau ont tous déjà été tirés.")
    sections = [("Les numéros à comparer après le tirage", continuity +
                 f" À la publication du tirage du {when}, comparez ses numéros principaux avec ceux du {last}.")]
    extra = current["rounds"][0]["extra"]
    older = previous["rounds"][0]["extra"]
    role = f"{marker} du {last} : {display(extra)}. Au tirage du {before} : {display(older)}."
    if game["gameKey"] == "daily-grand":
        role += " Le grand numéro est tiré séparément des cinq numéros principaux. Comparez-le avec le prochain grand numéro."
    else:
        promoted = facts["latest"] & set(older)
        if promoted:
            role += f" Le {display(promoted)}, complémentaire au tirage précédent, figure cette fois parmi les numéros principaux."
        role += " Lors du prochain tirage, vérifiez séparément le numéro complémentaire."
    sections.append((marker, role))
    return title, lead, sections


def _japanese(name, target, draws, facts, serial):
    current, previous = draws[:2]
    when = f"{target.date.year}年{target.date.month}月{target.date.day}日"
    recent, earlier = current["drawNo"], previous["drawNo"]
    shared = facts["shared"]
    hook = (f"{display(shared, '・')}は再び本数字に入るか" if 0 < len(shared) <= 2 else "前回の本数字は引き継がれるか")
    next_draw = f"第{serial}回" if serial else "次の抽せん"
    title = f"{name} {next_draw}｜{when}の抽せん前分析｜{hook}"
    lead = (f"{name}の{next_draw}は{when}の予定です。今回の比較で最後に確認できたのは"
            f"{current['date']}の第{recent}回。下の表には抽せん済みの回だけを載せています。")
    common = (f"第{earlier}回と第{recent}回に共通する本数字は{display(shared, '・')}でした。" if shared
              else f"第{earlier}回の本数字は第{recent}回ですべて入れ替わりました。")
    sections = [("次の抽せんで見比べたい数字", common + f" 次の結果が出たら、第{recent}回の本数字のうち何個が重なったかを数えられます。")]
    bonus = current["rounds"][0]["extra"]
    promoted = facts["latest"] & set(previous["rounds"][0]["extra"])
    note = f"第{recent}回のボーナス数字は{display(bonus, '・')}でした。"
    if promoted:
        note += f" 第{earlier}回のボーナス数字だった{display(promoted, '・')}は、第{recent}回に本数字として出ています。"
    note += " 次の回も、本数字同士の重複を数える際にはボーナス数字を除きます。"
    sections.append(("ボーナス数字の見方", note))
    return title, lead, sections


def _malayalam(name, target, draws, serial):
    last, previous = draws[:2]
    when = target.date.isoformat()
    current_ticket, old_ticket = last["ticket"], previous["ticket"]
    series, number = current_ticket["series"], current_ticket["number"]
    subject = f"{name} {serial}" if serial else name
    title = f"{subject} | {when}-ലെ നറുക്കെടുപ്പിന് മുമ്പ്: ടിക്കറ്റ് എങ്ങനെ പരിശോധിക്കാം?"
    scheduled = f"{subject} നറുക്കെടുപ്പ്" if serial else f"{name}യുടെ അടുത്ത നറുക്കെടുപ്പ്"
    lead = (f"{scheduled} {when}-ന് നടക്കാനാണ് നിശ്ചയിച്ചിരിക്കുന്നത്. "
            f"താഴെയുള്ള പട്ടികയിൽ കഴിഞ്ഞ നറുക്കെടുപ്പുകളിലെ ഒന്നാം സമ്മാന ടിക്കറ്റുകളാണ്.")
    sections = [
        ("കഴിഞ്ഞ രണ്ട് നറുക്കെടുപ്പുകൾ",
         f"{last['date']}-ലെ {last['drawNo']} നറുക്കെടുപ്പിൽ {series} {number} എന്ന ടിക്കറ്റിനായിരുന്നു ഒന്നാം സമ്മാനം. "
         f"{previous['date']}-ലെ {previous['drawNo']} നറുക്കെടുപ്പിൽ അത് {old_ticket['series']} {old_ticket['number']} ആയിരുന്നു."),
        ("പുതിയ ഫലപത്രം വന്നാൽ",
         f"ആദ്യം ലോട്ടറിയുടെ പേരും {when} എന്ന നറുക്കെടുപ്പ് തീയതിയും നോക്കുക. ഒന്നാം സമ്മാനത്തിന് സീരീസിലെ രണ്ട് അക്ഷരങ്ങളും "
         f"ആറക്ക നമ്പറും മുഴുവനായി ഒത്തുവരണം. പഴയ ടിക്കറ്റിന്റെ അവസാന നാല് അക്കങ്ങളായ {number[-4:]} മാത്രം ഒത്താൽ മതിയാകില്ല. "
         "മറ്റ് സമ്മാനങ്ങൾക്ക് അതത് സമ്മാനത്തിന്റെ പട്ടിക പരിശോധിക്കുക."),
    ]
    return title, lead, sections


def _window_note(language, facts, draws):
    count = len(draws)
    pair = facts["pair"]
    if facts["peak"] == 1:
        if language == "ja":
            return "今回調べた期間", f"確認した{count}回の本数字には、2回以上出た数字が一つもありませんでした。"
        if language == "fr":
            return "La période examinée", f"Sur les {count} tirages examinés, aucun numéro principal n’est apparu deux fois."
        return "The comparison window", f"Across the {count} draws reviewed, no main number appeared twice."
    if language == "ja":
        if pair:
            return ("直近の抽せんで一緒に出た数字",
                    f"確認した{count}回のうち、{display(pair, '・')}は本数字として{facts['pairHits']}回一緒に出ました。"
                    "この回数は過去の記録で、次の抽せんの確率を示すものではありません。")
        return ("今回調べた期間", f"直近{count}回の本数字で出現が最も多かったのは"
                f"{display(facts['leaders'], '・')}（各{facts['peak']}回）です。ボーナス数字は含めていません。")
    if language == "fr":
        if pair:
            return ("Une paire dans les tirages passés", f"Le {pair[0]} et le {pair[1]} sont sortis ensemble parmi les numéros "
                    f"principaux dans {facts['pairHits']} des {count} tirages examinés. Ce total décrit cette période seulement.")
        return ("La période examinée", f"Sur les {count} tirages examinés, le maximum est de {facts['peak']} apparitions "
                f"parmi les numéros principaux. Numéros concernés : {display(facts['leaders'])}. Le complémentaire est exclu.")
    if pair:
        return ("One pair in the past draws", f"{pair[0]} and {pair[1]} shared a main line in {facts['pairHits']} of "
                f"the {count} draws reviewed. That count describes this sample, without changing their odds in the next draw.")
    return ("The comparison window", f"Across the {count} draws reviewed, the highest count for a main number was "
            f"{facts['peak']}. Numbers at that count: {display(facts['leaders'])}. Only main numbers were counted.")


def _result_sources(base, draws):
    # NY's fallback can link to Powerball itself. Label the linked operator correctly.
    generic = base["sources"][0]["label"].rsplit(" · ", 1)[0]
    dates_by_url = {}
    for row in draws:
        dates_by_url.setdefault(row["sourceUrl"], []).append(_day_label(row))
    sources = []
    for address, dates in dates_by_url.items():
        operator = "Powerball" if urlsplit(address).hostname in {"www.powerball.com", "powerball.com"} else generic
        span = dates[0] if len(dates) == 1 else f"{dates[-1]} – {dates[0]}"
        sources.append({"url": address, "label": f"{operator} · {span}"})
    return sources


def _render_language(game, language, target, draws, serial):
    lang = language.split("-")[0]
    base = localized(game, language, draws)
    name = base["game"]
    chart = base["chart"]
    if lang == "ml":
        title, lead, sections = _malayalam(name, target, draws, serial)
    else:
        facts = _facts(draws)
        if lang == "ja":
            title, lead, sections = _japanese(name, target, draws, facts, serial)
        elif lang == "fr":
            title, lead, sections = _french(game, name, target, draws, facts, chart["extraLabel"])
        else:
            title, lead, sections = _english(game, name, target, draws, facts, chart["extraLabel"], serial)
        # Present awards as facts about a dated, completed draw, never as the upcoming prize.
        award = prize_section(game["country"], draws[0])
        if award:
            when = draws[0]["date"]
            title_qualifier = f"{when}の実績" if lang == "ja" else f"Completed draw on {when}"
            sections.append((title_qualifier + " · " + award["heading"], award["text"]))
        elif len(draws) >= 3:
            sections.append(_window_note(lang, facts, draws))
    historical, schedule_label, _ = PREVIEW_WORDS[lang]
    words = {**WORDS[lang], "recent": historical, "tickets": historical}
    # Retain native draw tables, store placement hooks and the Canadian language toggle.
    css = ["atlas-report", "atlas-preview", "atlas-draw-preview",
           "atlas-edition-" + game["country"], "atlas-game-" + game["gameKey"]]
    if game["country"] == "ca":
        css.append("atlas-lang-" + lang)
    heading = (f'<h2 class="atlas-report-title">{escape(title)}</h2>' if lang == "fr" else "")
    content = [f'<div class="{" ".join(css)}" data-country="{game["country"]}" data-game="{game["gameKey"]}" '
               f'data-article-type="preview" lang="{escape(language, quote=True)}">', heading,
               f'<p class="atlas-report-lead">{escape(lead)}</p>', _draw_table(chart, words),
               '<section class="atlas-editorial-detail" data-atlas-editorial="v1">']
    for section_title, text in sections:
        content.append(f'<section class="atlas-editorial-insight"><h2>{escape(section_title)}</h2>'
                       f'<p>{escape(text)}</p></section>')
    content.append("</section>")
    sources = _result_sources(base, draws)
    if target.source:
        address = urlsplit(target.source)
        if address.scheme != "https" or not address.hostname or address.username or address.password:
            raise ValueError("Expected a public HTTPS schedule source")
        sources.append({"url": target.source, "label": schedule_label})
    content.extend((_sources(sources, words), "</div>"))
    return title, "".join(content)


def preview_key(game, target):
    country, slug = game["country"], game["gameKey"]
    if not re.fullmatch(r"[a-z]{2}", country) or not re.fullmatch(r"[a-z0-9]+(?:-[a-z0-9]+)*", slug):
        raise ValueError("Invalid country or game key")
    if (target.slot or "") not in (game.get("slots") or [""]):
        raise ValueError("Unexpected slot in preview identity")
    return f"atlas-{country}-{slug}-preview-{target.date.isoformat()}" + (f"-{target.slot}" if target.slot else "")


def make_preview(game, edition, draws, target):
    """Build one publishable Blogger post. The caller supplies verified history, newest first."""
    country = game["country"]
    key = preview_key(game, target)
    draws = list(draws[:2 if country == "in" else 10])
    _check_history(game, target, draws)
    serial = _announced_serial(game, target, draws[0])
    date_key = target.date.isoformat()
    lang = edition["language"]
    title, content = _render_language(game, lang, target, draws, serial)
    if edition.get("also"):
        _, translation = _render_language(game, edition["also"], target, draws, serial)
        content += translation
    labels = [country.upper(), name_for(game, lang.split("-")[0]), PREVIEW_WORDS[lang.split("-")[0]][2]]
    result = {"key": key, "title": title,
              "content": f'<div class="atlas-draw {key}" data-draw-atlas-id="{key}">{content}</div>',
              "labels": labels, "targetDate": date_key}
    if target.slot:
        result["drawSlot"] = target.slot
    if serial:
        result["targetDraw"] = serial
    return result
