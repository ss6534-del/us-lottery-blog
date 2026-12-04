"""The weekly publisher must never create a second post for the same week."""

from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, time, timedelta, timezone
import io
from unittest import TestCase
from unittest.mock import Mock, patch

import weekly
from draw_calendar import DrawTarget


NOW = datetime(2026, 11, 27, 12, tzinfo=timezone.utc)


def report(game, edition, draws, week_start, target, as_of):
    country = game["country"]
    today = as_of.astimezone(weekly.ZoneInfo(edition["timeZone"])).date()
    return {"weeklyId": f"atlas-{country}-weekly-preview-{week_start}",
            "newsFrom": (today - timedelta(days=7)).isoformat(),
            "newsThrough": (today - timedelta(days=1)).isoformat(),
            "title": f"{country} weekly briefing", "labels": [country.upper(), "Weekly brief"]}


def html(article):
    return f'<div data-draw-atlas-id="{article["weeklyId"]}">Briefing</div>'


class WeeklyRunnerTests(TestCase):
    def setUp(self):
        self.client = Mock()
        self.client.inventory.return_value = {}
        self.client.publish_once.side_effect = lambda key, *_, **kwargs: {
            "outcome": "published", "url": "https://goldnum.blogspot.com/example.html"}

    def execute(self, now=NOW, failing=None, news=None, upcoming=None, clock=None):
        def schedule(game, instant):
            if upcoming:
                return upcoming(game, instant)
            day = now.date() + timedelta(days=1)
            return DrawTarget(day, "", datetime.combine(day, time(20), timezone.utc),
                              ((now.date()-timedelta(days=1)).isoformat(), ""), "https://example.org")

        def history(game, week_start, target):
            if game["country"] == failing:
                raise ValueError("source unavailable")
            return [{"date": target.previous[0]}]

        with patch.object(weekly.BloggerClient, "from_env", return_value=self.client), \
                patch.object(weekly, "next_target", side_effect=schedule), \
                patch.object(weekly, "recent_history", side_effect=history), \
                patch.object(weekly, "make_weekly_report", side_effect=report), \
                patch.object(weekly, "collect_news", return_value=news or []) as collector, \
                patch.object(weekly, "render_weekly", side_effect=html) as renderer, \
                patch.dict(weekly.os.environ, {"GITHUB_STEP_SUMMARY": ""}), \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            result = weekly.run(True, now=now, clock=clock)
            self.rendered_reports = [call.args[0] for call in renderer.call_args_list]
            self.news_calls = collector.call_args_list
            return result

    def test_one_per_country_and_existing_weeks_are_skipped(self):
        self.assertEqual(self.execute(), 0)
        first = [call.args[0] for call in self.client.publish_once.call_args_list]
        self.assertEqual(len(first), 7)
        self.assertEqual(len(set(first)), 7)
        self.assertTrue(all(key.endswith("-weekly-preview-2026-11-23") for key in first))
        self.assertTrue(all(call.kwargs["before"] > NOW for call in self.client.publish_once.call_args_list))

        self.client.inventory.return_value = {key: {} for key in first}
        self.assertEqual(self.execute(), 0)
        self.assertEqual(self.client.publish_once.call_count, 7)

    def test_one_source_failure_does_not_stop_other_countries(self):
        self.assertEqual(self.execute(failing="in"), 1)
        published = [call.args[0] for call in self.client.publish_once.call_args_list]
        self.assertEqual(len(published), 6)
        self.assertTrue(all("-in-" not in key for key in published))

    def test_official_news_is_passed_to_the_published_article(self):
        item = {"title": "Official draw update", "url": "https://example.org/news",
                "date": "2026-11-25", "language": "en"}
        self.assertEqual(self.execute(news=[item]), 0)
        self.assertEqual(len(self.rendered_reports), 7)
        self.assertTrue(all(article["newsItems"] == [item] for article in self.rendered_reports))

    def test_korean_news_notice_is_limited_to_network_outages(self):
        fields = {"newsFrom": "2026-11-17", "newsThrough": "2026-11-23"}
        with patch.object(weekly, "collect_news", side_effect=TimeoutError()), redirect_stderr(io.StringIO()):
            self.assertEqual(weekly.historical_news("kr", fields), [])
            self.assertIn("dhlottery.co.kr", fields["unavailableNewsSource"])
            with self.assertRaises(TimeoutError):
                weekly.historical_news("jp", fields)
        with patch.object(weekly, "collect_news", side_effect=ValueError("invalid article date")):
            with self.assertRaisesRegex(ValueError, "invalid article date"):
                weekly.historical_news("kr", fields)

    def test_monday_publishes_a_new_preview_while_preserving_old_results(self):
        monday = datetime(2026, 11, 30, 12, tzinfo=timezone.utc)
        self.client.inventory.return_value = {"atlas-us-weekly-2026-11-30": {}}
        self.assertEqual(self.execute(now=monday), 0)
        first = [call.args[0] for call in self.client.publish_once.call_args_list]
        self.assertEqual(len(first), 7)
        self.assertTrue(all(key.endswith("-weekly-preview-2026-11-30") for key in first))
        self.assertTrue(all(str(call.args[2]) == "2026-11-29" for call in self.news_calls))

    def test_no_stale_forecast_after_deadline_or_outside_next_week_window(self):
        def after_deadline(game, instant):
            return DrawTarget(instant.date(), "", instant, ("2026-11-25", ""), "https://example.org")

        def next_monday(game, instant):
            cutoff = datetime(2026, 11, 30, 20, tzinfo=timezone.utc)
            return DrawTarget(cutoff.date(), "", cutoff, ("2026-11-27", ""), "https://example.org")

        self.assertEqual(self.execute(upcoming=after_deadline), 0)
        self.assertEqual(self.execute(upcoming=next_monday), 0)  # Friday
        self.client.publish_once.assert_not_called()
        self.assertEqual(self.execute(now=datetime(2026,11,29,12,tzinfo=timezone.utc), upcoming=next_monday), 0)
        self.assertEqual(self.client.publish_once.call_count, 7)

    def test_deadline_is_checked_after_sources_and_by_last_write(self):
        cutoff = NOW + timedelta(minutes=2)
        def upcoming(game, instant):
            return DrawTarget(NOW.date(), "", cutoff, ("2026-11-25", ""), "https://example.org")
        instants = iter([NOW, NOW, cutoff])
        self.assertEqual(self.execute(upcoming=upcoming, clock=lambda: next(instants, cutoff)), 0)
        self.client.publish_once.assert_not_called()
        self.client.publish_once.side_effect = weekly.PublicationWindowClosed("late")
        self.assertEqual(self.execute(), 0)

    def test_switches_to_open_loto7_on_friday_when_loto6_is_next_week(self):
        from test_weekly_model import CONFIG, archive
        games = [game for game in CONFIG["games"] if game["country"] == "jp"]
        def upcoming(game, instant):
            day = instant.date() if game["gameKey"] == "loto7" else instant.date() + timedelta(days=3)
            return DrawTarget(day, "", datetime.combine(day, time(20), timezone.utc),
                              ("2026-11-20", ""), "https://operator.example/schedule", "701")
        # 12:00 JST on Friday. The weekly article must not advance to Monday's Loto 6.
        friday = datetime(2026, 11, 27, 3, tzinfo=timezone.utc)
        with patch.object(weekly, "next_target", side_effect=upcoming), \
             patch.object(weekly, "recent_history", side_effect=lambda game, *_: archive(game)):
            key, article, target = weekly.prepare_edition(games, CONFIG["editions"]["jp"], set(), friday)
        self.assertEqual(key, "atlas-jp-weekly-preview-2026-11-23")
        self.assertIn("2026-11-27 ロト7 第701回", article["title"])
        self.assertEqual(article["gameKey"], "loto7")
        self.assertTrue(all(len(line["main"]) == 7 and not line["extra"] for line in article["exampleSets"]))
        self.assertGreater(target.cutoff, friday)

    def test_operator_outage_can_fall_back_to_another_verified_game(self):
        from test_weekly_model import CONFIG, archive
        games = [game for game in CONFIG["games"] if game["country"] == "jp"]
        def upcoming(game, instant):
            if game["gameKey"] == "loto6":
                raise TimeoutError("unreachable")
            if game["gameKey"] == "loto7":
                return None
            day = instant.date() + timedelta(days=1)
            return DrawTarget(day, "", datetime.combine(day, time(20), timezone.utc),
                              ("2026-11-20", ""), "https://operator.example/schedule", "1400")
        with patch.object(weekly, "next_target", side_effect=upcoming), \
             patch.object(weekly, "recent_history", side_effect=lambda game, *_: archive(game)):
            _, article, _ = weekly.prepare_edition(games, CONFIG["editions"]["jp"], set(), NOW)
        self.assertIn("ミニロト 第1400回", article["title"])
        self.assertTrue(all(len(line["main"]) == 5 and max(line["main"]) <= 31
                            and not line["extra"] for line in article["exampleSets"]))

    def test_week_boundary_uses_each_countrys_local_time(self):
        instant = datetime(2026, 12, 1, 0, 30, tzinfo=timezone.utc)
        self.assertEqual(weekly.local_week(instant, "America/New_York")[0].weekday(), 0)
        self.assertEqual(weekly.local_week(instant, "Asia/Tokyo")[0].weekday(), 1)
        # Monday UTC remains Sunday night in Toronto on both sides of its DST switch.
        for dt in [datetime(2026,3,9,2,tzinfo=timezone.utc), datetime(2026,11,2,2,tzinfo=timezone.utc)]:
            self.assertEqual(weekly.local_week(dt, "America/Toronto")[0].weekday(), 6)
            self.assertEqual(weekly.local_week(dt, "Asia/Tokyo")[0].weekday(), 0)
