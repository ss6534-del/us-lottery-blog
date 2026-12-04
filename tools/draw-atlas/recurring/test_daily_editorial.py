import json
from pathlib import Path
import unittest

from daily_editorial import prize_section
from write_report import make_report


CONFIG = json.loads(Path(__file__).with_name("games.json").read_text(encoding="utf-8"))


def event(day, number, main, extra, **other):
    return {"drawNo": str(number), "date": day, "rounds": [{"main": main, "extra": extra}],
            "sourceUrl": f"https://example.org/{number}", **other}


def report(country, key, draws):
    game = next(g for g in CONFIG["games"] if (g["country"], g["gameKey"]) == (country, key))
    return make_report(game, CONFIG["editions"][country], draws)


def detail(article):
    return " ".join(s["text"] for s in article["editorialSections"])


class DailyEditorialTests(unittest.TestCase):
    def test_kr_returns_pair_and_streak_exclude_bonus(self):
        draws = [
            event("2026-11-28", 1252, [9, 19, 23, 28, 33, 44], [43]),
            event("2026-11-21", 1251, [14, 18, 19, 29, 40, 45], [1]),
            event("2026-11-14", 1250, [1, 5, 18, 23, 27, 28], [8]),
        ]
        article = report("kr", "lotto-645", draws)
        self.assertIn("19, 2회 연속", article["title"])
        self.assertIn("23·28, 한 회 쉬고 다시", article["title"])
        self.assertIn("최근 확인한 3회", detail(article))
        self.assertIn("보너스 43", detail(article))
        self.assertIn("서로 이웃한 숫자는 없습니다", detail(article))
        visual = article["chart"]["editorial"]
        self.assertEqual(visual["pair"], [23, 28])
        self.assertEqual([r["drawNo"] for r in visual["timeline"]], ["1250", "1251", "1252"])
        self.assertNotIn(43, visual["timeline"][-1]["numbers"])

    def test_gap_does_not_turn_into_invented_consecutive_rounds(self):
        draws = [event("2026-11-28", 1252, [1,2,3,4,5,6], [7]),
                 event("2026-11-14", 1250, [1,8,9,10,11,12], [13])]
        article = report("kr", "lotto-645", draws)
        self.assertNotIn("연속", article["title"])
        self.assertNotIn("한 회 쉬고", article["title"])
        self.assertEqual(article["chart"]["editorial"]["pair"], [])

    def test_us_take5_keeps_slots_on_both_sides(self):
        draws = [event("2026-12-02", 2, [9,15,19,24,27], [], drawSlot="evening"),
                 event("2026-12-02", 1, [4,9,10,16,23], [], drawSlot="midday")]
        article = report("us", "take-5", draws)
        self.assertIn("2026-12-02 Evening", article["title"])
        self.assertIn("9 was the only", article["title"])
        self.assertIn("2026-12-02 Midday", detail(article))
        self.assertIn("2026-12-02 Evening", detail(article))
        self.assertEqual(article["drawSlot"], "evening")

    def test_canada_role_change_but_not_between_separate_pools(self):
        draws = [event("2026-12-03", 2, [2,8,9,10,11,27], [13]),
                 event("2026-11-26", 1, [3,12,13,14,15,16], [2])]
        article = report("ca", "lotto-649", draws)
        self.assertIn("From bonus to main: 2", article["title"])
        self.assertIn("Le 2 passe du complémentaire", article["fr"]["title"])
        self.assertIn("Le 13, numéro principal", detail(article["fr"]))
        grand = report("ca", "daily-grand", [
            event("2026-12-03", 2, [2,8,9,10,11], [3]),
            event("2026-11-30", 1, [3,12,13,14,15], [2])])
        self.assertNotIn("From bonus to main", grand["title"])
        self.assertIn("tiré séparément", detail(grand["fr"]))

    def test_uk_stars_and_second_round_stay_separate(self):
        draws = [event("2026-12-01", 3, [1,2,3,4,5], [8,12]),
                 event("2026-11-27", 2, [6,7,8,9,10], [8,11])]
        euro = report("uk", "euromillions", draws)
        self.assertIn("Lucky Star 8 appeared again", euro["title"])
        self.assertIn("None of the main numbers", detail(euro))
        for e in draws:
            e["rounds"].append({"main": [8, 11, 12, 13, 14, 15], "extra": [1]})
        lotto = report("uk", "lotto", draws)
        self.assertIn("Round 1", lotto["title"])
        self.assertEqual(len(lotto["chart"]["rows"]), 4)

    def test_au_supplementaries_and_confirmed_wa_share(self):
        draws = [event("2026-12-02", 4789, [2,13,20,22,27,43], [26,31]),
                 event("2026-11-30", 4788, [1,23,25,26,29,30], [10,27])]
        result = report("au", "weekday-windfall", draws)
        self.assertIn("From supplementary to main: 27", result["title"])
        self.assertIn("new supplementary numbers: 26", detail(result))
        self.assertNotIn("Division 1", detail(result))
        tier = {"tier": 1, "winners": 5, "waWinners": 1, "prizePerWinner": "1967052.15", "currency": "AUD"}
        awards = prize_section("au", {"prizeTiers": [tier]})["text"]
        self.assertIn("1 of the 5", awards)
        self.assertIn("A$1,967,052.15", awards)

    def test_japan_includes_only_current_official_prize_and_rollover(self):
        tier = {"tier": 1, "currency": "JPY", "winners": 8, "prizePerWinner": "19698700"}
        draws = [event("2026-12-01", 1415, [13,14,22,24,31], [30], prizeTiers=[tier]),
                 event("2026-11-24", 1414, [2,10,11,24,31], [15], carryoverYen=999)]
        result = report("jp", "mini-loto", draws)
        self.assertIn("24・31", result["title"])
        self.assertIn("8口", detail(result))
        self.assertIn("19,698,700円", detail(result))
        self.assertNotIn("999", detail(result))
        self.assertIn("該当なし", prize_section("jp", {"prizeTiers": [{"tier": 1, "currency":"JPY", "winners":0}],
                                                    "carryoverYen":100000})["text"])

    def test_kerala_checks_full_ticket_and_preserves_zeroes(self):
        def ticket(day, draw, series, digits):
            return {"date": day, "drawNo": draw, "ticket":{"series":series, "number":digits},
                    "sourceUrl":"https://example.org/" + draw}
        rows = [ticket("2026-12-02", "DL-80", "DX", "036197"), ticket("2026-11-25", "DL-79", "DC", "304023")]
        article = report("in", "dhanalekshmi", rows)
        for s in ("DX 036197", "DL-80", "ഒന്നാം സമ്മാനം"):
            self.assertIn(s, article["title"])
        self.assertIn("6197", detail(article))
        self.assertIn("DC 304023", detail(article))
        for bad in ("36197", "03619a", "０３６１９７"):
            rows[0]["ticket"]["number"] = bad
            with self.assertRaises(ValueError):
                report("in", "dhanalekshmi", rows)


if __name__ == "__main__":
    unittest.main()
