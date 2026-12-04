import json
import unittest
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch
from zoneinfo import ZoneInfo

from draw_calendar import next_target, REGULAR, UK_GAMES, RAKUTEN


UTC = timezone.utc


def game(country, key, archive=None):
    return {"country": country, "gameKey": key, "archive": archive or key}


class ScheduleTests(unittest.TestCase):
    def test_regular_schedule_deadlines_and_prior_draws(self):
        friday = datetime(2026, 12, 4, 4, tzinfo=UTC)  # Thursday 23:00 in New York.
        expected = {
            ("us", "powerball"): ("05", "02"), ("us", "mega-millions"): ("04", "01"),
            ("us", "ny-lotto"): ("05", "02"), ("us", "millionaire-for-life"): ("04", "03"),
            ("us", "take-5"): ("04", "03"), ("ca", "lotto-649"): ("05", "02"),
            ("ca", "lotto-max"): ("04", "01"), ("ca", "daily-grand"): ("07", "03"),
            ("kr", "lotto-645"): ("05", "28"),
        }
        self.assertEqual(set(expected), set(REGULAR))
        for (country, key), (target, previous) in expected.items():
            with self.subTest(country=country, game=key):
                t = next_target(game(country, key), friday)
                self.assertEqual((t.stamp[0][-2:], t.previous[0][-2:]), (target, previous))
                self.assertGreater(t.cutoff, friday)
        with self.assertRaisesRegex(ValueError, "timezone"):
            next_target(game("ca", "lotto-max"), friday.replace(tzinfo=None))

    def test_take5_distinguishes_both_slots_and_rolls_at_each_cutoff(self):
        ny = ZoneInfo("America/New_York")
        g = game("us", "take-5")
        cases = [
            (14, 14, "2026-12-04", "midday", ("2026-12-03", "evening")),
            (14, 15, "2026-12-04", "evening", ("2026-12-04", "midday")),
            (22, 20, "2026-12-05", "midday", ("2026-12-04", "evening")),
        ]
        for hour, minute, day, slot, prev in cases:
            at = datetime(2026, 12, 4, hour, minute, tzinfo=ny)
            t = next_target(g, at)
            self.assertEqual((t.stamp, t.previous), ((day, slot), prev))

    def test_local_day_across_year_end_and_summer_time(self):
        utc = datetime(2027, 1, 1, 4, 30, tzinfo=UTC)
        e = next_target(game("us", "millionaire-for-life"), utc)
        self.assertEqual((e.date, e.previous[0]), (date(2027, 1, 1), "2026-12-31"))
        t = next_target(game("us", "take-5"), datetime(2026, 3, 8, 15, tzinfo=UTC))
        self.assertEqual(t.cutoff.astimezone(UTC).hour, 18)
        t = next_target(game("us", "take-5"), datetime(2026, 11, 1, 15, tzinfo=UTC))
        self.assertEqual(t.cutoff.astimezone(UTC).hour, 19)

    def test_rakuten_uses_announced_issue_and_previous_result_across_new_year(self):
        card = ('<div class="purchase-item purchase-loto7"><div class="purchase-header">'
                '<p>毎週金曜日が抽せん日</p><p>第0710回 2027年01月08日(金)<br>18:20締切</p></div></div>')
        source = [{"drawNo": "709", "date": "2026-12-25"}]
        g = game("jp", "loto7")
        with (patch("draw_calendar._schedule_page", return_value=card),
              patch("draw_calendar.discover_asia._japan", return_value=source)):
            t = next_target(g, datetime(2026, 12, 30, tzinfo=UTC))
            self.assertEqual((t.stamp, t.previous, t.draw_no, t.source),
                             (("2027-01-08", ""), ("2026-12-25", ""), "710", RAKUTEN))
            self.assertIsNone(next_target(g, t.cutoff))

    def test_kerala_postponement_is_read_from_its_own_schedule(self):
        table = ('<table><tr><th>Sl No</th><th>Lottery</th><th>Draw Date and Time</th>'
                 '<th>Draw Venue</th></tr><tr><td>1</td><td>OTHER (SS-549)</td>'
                 '<td>04-12-2026 3:00 PM</td><td>X</td></tr><tr><td>2</td>'
                 '<td>SUVARNA KERALAM (SK-80)</td><td>06-12-2026 2:00 PM</td><td>X</td></tr></table>')
        now = datetime(2026, 12, 3, tzinfo=UTC)
        index = [(date(2026, 11, 27), "SK", "SK-79", "x")]
        g = game("in", "suvarna-keralam", "SK")
        with (patch("draw_calendar._schedule_page", return_value=table),
              patch("draw_calendar.discover_asia._kerala_index", return_value=index) as get_index):
            t = next_target(g, now)
            self.assertEqual((t.date, t.previous, t.cutoff.hour, t.draw_no),
                             (date(2026, 12, 6), ("2026-11-27", ""), 14, "SK-80"))
            self.assertIsNone(next_target(g, t.cutoff))
            get_index.return_value = []
            self.assertIsNone(next_target(g, now))

    def test_uk_uses_published_deadline_and_game_id(self):
        for key, (gid, _) in UK_GAMES.items():
            page = {"gameId": gid, "drawDate": "2026-07-08T19:00:00Z",
                    "sellEndDate": "2026-07-08T18:30:00Z", "nextDrawNo": 3050}
            data = '"gameData":' + json.dumps(page, separators=(",", ":"))
            with patch("draw_calendar._schedule_page", return_value=data.replace('"', '\\"')):
                t = next_target(game("uk", key), datetime(2026, 7, 8, 12, tzinfo=UTC))
                self.assertEqual((t.cutoff.hour, t.cutoff.minute, t.draw_no), (19, 30, "3050"))
                self.assertIsNone(next_target(game("uk", key), t.cutoff))
            with patch("draw_calendar._schedule_page", return_value=data.replace('"gameId":', '"gameId":9')):
                with self.assertRaisesRegex(ValueError, "Unexpected UK game"):
                    next_target(game("uk", key), datetime(2026, 7, 8, 12, tzinfo=UTC))

    def test_australian_notice_converts_wa_cutoff_to_sydney(self):
        for day, hour in (("2026-12-05", 20), ("2026-07-04", 19)):
            earlier = date.fromisoformat(day) - timedelta(weeks=1)
            obj = {"upcoming_draw": {"sales_close": day + "T09:59:30Z", "draw_number": 4735},
                   "results": [{"draw_date": earlier.isoformat(), "draw_num": 4733}]}
            g = game("au", "saturday-lotto", "5127")
            with patch("draw_calendar._schedule_page", return_value=json.dumps({"data": {"5127": obj}})):
                t = next_target(g, datetime.fromisoformat(day + "T07:00:00Z"))
                self.assertEqual((t.cutoff.hour, t.cutoff.minute, t.previous, t.draw_no),
                                 (hour, 59, (earlier.isoformat(), ""), "4735"))
                self.assertIsNone(next_target(g, t.cutoff))
