import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import Mock, patch

import daily


MAX = "atlas-ca-lotto-max-"
GRAND = "atlas-ca-daily-grand-"


class TargetedDailyTests(unittest.TestCase):
    def setUp(self):
        self.client = Mock()
        self.client.inventory.return_value = {}
        self.client.publish_once.return_value = {"outcome": "published", "url": "https://example.org/post"}
        self.client_factory = self.enterContext(patch.object(daily.BloggerClient, "from_env", return_value=self.client))
        self.public_inventory = self.enterContext(patch.object(daily.FEED, "inventory", return_value=({}, 0)))
        self.history = self.enterContext(patch.object(daily.discover_west, "history", side_effect=self.archive))
        self.enterContext(patch.object(daily, "make_report", return_value={"title": "Test", "labels": ["CA"]}))
        self.enterContext(patch.object(daily, "render", return_value="<article/>"))
        self.enterContext(patch.dict(daily.os.environ, {"GITHUB_STEP_SUMMARY": ""}))
        self.enterContext(redirect_stdout(io.StringIO()))
        self.errors = self.enterContext(redirect_stderr(io.StringIO()))

    def archive(self, game, since):
        by_game = {"lotto-max": ["2026-11-24", "2026-11-27", "2026-12-01", "2026-12-22"],
                   "daily-grand": ["2026-11-23", "2026-11-26", "2026-11-30"]}
        return [{"date": day} for day in by_game[game["gameKey"]] if day >= since.isoformat()]

    def test_only_selected_games_and_draws_can_publish(self):
        wanted = [MAX + "2026-12-01", GRAND + "2026-11-30"]
        self.assertEqual(daily.run(True, ",".join(wanted)), 0)
        self.assertEqual([call.args[0]["gameKey"] for call in self.history.call_args_list],
                         ["lotto-max", "daily-grand"])
        self.assertEqual([call.args[0] for call in self.client.publish_once.call_args_list], wanted)

    def test_existing_target_is_success_without_fetching_its_game(self):
        self.client.inventory.return_value = {MAX + "2026-12-01": {"status": "LIVE"}}
        self.assertEqual(daily.run(True, MAX + "2026-12-01"), 0)
        self.history.assert_not_called()
        self.client.publish_once.assert_not_called()

    def test_preview_can_find_an_older_gap_without_writing(self):
        self.public_inventory.return_value = ({MAX + "2026-12-22": "https://example.org/post"}, 1)
        self.assertEqual(daily.run(False, MAX + "2026-11-27"), 0)
        self.history.assert_called_once()
        self.client_factory.assert_not_called()

    def test_missing_requested_draw_returns_failure(self):
        wanted = MAX + "2026-11-30"
        self.assertEqual(daily.run(True, wanted), 1)
        self.assertIn(wanted, self.errors.getvalue())
        self.client.publish_once.assert_not_called()

    def test_invalid_ids_fail_before_accessing_blogger(self):
        for bad in (" ", ",", MAX + "2026-12-01,", "atlas-us-powerball-2026-12-01",
                    "atlas-ca-unknown-2026-12-01", MAX + "2026-02-30", MAX + "2026-1-1"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                daily.run(True, bad)
        self.client_factory.assert_not_called()
        self.public_inventory.assert_not_called()
        self.assertIsNone(daily.parse_targets("", []))
