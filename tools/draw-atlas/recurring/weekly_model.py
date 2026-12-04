"""Prepare a dated weekly preview from an open draw and its completed history."""

from collections import Counter
from datetime import date, timedelta
from hashlib import sha256
import random

from discover_asia import JP_BALLS
from discover_west import AU_RULES, CA_RULES, US_RULES
from write_report import localized, name_for


WEEKLY_LABELS = {
    "en": "Weekly preview",
    "fr": "Aperçu de la semaine",
    "ko": "주간 추첨 예고",
    "ja": "今週の抽せんガイド",
    "ml": "ഈ ആഴ്ചയിലെ നറുക്കെടുപ്പ്",
}

SET_LABELS = {
    "en": ("Frequency mix", "Balanced mix", "Random example"),
    "fr": ("Mélange de fréquences", "Combinaison équilibrée", "Exemple aléatoire"),
    "ko": ("최근 빈도 조합", "균형 조합", "무작위 예시"),
    "ja": ("出現頻度の組み合わせ", "バランスの組み合わせ", "ランダムな例"),
}

SET_DESCRIPTIONS = {
    "en": (
        "Uses the most frequent main numbers in the observed window.",
        "Keeps the odd/even split and sum close to the observed range.",
        "Drawn uniformly from the full allowed number pool.",
    ),
    "fr": (
        "Utilise les numéros principaux les plus fréquents de la période observée.",
        "Reste proche de la répartition pair/impair et de la somme observées.",
        "Tirée uniformément parmi tous les numéros autorisés.",
    ),
    "ko": (
        "관찰한 회차에서 자주 나온 본번호를 반영했습니다.",
        "관찰한 회차의 홀짝 구성과 번호 합계에 가깝게 골랐습니다.",
        "허용된 번호 범위에서 균일하게 골랐습니다.",
    ),
    "ja": (
        "集計した回で出現回数が多い本数字を組み合わせました。",
        "集計した回の奇数・偶数の構成と合計に近づけました。",
        "対象の番号から一様に選んだ例です。",
    ),
}

DISCLAIMERS = {
    "en": "Example combinations based on past results. They do not predict a future draw or improve the chance of winning.",
    "fr": "Combinaisons données à titre d’exemple à partir des résultats passés. Elles ne prédisent pas le prochain tirage et n’augmentent pas les chances de gagner.",
    "ko": "과거 결과를 참고한 예시 조합입니다. 다음 추첨을 예측하거나 당첨 확률을 높이지 않습니다.",
    "ja": "過去の結果を参考にした組み合わせ例です。次回の結果を予測したり、当せん確率を高めたりするものではありません。",
}


def _rules(game):
    country, key = game["country"], game["gameKey"]
    if country == "us":
        _, main_count, main_max, extra_count, extra_max = US_RULES[key]
        same_pool = key == "ny-lotto"
    elif country == "ca":
        main_count, main_max, extra_count, extra_max = CA_RULES[key]
        same_pool = key != "daily-grand"
    elif country == "uk":
        main_count, main_max, extra_count, extra_max = {
            "lotto": (6, 59, 1, 59),
            "euromillions": (5, 50, 2, 12),
            "thunderball": (5, 39, 1, 14),
        }[key]
        same_pool = key == "lotto"
    elif country == "au":
        main_count, main_max, extra_count, extra_max = AU_RULES[game["archive"]]
        same_pool = key != "powerball"
    elif country == "kr":
        main_count, main_max, extra_count, extra_max, same_pool = 6, 45, 1, 45, True
    elif country == "jp":
        main_count, extra_count, main_max = JP_BALLS[game["archive"]]
        extra_max, same_pool = main_max, True
    else:
        raise ValueError("Ticket games do not have drawable number combinations")
    return main_count, main_max, extra_count, extra_max, same_pool


def _valid_balls(values, count, maximum):
    return (isinstance(values, list) and len(values) == count and
            all(type(number) is int and 1 <= number <= maximum for number in values) and
            len(set(values)) == count)


SLOT_ORDER = {"": 0, "midday": 1, "evening": 2}


def draw_order(row):
    return row["date"], SLOT_ORDER[row.get("drawSlot", "")]


def _validate(game, draws, week_start, target):
    if not isinstance(week_start, date) or week_start.weekday() != 0:
        raise ValueError("week_start must be the local Monday")
    if len(draws) < (2 if game["country"] == "in" else 3):
        raise ValueError("Not enough completed draws for a weekly comparison")
    dates = [date.fromisoformat(row["date"]) for row in draws]
    stamps = [draw_order(row) for row in draws]
    if stamps != sorted(set(stamps), reverse=True):
        raise ValueError("Draws must be newest first with no duplicate identity")
    if not week_start <= target.date <= week_start + timedelta(days=6):
        raise ValueError("The previewed draw must be inside this edition's local week")
    if ((draws[0]["date"], draws[0].get("drawSlot", "")) != target.previous or
            stamps[0] >= (target.date.isoformat(), SLOT_ORDER[target.slot])):
        raise ValueError("History must end at the completed draw immediately before the target")
    for row in draws:
        if not row.get("sourceUrl", "").startswith("https://"):
            raise ValueError("Each draw needs a verified HTTPS publisher URL")
        if game["country"] == "in":
            ticket = row.get("ticket", {})
            if (len(ticket.get("series", "")) != 2 or not ticket["series"].isalpha() or
                    not ticket["series"].isupper() or
                    len(ticket.get("number", "")) != 6 or not ticket["number"].isdigit()):
                raise ValueError("Kerala first-prize ticket must be hydrated from its PDF")
            continue
        rules = _rules(game)
        for result in row.get("rounds", []):
            if (not _valid_balls(result.get("main"), rules[0], rules[1]) or
                    not _valid_balls(result.get("extra"), rules[2], rules[3]) or
                    rules[4] and set(result["main"]) & set(result["extra"])):
                raise ValueError("Archived result does not follow this game's number rules")
        if not row.get("rounds"):
            raise ValueError("Archived result has no completed round")


def _lead(language, repeated, consecutive, hot, count):
    if repeated:
        number = ", ".join(map(str, repeated))
        return {
            "ko": f"최근 회차와 직전 회차에 공통으로 나온 본번호는 {number}입니다.",
            "ja": f"直近の本数字 {number} は前回にも出ています。",
            "fr": f"Les numéros principaux {number} figurent aussi dans le tirage précédent.",
            "en": f"The latest draw and the previous draw shared these main numbers: {number}.",
        }[language]
    if consecutive:
        pair = f"{consecutive[0]}–{consecutive[1]}"
        return {
            "ko": f"최근 본번호에 연속 번호 {pair}가 포함됐습니다.",
            "ja": f"直近の本数字には連続する {pair} が含まれています。",
            "fr": f"Le dernier tirage comprend deux numéros consécutifs : {pair}.",
            "en": f"The latest draw included a consecutive pair: {pair}.",
        }[language]
    number, hits = hot[0]["number"], hot[0]["count"]
    return {
        "ko": f"최근 {count}회에서 본번호 {number}가 {hits}회 나왔습니다.",
        "ja": f"直近{count}回では本数字 {number} が{hits}回出ています。",
        "fr": f"Sur les {count} derniers tirages, le numéro principal {number} est sorti {hits} fois.",
        "en": f"Main number {number} appeared {hits} times across the last {count} draws.",
    }[language]


def _sample_lines(game, week_start, stats, language):
    main_count, main_max, extra_count, extra_max, same_pool = _rules(game)
    seed = int.from_bytes(sha256(f"{game['country']}:{game['gameKey']}:{week_start}".encode()).digest()[:8], "big")
    rng = random.Random(seed)
    labels, descriptions = SET_LABELS[language], SET_DESCRIPTIONS[language]
    all_main = range(1, main_max + 1)
    frequency = stats["frequency"]
    newest_odd = stats["oddEven"]["odd"]
    average_sum = stats["sum"]["average"]

    hot = [entry["number"] for entry in stats["hot"][:2]]
    weighted = {number: frequency.get(number, 0) + 1 for number in all_main}

    def finish(main):
        # A bonus ball or supplementary drawn from the same pool is allocated
        # by the operator. Only separately selectable numbers belong on a line.
        extra = [] if same_pool else sorted(rng.sample(range(1, extra_max + 1), extra_count))
        return sorted(main), extra

    first = list(hot)
    while len(first) < main_count:
        pool = [number for number in all_main if number not in first]
        first.append(rng.choices(pool, weights=[weighted[n] for n in pool])[0])
    first = finish(first)

    # The best of a bounded sample remains an example, with no statistical edge.
    candidates = [rng.sample(all_main, main_count) for _ in range(180)]
    balanced = min(candidates, key=lambda line: (
        abs(sum(n % 2 for n in line) - newest_odd) * 8 +
        abs(sum(line) - average_sum), sorted(line)))
    balanced = finish(balanced)

    random_line = finish(rng.sample(all_main, main_count))
    lines = [first, balanced, random_line]
    # Repeated examples obscure the intended comparison between methods.
    for index in range(1, len(lines)):
        while any(lines[index][0] == previous[0] for previous in lines[:index]):
            lines[index] = finish(rng.sample(all_main, main_count))
    return [{"label": labels[i], "description": descriptions[i],
             "main": line[0], "extra": line[1]} for i, line in enumerate(lines)]


def _ball_report(game, draws, week_start, language):
    lang = language.split("-")[0]
    base = localized(game, language, draws)
    window = draws[:10]
    rows = [sorted(row["rounds"][0]["main"]) for row in window]
    frequency = Counter(number for line in rows for number in line)
    hot = [{"number": number, "count": hits} for number, hits in
           sorted(frequency.items(), key=lambda item: (-item[1], item[0]))[:6]]
    repeated = sorted(set(rows[0]) & set(rows[1]))
    consecutive = next(((a, b) for a, b in zip(rows[0], rows[0][1:]) if b == a + 1), None)
    sums = [sum(line) for line in rows]
    odd = sum(number % 2 for number in rows[0])
    stats = {
        "count": len(window), "from": window[-1]["date"], "to": window[0]["date"],
        "hot": hot, "frequency": dict(sorted(frequency.items())),
        "oddEven": {"odd": odd, "even": len(rows[0]) - odd},
        "overlap": {"count": len(repeated), "numbers": repeated},
        "sum": {"min": min(sums), "max": max(sums), "average": round(sum(sums) / len(sums), 1)},
    }
    if game['country'] == 'uk' and any(len(row['rounds']) > 1 for row in window):
        stats['roundNote'] = ('The historical statistics and example combinations use Round 1 '
                              'from each draw date. The historical comparison includes both rounds when published.')
    stats["lead"] = _lead(lang, repeated, consecutive, hot, len(window))
    if lang == "ko":
        section = f"최근 {len(window)}회 본번호의 출현 횟수와 직전 회차의 홀짝 구성, 합계를 비교했습니다. 아래 번호 조합은 과거 결과를 참고한 예시입니다."
        heading = "최근 추첨에서 보인 흐름"
    elif lang == "ja":
        section = f"直近{len(window)}回の本数字の出現回数と、前回との共通数字・奇数と偶数の構成を整理しました。以下は過去の結果を参考にした組み合わせ例です。"
        heading = "直近の結果から見えること"
    elif lang == "fr":
        section = f"Les fréquences des numéros principaux, la répartition pair/impair et les numéros communs aux deux derniers tirages sont calculés à partir de ces {len(window)} résultats. Les combinaisons ci-dessous sont des exemples tirés des données passées."
        heading = "Ce que montrent les tirages récents"
    else:
        section = f"The main-number frequencies, odd/even split and overlap with the previous draw come from these {len(window)} results. The combinations below are examples drawn from the past results."
        heading = "What the recent draws show"
    base.update(introEmphasis="", sections=[{"heading": heading, "text": section}],
                stats=stats, exampleSets=_sample_lines(game, week_start, stats, lang),
                disclaimer=DISCLAIMERS[lang])
    return base


def _ticket_report(game, draws):
    base = localized(game, "ml", draws)
    window = draws[:6]
    tickets = [{"date": row["date"], "drawNo": row["drawNo"],
                "series": row["ticket"]["series"], "number": row["ticket"]["number"],
                "last4": row["ticket"]["number"][-4:],
                "last2": row["ticket"]["number"][-2:]} for row in window]
    name = name_for(game, "ml")
    latest = tickets[0]
    lead = (f"{latest['date']}-ലെ {name} നറുക്കെടുപ്പിൽ ഒന്നാം സമ്മാനം ലഭിച്ചത് "
            f"{latest['series']} {latest['number']} എന്ന ടിക്കറ്റിനാണ്.")
    base.update(
        introEmphasis="",
        sections=[{"heading": "അടുത്ത കാലത്തെ ഫലങ്ങൾ",
                   "text": f"{tickets[-1]['date']} മുതൽ {latest['date']} വരെയുള്ള {len(tickets)} ഔദ്യോഗിക നറുക്കെടുപ്പുകളുടെ ഒന്നാം സമ്മാന ടിക്കറ്റ് വിവരങ്ങളാണ് താഴെ. അവസാന നാല് അക്കങ്ങൾ താരതമ്യം ചെയ്യാൻ കാണിച്ചിട്ടുണ്ട്."}],
        chart={"ticketRows": [{"label": row["drawNo"] + " · " + row["date"],
                               "series": row["series"], "number": row["number"]} for row in tickets]},
        stats={"count": len(tickets), "from": tickets[-1]["date"], "to": latest["date"],
               "lead": lead, "ticketSuffixes": tickets},
        exampleSets=[], disclaimer="",
    )
    return base


def _game_week_note(game, current, previous, language):
    key = game['gameKey']
    if key in ('powerball', 'lotto-649') and game['country'] in ('us', 'ca'):
        dated = []
        for row in reversed(current):
            extras = row['rounds'][0]['extra']
            if len(extras) != 1:
                return ''
            dated.append(f"{row['date']} ({extras[0]})")
        sequence = ', '.join(dated)
        if game['country'] == 'us':
            return f'The red Powerball came from a separate pool. Its draw dates and values were {sequence}.'
        if language == 'fr':
            return f'Voici les numéros complémentaires des tirages classiques de cette période passée, avec leur date : {sequence}.'
        return f'The bonus numbers for those completed Lotto 6/49 Classic Draws, by date, were {sequence}.'
    if game['country'] == 'uk' and key == 'lotto':
        pairs = [row for row in reversed(current) if len(row['rounds']) == 2]
        findings = []
        for row in pairs:
            shared = set(row['rounds'][0]['main']) & set(row['rounds'][1]['main'])
            result = ', '.join(map(str, sorted(shared))) or 'none'
            findings.append(f"{row['date']} ({result})")
        if findings:
            return 'Comparing Round 1 with Round 2 on the same date, these numbers appeared in both sets. ' + ' · '.join(findings) + '.'
    if game['country'] == 'kr' and key == 'lotto-645' and previous:
        bonus = current[0]['rounds'][0]['extra'][0]
        prior = previous[0]
        appeared = '나왔습니다' if bonus in prior['rounds'][0]['main'] else '나오지 않았습니다'
        return f"{current[0]['date']} 보너스 번호 {bonus}번은 직전 주 추첨({prior['date']})에서 본번호로 {appeared}."
    tiers = [next((t for t in row.get('prizeTiers', []) if t['tier'] == 1), {}) for row in current]
    if not all('winners' in tier for tier in tiers):
        return ''
    total = sum(tier['winners'] for tier in tiers)
    if game['country'] == 'jp':
        return f'この週に公表された1等の当せん口数は、{len(current)}回分の合計で{total:,}口でした。'
    if game['country'] == 'au':
        entries = 'entry' if total == 1 else 'entries'
        text = f'Across those completed draws, Lotterywest recorded {total:,} Division 1 winning {entries} nationally.'
        if total and all('waWinners' in tier for tier in tiers):
            wa_total = sum(t["waWinners"] for t in tiers)
            text += (f' Western Australia accounted for {wa_total:,}.' if wa_total else
                     ' No Division 1 winning entries were recorded in Western Australia.')
        return text
    return ''


def _week_story(game, draws, monday, language):
    """Compare the issue's calendar week with the preceding week, using every round."""
    start, end = monday.isoformat(), (monday + timedelta(days=6)).isoformat()
    previous_start = (monday - timedelta(days=7)).isoformat()
    current = [r for r in draws if start <= r['date'] <= end]
    previous = [r for r in draws if previous_start <= r['date'] < start]
    period = f'{start} – {end}'
    name = name_for(game, language)
    headings = {'en': f'{name} archive · {period}', 'fr': f'Archives du {name} · {period}',
                'ko': f'이전 추첨 기록 · {period}', 'ja': f'過去の抽せん記録 · {period}',
                'ml': f'മുൻ നറുക്കെടുപ്പുകളുടെ രേഖ · {period}'}
    paragraphs = []
    if not current:
        empty = {
            'en': f'The archive used for this issue contains no completed {name} draw dated {period}. The latest result available here is dated {draws[0]["date"]}.',
            'fr': f'Les archives consultées ne contiennent aucun tirage de {name} pour la période {period}. Le dernier résultat disponible date du {draws[0]["date"]}.',
            'ko': f'{period} 기간의 {name} 결과는 확인한 자료에 없습니다. 아래 통계에서 가장 최근 추첨일은 {draws[0]["date"]}입니다.',
            'ja': f'{period}の{name}の抽せん結果は、参照した資料には掲載されていません。下の集計で最も新しい抽せん日は{draws[0]["date"]}です。',
            'ml': f'{period} കാലയളവിലെ {name} ഫലം പരിശോധിച്ച രേഖകളിൽ ഇല്ല. ലഭ്യമായ ഏറ്റവും പുതിയ ഫലം {draws[0]["date"]} തീയതിയിലേതാണ്.',
        }
        paragraphs.append(empty[language])
    elif game['country'] == 'in':
        latest = current[0]
        ticket = latest['ticket']
        paragraphs.append(f"{period} കാലയളവിൽ {name} ഒന്നാം സമ്മാനത്തിന്റെ ഏറ്റവും പുതിയ ഔദ്യോഗിക രേഖ "
                          f"{latest['drawNo']} ({latest['date']}) ആണ്. ടിക്കറ്റ് {ticket['series']} {ticket['number']}.")
        if previous:
            prior = previous[0]
            old = prior['ticket']
            paragraphs.append(f"മുൻ ആഴ്ചയിലെ {prior['drawNo']} ({prior['date']}) ഫലപത്രത്തിൽ "
                              f"{old['series']} {old['number']} ആണ് ഒന്നാം സമ്മാന ടിക്കറ്റ്. "
                              "ഓരോ ടിക്കറ്റും അതത് നറുക്കെടുപ്പിന്റെ ഫലപത്രവുമായി ഒത്തുനോക്കണം.")
    else:
        rounds = [part['main'] for row in current for part in row['rounds']]
        seen = {n for part in rounds for n in part}
        sets = 'one completed set' if len(rounds) == 1 else f'all {len(rounds)} completed sets'
        lines = {
            'en': f'From {start} through {end}, {len(seen)} different main numbers appeared in the published {name} results. This counts {sets}, with bonus numbers excluded.',
            'fr': f'Du {start} au {end}, {len(seen)} numéros principaux différents figurent dans les résultats du {name}. Le calcul inclut toutes les combinaisons publiées ({len(rounds)}), hors numéros complémentaires.',
            'ko': f'{period}에 발표된 {name} 본번호는 중복을 빼면 {len(seen)}개입니다. 이 기간 추첨된 {len(rounds)}개 조합의 본번호만 셌습니다.',
            'ja': f'{period}の{name}では、重複を除くと{len(seen)}種類の本数字が出ました。対象は公表された{len(rounds)}組の本数字です。',
        }
        paragraphs.append(lines[language])
        if previous:
            previous_numbers = {n for row in previous for part in row['rounds'] for n in part['main']}
            shared = sorted(seen & previous_numbers)
            examples = ', '.join(map(str, shared[:5]))
            if len(shared) > 5:
                examples += ', …'
            detail = f' ({examples})' if examples else ''
            counts = {
                'en': f'Of those {len(seen)} numbers, {len(shared)} also appeared in the preceding week’s published sets{detail}.',
                'fr': f'Parmi ces {len(seen)} numéros, {len(shared)} figuraient aussi dans les tirages publiés la semaine précédente{detail}.',
                'ko': f'이 중 직전 주에도 나온 번호는 {len(shared)}개{detail}입니다.',
                'ja': f'このうち、前の週の抽せんにも出た本数字は{len(shared)}種類{detail}でした。',
            } if shared else {
                'en': 'None of those main numbers appeared in the preceding week’s published sets.',
                'fr': 'Aucun de ces numéros principaux ne figurait dans les tirages publiés la semaine précédente.',
                'ko': '이 기간 본번호 중 직전 주 본번호와 겹치는 숫자는 없었습니다.',
                'ja': '前の週の抽せんと共通する本数字はありませんでした。',
            }
            paragraphs.append(counts[language])
        observation = _game_week_note(game, current, previous, language)
        if observation:
            paragraphs.append(observation)
    evidence_rows = [*current, *previous] if current else draws[:1]
    seen_urls = set()
    sources = []
    for row in evidence_rows:
        if row['sourceUrl'] not in seen_urls:
            sources.append({'label': name + ' · ' + row['date'], 'url': row['sourceUrl']})
            seen_urls.add(row['sourceUrl'])
    return {'heading': headings[language], 'paragraphs': paragraphs, 'sources': sources}


def _preview_lead(game, language, week_start, target, stats, latest):
    start, end = week_start.isoformat(), (week_start + timedelta(days=6)).isoformat()
    day, name = target.date.isoformat(), name_for(game, language)
    serial = target.draw_no
    if game["country"] == "kr" and (not serial and str(latest.get("drawNo", "")).isascii()
            and str(latest.get("drawNo", "")).isdigit()
            and target.date - date.fromisoformat(latest["date"]) == timedelta(days=7)):
        serial = str(int(latest["drawNo"]) + 1)
    draw = day + (f" ({target.slot})" if target.slot else "")
    since, through, count = stats["from"], stats["to"], stats["count"]
    if language == "ml":
        issue = f" ({serial})" if serial else ""
        return (f"{name}{issue} | {day} നറുക്കെടുപ്പിനുള്ള പ്രതിവാര ഗൈഡ്",
                f"{start} മുതൽ {end} വരെയുള്ള ആഴ്ചയിൽ അടുത്ത {name}{issue} നറുക്കെടുപ്പ് {draw} തീയതിയിലാണ്. ഫലം വന്നാൽ ഏത് നറുക്കെടുപ്പ് നമ്പർ, "
                f"ടിക്കറ്റ് സീരീസ്, ആറക്ക നമ്പർ എന്നിവയാണ് ഒത്തുനോക്കേണ്ടത്? താഴെയുള്ള {count} ഫലങ്ങൾ "
                f"{since} മുതൽ {through} വരെയുള്ള പഴയ രേഖകളാണ്.")
    if language == "ko":
        issue = f" {serial}회" if serial else ""
        return (f"{day} {name}{issue} | 주간 추첨 예고",
                f"{start}~{end} 주간에 살펴볼 추첨일은 {draw}입니다. 추첨이 끝나면 지난 회차 본번호와 몇 개가 겹칠까요? "
                f"비교할 수 있도록 {since}부터 {through}까지 확정된 {count}회 결과를 모았습니다.")
    if language == "ja":
        issue = f" 第{serial}回" if serial else ""
        return (f"{day} {name}{issue}｜今週の抽せんガイド",
                f"{start}〜{end}の週に注目するのは、{draw}の{name}{issue}です。前回と共通する本数字はいくつ出るでしょうか。"
                f"結果が発表されたら照らし合わせられるよう、{since}から{through}までの過去{count}回をまとめました。")
    if language == "fr":
        return (f"{name} du {draw} | Tirage à suivre cette semaine",
                f"Du {start} au {end}, le prochain tirage à suivre est celui du {draw}. Combien de numéros principaux seront communs "
                f"avec le tirage précédent ? Voici les {count} résultats confirmés du {since} au {through} "
                "pour faire la comparaison une fois les résultats publiés.")
    question = {
        ("us", "powerball"): "Will any white balls repeat, and what will the separate red Powerball be?",
        ("ca", "lotto-649"): "Which main numbers will repeat from the last Classic Draw, and what will the bonus number be?",
        ("uk", "lotto"): "How many of the previous draw’s six main numbers will appear again?",
        ("au", "saturday-lotto"): "Which previous main numbers will repeat, and which numbers will be supplementaries?",
    }.get((game["country"], game["gameKey"]), "How many of the main numbers will also have appeared in the preceding draw?")
    return (f"{name} for {draw} | Weekly draw preview",
            f"For the week of {start} to {end}, the next featured draw is {draw}. {question} Compare the new result when it arrives "
            f"with the {count} completed draws from {since} to {through} below.")


def make_weekly_report(game, edition, draws, week_start, target, as_of):
    """Return a weekly brief for one country's selected game.

    ``draws`` are verified, newest-first archive rows. Kerala rows must first be
    hydrated from the published department PDF by ``discover_asia.hydrate``.
    """
    _validate(game, draws, week_start, target)
    if as_of.tzinfo is None or as_of >= target.cutoff:
        raise ValueError("The target draw must still be open when preparing its weekly preview")
    today = as_of.astimezone(target.cutoff.tzinfo).date()
    if date.fromisoformat(draws[0]["date"]) > today:
        raise ValueError("Completed history may not include a future date")
    past_monday = today - timedelta(days=today.weekday() + 7)
    country = game["country"]
    report = (_ticket_report(game, draws) if country == "in" else
              _ball_report(game, draws, week_start, edition["language"]))
    lang = edition["language"].split("-")[0]
    report["title"], report["intro"] = _preview_lead(game, lang, week_start, target, report["stats"], draws[0])
    report["weekStory"] = _week_story(game, draws, past_monday, lang)
    report.update(key=country, gameKey=game["gameKey"], date=target.date.isoformat(),
                  targetSlot=target.slot, latestSlot=draws[0].get("drawSlot", ""),
                  weekStart=week_start.isoformat(),
                  weekEnd=(week_start + timedelta(days=6)).isoformat(), scheduleSource=target.source,
                  newsThrough=(today - timedelta(days=1)).isoformat(),
                  newsFrom=(today - timedelta(days=7)).isoformat(),
                  weeklyId=f"atlas-{country}-weekly-preview-{week_start.isoformat()}",
                  labels=[country.upper(), WEEKLY_LABELS[lang]])
    if edition.get("also"):
        report["fr"] = _ball_report(game, draws, week_start, edition["also"])
        fr = report["fr"]
        fr["title"], fr["intro"] = _preview_lead(game, "fr", week_start, target, fr["stats"], draws[0])
        fr["weekStory"] = _week_story(game, draws, past_monday, "fr")
    # Every statistic above is calculated from this same bounded archive window.
    # Distinct URLs keep the article traceable to the official source documents.
    source_rows = draws[:6 if country == "in" else 10]
    seen = set()
    report["sources"] = []
    french_sources = []
    for row in source_rows:
        url = row["sourceUrl"]
        if url not in seen:
            report["sources"].append({"label": f"{name_for(game, edition['language'].split('-')[0])} · {row['date']}",
                                      "url": url})
            if "fr" in report:
                french_sources.append({"label": f"{name_for(game, 'fr')} · {row['date']}", "url": url})
            seen.add(url)
    if "fr" in report:
        report["fr"]["sources"] = french_sources
    return report
