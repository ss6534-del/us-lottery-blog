"""Guard weekly example sets and source-grounded comparisons."""

from datetime import date, datetime, timedelta, timezone
import json
from pathlib import Path
import unittest

from draw_calendar import DrawTarget
from weekly_model import make_weekly_report, _rules


HERE = Path(__file__).resolve().parent
CONFIG = json.loads((HERE / "games.json").read_text(encoding="utf-8"))
WEEK = date(2026, 11, 23)
NOW = datetime(2026, 11, 23, 12, tzinfo=timezone.utc)
SEEDS = {"us": "powerball", "ca": "lotto-649", "uk": "lotto",
         "au": "saturday-lotto", "in": "karunya", "kr": "lotto-645", "jp": "loto6"}


def selected(country):
    return next(game for game in CONFIG["games"]
                if game["country"] == country and game["gameKey"] == SEEDS[country])


def archive(game, count=5):
    if game["country"] == "in":
        return [{"date": (WEEK - timedelta(days=2 + i * 7)).isoformat(),
                 "drawNo": f"KR-{780-i}",
                 "sourceUrl": f"https://www.lotteryagent.kerala.gov.in/results/{i}",
                 "ticket": {"series": "AB", "number": f"{431120+i:06}"}}
                for i in range(count)]
    main_count, main_max, extra_count, extra_max, same_pool = _rules(game)
    records = []
    for i in range(count):
        main = sorted({(n + i * 3 - 1) % main_max + 1 for n in range(1, main_count + 1)})
        extra_pool = [n for n in range(1, extra_max + 1)
                      if not same_pool or n not in main]
        records.append({"date": (WEEK - timedelta(days=3 + i * 7)).isoformat(),
                        "sourceUrl": f"https://operator.example/results/{i}",
                        "rounds": [{"main": main, "extra": extra_pool[:extra_count]}]})
    return records


def make_brief(game, rows, *, previous=None, now=NOW):
    target = DrawTarget(WEEK + timedelta(days=5), "", NOW + timedelta(days=5),
                        (previous or rows[0]["date"], ""), "https://operator.example/schedule")
    return make_weekly_report(game, CONFIG["editions"][game["country"]], rows, WEEK, target, now)


class WeeklyModelTest(unittest.TestCase):
    def test_six_country_ball_examples_are_stable_and_legal(self):
        for country in ("us", "ca", "uk", "au", "kr", "jp"):
            with self.subTest(country=country):
                game = selected(country)
                draws = archive(game)
                report = make_brief(game, draws)
                self.assertEqual(report, make_brief(game, draws))
                self.assertEqual(report["weeklyId"], f"atlas-{country}-weekly-preview-2026-11-23")
                self.assertEqual(report["weekEnd"], "2026-11-29")
                self.assertIn("2026-11-28", report["intro"])
                self.assertEqual(report["stats"]["count"], 5)
                self.assertEqual(report["stats"]["overlap"]["numbers"],
                                 sorted(set(draws[0]["rounds"][0]["main"]) &
                                        set(draws[1]["rounds"][0]["main"])))
                main_count, main_max, extra_count, extra_max, same_pool = _rules(game)
                self.assertEqual(len(report["exampleSets"]), 3)
                for line in report["exampleSets"]:
                    self.assertEqual(len(line["main"]), main_count)
                    self.assertEqual(len(set(line["main"])), main_count)
                    self.assertTrue(all(1 <= n <= main_max for n in line["main"]))
                    self.assertEqual(len(line["extra"]), 0 if same_pool else extra_count)
                    self.assertTrue(all(1 <= n <= extra_max for n in line["extra"]))
                    if same_pool:
                        self.assertFalse(set(line["main"]) & set(line["extra"]))

    def test_kerala_uses_published_tickets_without_made_up_recommendations(self):
        game = selected("in")
        draws = archive(game)
        report = make_brief(game, draws)
        self.assertEqual(report["exampleSets"], [])
        self.assertEqual(report["chart"]["ticketRows"][0]["number"], "431120")
        self.assertEqual(report["stats"]["ticketSuffixes"][0]["last4"], "1120")

    def test_every_configured_game_uses_its_own_pick_rules_and_headline(self):
        for game in CONFIG["games"]:
            with self.subTest(game=game["gameKey"]):
                article = make_brief(game, archive(game))
                self.assertIn("2026-11-28", article["title"])
                if game["country"] == "in":
                    self.assertEqual(article["exampleSets"], [])
                    continue
                main_count, main_max, extra_count, extra_max, same_pool = _rules(game)
                for line in article["exampleSets"]:
                    self.assertEqual(len(line["main"]), main_count)
                    self.assertTrue(all(1 <= n <= main_max for n in line["main"]))
                    self.assertEqual(len(line["extra"]), 0 if same_pool else extra_count)
                    self.assertTrue(all(1 <= n <= extra_max for n in line["extra"]))

    def test_korean_round_number_is_tied_to_previous_confirmed_saturday(self):
        game = selected("kr")
        rows = archive(game)
        rows[0].update(drawNo="1251", date="2026-11-21")
        self.assertIn("1252회", make_brief(game, rows)["title"])
        rows[0]["date"] = "2026-11-20"
        self.assertNotIn("1252회", make_brief(game, rows)["title"])

    def test_canadian_french_and_duplicate_source_links(self):
        game = selected("ca")
        draws = archive(game)
        draws[1]["sourceUrl"] = draws[0]["sourceUrl"]
        report = make_brief(game, draws)
        self.assertIn("Tirage à suivre", report["fr"]["title"])
        self.assertIn("2026-11-28", report["fr"]["intro"])
        self.assertEqual(len(report["sources"]), 4)
        self.assertEqual(len(report["fr"]["sources"]), 4)

    def test_rejects_stale_or_incomplete_results(self):
        game = selected("kr")
        rows = archive(game)
        with self.assertRaisesRegex(ValueError, "Not enough"):
            make_brief(game, rows[:2])
        with self.assertRaisesRegex(ValueError, "immediately before"):
            make_brief(game, rows, previous="2026-11-21")
        with self.assertRaisesRegex(ValueError, "still be open"):
            make_brief(game, rows, now=NOW + timedelta(days=5))
        rows[0]["date"] = "2026-11-26"
        with self.assertRaisesRegex(ValueError, "future date"):
            make_brief(game, rows)

    def test_issue_week_includes_all_uk_rounds_and_only_its_calendar_dates(self):
        game = selected('uk')
        rows = archive(game)
        rows[0]['rounds'].append({'main': [1, 9, 10, 11, 12, 13], 'extra': [55]})
        story = make_brief(game, rows)['weekStory']
        text = ' '.join(story['paragraphs'])
        self.assertIn('11 different main numbers', text)
        self.assertIn('all 2 completed sets', text)
        self.assertIn('2026-11-20 (1)', text)
        self.assertEqual({r['url'] for r in story['sources']},
                         {r['sourceUrl'] for r in rows[:2]})
        prior_only = make_brief(game, rows[1:])['weekStory']
        self.assertIn('no completed', prior_only['paragraphs'][0])
        self.assertEqual(len(prior_only['sources']), 1)

    def test_prize_claims_need_complete_counts_for_issue_week(self):
        game = selected('au')
        rows = archive(game)
        rows[1]['date'] = '2026-11-16'
        tier = {'tier': 1, 'winners': 3, 'waWinners': 1, 'currency':'AUD'}
        rows[0]['prizeTiers'] = [tier]
        def paragraphs():
            return ' '.join(make_brief(game, rows)['weekStory']['paragraphs'])
        self.assertNotIn('winning entries nationally', paragraphs())
        rows[1]['prizeTiers'] = [{'tier':1,'winners':0,'currency':'AUD'}]
        self.assertIn('3 Division 1 winning entries nationally', paragraphs())
        self.assertNotIn('Western Australia accounted', paragraphs())
        rows[1]['prizeTiers'][0]['waWinners'] = 0
        self.assertIn('Western Australia accounted for 1', paragraphs())


if __name__ == "__main__":
    unittest.main()
