"""Write the daily lead from the actual draw and a bounded, same-game comparison."""

from decimal import Decimal
from itertools import combinations
import re


def display(values, separator=", "):
    return separator.join(str(n) for n in sorted(values))


def section(heading, text):
    return {"heading": heading, "text": text}


def last_draws_note(draws, french):
    """Highlight members of the current line, with both the count and its denominator."""
    if len(draws) < 3:
        return ""
    sets = [main_numbers(event) for event in draws]
    counts = {n: sum(n in line for line in sets) for n in sets[0]}
    peak = max(counts.values())
    leaders = [n for n, count in counts.items() if count == peak]
    fresh = sorted(n for n, count in counts.items() if count == 1)
    if fresh:
        if french:
            return (f" Parmi les numéros du jour, voici ceux qui manquaient aux "
                    f"{len(draws) - 1} tirages précédents examinés : {display(fresh)}.")
        return f" Absent from all {len(draws) - 1} earlier main lines in this comparison: {display(fresh)}."
    if french:
        return (f" Le total le plus élevé parmi les numéros du jour est de {peak} présences "
                f"en {len(draws)} tirages examinés, pour {display(leaders)}.")
    return (f" Counting the latest line as well, the highest tally among today's numbers was "
            f"{peak} in {len(draws)} draws, reached by {display(leaders)}.")


def main_numbers(event):
    # When an operator publishes two draws that night, compare like rounds only.
    return set(event["rounds"][0]["main"])


def draw_label(event):
    return " ".join(filter(None, (event["date"], event.get("drawSlot", "").title())))


def national_neighbours(draws):
    """KR and JP draw IDs are sequential within each game."""
    ids = [str(event.get("drawNo", "")) for event in draws]
    return all(s.isascii() and s.isdigit() for s in ids) and all(
        int(a) == int(b) + 1 for a, b in zip(ids, ids[1:]))


def korean(report, draws):
    current, previous = draws[:2]
    sets = [main_numbers(event) for event in draws]
    latest, prior = sets[:2]
    earlier = sets[2] if len(sets) >= 3 else set()
    shared = latest & prior
    returning = (latest - prior) & earlier
    close = national_neighbours(draws[:2])
    returned_after_one = bool(returning) and national_neighbours(draws[:3])
    serial = current["drawNo"]
    if shared:
        change = (display(shared, "·") + " 연속 등장" if close else display(shared, "·") + " 다시 등장")
        if len(shared) == 1 and close:
            number, = shared
            run = 2
            for i in range(2, len(sets)):
                if number not in sets[i] or not national_neighbours(draws[i - 1:i + 1]):
                    break
                run += 1
            change = f"{number}, {run}회 연속" if run < len(sets) else f"{number}, 확인한 {run}회 모두 등장"
    else:
        change = f"{previous['drawNo']}회와 겹치는 본번호 0개"
    if returned_after_one:
        change += f"… {display(returning, '·')}, 한 회 쉬고 다시"
    report["title"] = f"{report['game']} {serial}회 | {change}"
    overlap = (f"{previous['drawNo']}회와 이번 회차에 모두 나온 본번호는 {display(shared, '·')}입니다."
               if shared else f"{previous['drawNo']}회 본번호 여섯 개가 이번에는 모두 바뀌었습니다.")
    if returning:
        overlap += (f" {draws[2]['drawNo']}회 본번호 가운데 {display(returning, '·')} 역시 이번에 다시 등장했습니다."
                    f" {previous['drawNo']}회에는 볼 수 없었던 번호입니다.")
    sections = [section("앞선 회차와 겹친 번호", overlap)]

    # Give priority to a returning pair, then to the best-supported pair.
    # Equal support is resolved by the numeric pair for reproducible editions.
    pairs = list(combinations(sorted(latest), 2))
    support = {p: [i for i, numbers in enumerate(sets) if set(p) <= numbers] for p in pairs}
    candidates = [p for p in pairs if len(support[p]) >= 2]
    pair = min(candidates, key=lambda p: (-int(set(p) <= returning), -len(support[p]), p)) if candidates else ()
    if pair:
        labels = "·".join(str(draws[i]["drawNo"]) for i in reversed(support[pair]))
        pair_text = (f"최근 확인한 {len(draws)}회 가운데 {pair[0]}·{pair[1]} 조합은 {len(support[pair])}번 "
                     f"나왔습니다. 해당 회차는 {labels}회입니다.")
        alone = [event for event, numbers in zip(reversed(draws), reversed(sets)) if len(set(pair) & numbers) == 1]
        if len(alone) == 1:
            solo, = set(pair) & main_numbers(alone[0])
            pair_text += f" {alone[0]['drawNo']}회에는 둘 중 {solo}만 뽑혔습니다."
        sections.append(section("두 번호가 함께 나온 회차", pair_text + " 보너스는 집계에서 제외했습니다."))
    ordered = sorted(latest)
    neighbours = ["·".join(map(str, (a, b))) for a, b in zip(ordered, ordered[1:]) if b == a + 1]
    top_band = [n for n in ordered if n >= 40]
    spread = (f"이번 본번호에서 연속한 두 수는 {', '.join(neighbours)}입니다." if neighbours
              else "이번 본번호 여섯 개 중 서로 이웃한 숫자는 없습니다.")
    if top_band:
        spread += f" 40 이상인 본번호는 {display(top_band, '·')}입니다."
    bonus = current["rounds"][0]["extra"]
    if bonus and any(abs(bonus[0] - n) == 1 for n in latest):
        spread += f" 보너스 {bonus[0]} 바로 옆에 본번호가 있지만, 본번호끼리의 연번을 셀 때는 따로 봅니다."
    sections.append(section("1부터 45까지의 분포", spread))
    report["editorialSections"] = sections
    report["chart"]["editorial"] = {
        "mainMax": 45, "current": ordered, "previous": sorted(prior), "twoBack": sorted(earlier),
        "pair": list(pair),
        "timeline": [{"drawNo": str(event["drawNo"]), "date": event["date"],
                      "numbers": sorted(main_numbers(event))} for event in reversed(draws)],
    }


def japanese(report, draws):
    current, prior = draws[:2]
    latest, older = map(main_numbers, (current, prior))
    repeats = latest & older
    label = f"第{current['drawNo']}回"
    report["title"] = (f"{report['game']} {label}｜{display(repeats, '・')}が再び本数字に" if repeats
                       else f"{report['game']} {label}｜前回との重複はゼロ、本数字はすべて入れ替わり")
    comparison = (f"第{prior['drawNo']}回と今回の両方に入った本数字は{display(repeats, '・')}でした。" if repeats
                  else f"第{prior['drawNo']}回の本数字は、今回の本数字には一つも入りませんでした。")
    if len(draws) > 2:
        returned = (latest - older) & main_numbers(draws[2])
        if returned:
            comparison += f" {display(returned, '・')}は第{draws[2]['drawNo']}回にも出ており、第{prior['drawNo']}回には出ていません。"
    report["editorialSections"] = [section("前の回から残った数字", comparison)]
    bonuses = current["rounds"][0]["extra"]
    previous_bonuses = set(prior["rounds"][0]["extra"])
    promoted = latest & previous_bonuses
    previous_mains = set(bonuses) & older
    text = f"今回のボーナス数字は{display(bonuses, '・')}です。"
    if promoted:
        text += f" 前回ボーナスだった{display(promoted, '・')}は、今回は本数字に入りました。"
    if previous_mains:
        text += f" {display(previous_mains, '・')}は前回の本数字から今回のボーナス数字に移りました。"
    if not promoted and not previous_mains:
        ordered = sorted(latest)
        neighbours = [(a, b) for a, b in zip(ordered, ordered[1:]) if b == a + 1]
        if neighbours:
            text += " 本数字だけを並べると、" + "、".join(f"{a}と{b}" for a, b in neighbours) + "が連番です。"
        else:
            text += f" 最小の{ordered[0]}から最大の{ordered[-1]}まで、本数字に連番はありませんでした。"
    report["editorialSections"].append(section("本数字とボーナスの内訳", text))


def indian(report, draws):
    for row in draws[:2]:
        ticket = row["ticket"]
        if (not isinstance(ticket["number"], str) or not re.fullmatch(r"[0-9]{6}", ticket["number"])
                or not isinstance(ticket["series"], str) or not re.fullmatch(r"[A-Z]{2}", ticket["series"])):
            raise ValueError("First-prize ticket needs a two-letter series and six digits")
    current, prior = draws[:2]
    series, digits = current["ticket"]["series"], current["ticket"]["number"]
    old = prior["ticket"]
    report["title"] = f"{report['game']} {current['drawNo']} ഫലം | ഒന്നാം സമ്മാനം {series} {digits}"
    report["editorialSections"] = [
        section("ടിക്കറ്റ് എങ്ങനെ പരിശോധിക്കാം?", f"ടിക്കറ്റിലെ നറുക്കെടുപ്പ് നമ്പർ {current['drawNo']} ആണെന്ന് ആദ്യം ഉറപ്പാക്കുക. "
                f"ഒന്നാം സമ്മാനത്തിന് സീരീസ് {series} എന്നതും ആറക്ക നമ്പർ {digits} എന്നതും കൃത്യമായി പൊരുത്തപ്പെടണം. "
                f"അവസാന നാല് അക്കങ്ങൾ {digits[-4:]} മാത്രം ഒത്താൽ ഒന്നാം സമ്മാനം ഉറപ്പിക്കാനാവില്ല."),
        section("കഴിഞ്ഞ നറുക്കെടുപ്പിലെ ടിക്കറ്റ്", f"{prior['date']}-ലെ {prior['drawNo']} നറുക്കെടുപ്പിൽ ഒന്നാം സമ്മാനം "
                f"{old['series']} {old['number']} എന്ന ടിക്കറ്റിനായിരുന്നു. മറ്റ് സമ്മാനങ്ങൾ പരിശോധിക്കാൻ "
                "താഴെ നൽകിയിരിക്കുന്ന ഔദ്യോഗിക ഫലപത്രത്തിൽ അതത് സമ്മാനത്തിന്റെ പട്ടിക നോക്കുക."),
    ]


def western(report, game, draws, french):
    current, previous = draws[:2]
    latest, prior = map(main_numbers, (current, previous))
    date = current["date"]
    previous_label = draw_label(previous)
    shared = latest & prior
    game_key = game["gameKey"]
    double = any(len(event["rounds"]) > 1 for event in draws[:2])
    context = "Round 1 " if double else ""
    current_name = report["game"]
    extra = set(current["rounds"][0]["extra"])
    old_extra = set(previous["rounds"][0]["extra"])
    marker = report["chart"]["extraLabel"]
    same_pool = game_key in {"lotto-649", "lotto-max", "ny-lotto", "lotto", "saturday-lotto", "weekday-windfall"}
    promoted = latest & old_extra if same_pool else set()
    demoted = extra & prior if same_pool else set()
    consecutive = [(a, b) for a, b in zip(sorted(latest), sorted(latest)[1:]) if b == a + 1]
    if french:
        if promoted:
            hook = f"Le {display(promoted)} passe du complémentaire aux numéros principaux"
        elif demoted:
            hook = f"Le {display(demoted)} devient le numéro complémentaire"
        elif shared:
            hook = f"De nouveau parmi les numéros principaux : {display(shared)}"
        elif extra & old_extra:
            hook = f"{marker} inchangé : {display(extra & old_extra)}"
        else:
            hook = "Les numéros principaux ont tous changé"
        report["title"] = f"{current_name} du {date} | {hook}"
        summary = (f"Numéros principaux communs aux tirages du {previous_label} et du {date} : {display(shared)}."
                   if shared else f"Aucun numéro principal du {previous_label} ne figure dans le tirage du {date}.")
        summary += last_draws_note(draws, french=True)
        sections = [section("Que reste-t-il du tirage précédent ?", summary)]
        roles = []
        if promoted:
            roles.append(f"Le {display(promoted)} était le complémentaire du {previous_label}. Cette fois, il figure parmi les numéros principaux.")
        if demoted:
            roles.append(f"Le {display(demoted)}, numéro principal du tirage précédent, est cette fois le complémentaire.")
        if not roles:
            roles.append(f"{marker} du {date} : {display(extra)}. Au tirage précédent : {display(old_extra)}.")
            if game_key == "daily-grand":
                roles.append("Le grand numéro est tiré séparément des cinq numéros principaux.")
        sections.append(section("Le rôle du numéro supplémentaire", " ".join(roles)))
    else:
        n_shared = len(shared)
        supplemental = game_key in {"saturday-lotto", "weekday-windfall"}
        bonus_role = "supplementary" if supplemental else "bonus"
        if promoted:
            hook = f"From {bonus_role} to main: {display(promoted)}"
        elif demoted:
            hook = f"From main to {bonus_role}: {display(demoted)}"
        elif game_key == "euromillions" and extra & old_extra:
            repeat_stars = extra & old_extra
            hook = ("Both Lucky Stars repeated" if len(repeat_stars) == 2
                    else f"Lucky Star {display(repeat_stars)} appeared again")
        elif n_shared == 1:
            hook = f"{display(shared)} was the only returning main number"
        elif n_shared:
            hook = f"{n_shared} main numbers carried over"
        elif extra & old_extra:
            hook = f"{marker} {display(extra & old_extra)} repeated as the main numbers changed"
        elif consecutive:
            a, b = consecutive[0]
            hook = f"{a} and {b} landed side by side"
        else:
            hook = f"All {len(latest)} main numbers changed"
        prefix = f"{context.strip()} | " if double else ""
        report["title"] = f"{current_name}, {draw_label(current)} | {prefix}{hook}"
        if n_shared > 1:
            summary = f"The {context}main numbers common to {previous_label} and {draw_label(current)} were {display(shared)}."
        elif n_shared:
            summary = f"Only {display(shared)} appeared among the {context}main numbers on both {previous_label} and {draw_label(current)}."
        else:
            summary = f"None of the {context}main numbers from {previous_label} appeared in the {draw_label(current)} main line."
        if len(draws) >= 3:
            earlier = draws[2]
            returned = (latest - prior) & main_numbers(earlier)
            if returned:
                summary += f" Back from {draw_label(earlier)}, after missing {previous_label}: {display(returned)}."
            else:
                summary += last_draws_note(draws, french=False)
        sections = [section("What carried over?", summary)]
        if extra:
            roles = []
            if promoted:
                roles.append(f"From the {previous_label} {bonus_role} numbers into the new {context}main line: {display(promoted)}.")
            if demoted:
                roles.append(f"From the {previous_label} {context}main line into the new {bonus_role} numbers: {display(demoted)}.")
            if not roles:
                roles.append(f"{context}{marker} on {draw_label(current)}: {display(extra)}. On {previous_label}: {display(old_extra)}.")
                if not same_pool:
                    roles.append(f"The comparison above counts only the {len(latest)} main numbers from each draw.")
            sections.append(section(f"Following the {marker.lower()}", " ".join(roles)))
        else:
            ordered = sorted(latest)
            neighbours = ", ".join(f"{a}–{b}" for a, b in consecutive)
            span = f"The lowest number was {ordered[0]} and the highest was {ordered[-1]}."
            span += (f" Adjacent pairs in the line: {neighbours}." if neighbours
                     else " No two numbers in this line were consecutive.")
            sections.append(section("Inside the five-number line", span))
    report["editorialSections"] = sections


def prize_section(country, event):
    if country not in {"au", "jp"}:
        return None
    japanese_edition = country == "jp"
    currency = "JPY" if japanese_edition else "AUD"
    top = next((tier for tier in event.get("prizeTiers", [])
                if tier.get("tier") == 1 and tier.get("currency") == currency), {})
    winners = top.get("winners")
    amount = top.get("prizePerWinner")
    payout = None
    if isinstance(amount, str) and re.fullmatch(r"[0-9]+(?:\.[0-9]{1,2})?", amount):
        payout = Decimal(amount)
    parts = []
    if type(winners) is int and winners >= 0:
        if japanese_edition:
            parts.append(f"この回の1等は{winners:,}口でした。" if winners else "この回の1等は該当なしでした。")
        else:
            parts.append(f"Division 1 recorded {winners:,} winning " + ("entry" if winners == 1 else "entries") + " nationally.")
            wa = top.get("waWinners")
            if type(wa) is int and 0 <= wa <= winners and winners > 0:
                parts.append(f"Western Australia accounted for {wa:,} of the {winners:,}.")
    if payout is not None and payout > 0 and winners != 0:
        parts.append(f"1口あたりの当せん金は{payout:,.0f}円です。" if japanese_edition
                     else f"The prize per winning Division 1 entry was A${payout:,.2f}.")
    carry = event.get("carryoverYen")
    if japanese_edition and type(carry) is int and carry >= 0:
        parts.append(f"次回へのキャリーオーバーは{carry:,}円です。" if carry else "次回へのキャリーオーバーはありません。")
    if parts:
        return section("1等と繰越金" if japanese_edition else "Division 1 across Australia", " ".join(parts))
    return None


def enrich_daily(report, game, draws):
    draws = draws[:10]
    country = game["country"]
    if country == "kr":
        korean(report, draws)
    elif country == "jp":
        japanese(report, draws)
    elif country == "in":
        indian(report, draws)
    else:
        western(report, game, draws, report["language"].startswith("fr"))
    award = prize_section(country, draws[0])
    if award:
        report["editorialSections"].append(award)
    return report
