"""BCLC's dated national draw responses and the pending draw on publication day."""

from datetime import date
import json
import unittest
from unittest.mock import patch
from urllib.error import HTTPError

import discover_west as west


GAME = {'country': 'ca', 'gameKey': 'lotto-649', 'archive': 'six49'}
NOV_28 = {'drawNbr': 4472, 'drawDate': 'Nov 28, 2026',
          'drawNbrs': [9, 15, 19, 22, 37, 46], 'bonusNbr': 14,
          'extraNbrs': [1, 2, 3, 4], 'gpNumbers': ['unrelated side draw']}


class CanadianArchiveTests(unittest.TestCase):
    def test_game_specific_result_and_published_link(self):
        cases = [
            (GAME, NOV_28, date(2026, 11, 29)),
            ({'gameKey': 'lotto-max', 'archive': 'lmax'},
             {'drawNbr': 1291, 'drawDate': 'Nov 27, 2026',
              'drawNbrs': [5, 9, 10, 20, 25, 34, 45], 'bonusNbr': 32}, date(2026, 11, 28)),
            ({'gameKey': 'daily-grand', 'archive': 'dgrd'},
             {'drawNbr': 1055, 'drawDate': 'Nov 26, 2026',
              'drawNbrs': [9, 27, 40, 47, 48], 'bonusNbr': 5}, date(2026, 11, 27)),
        ]
        for game, payload, today in cases:
            with self.subTest(game=game), patch.object(west, '_get', return_value=json.dumps(payload)) as get:
                row, = west._ca(game, today, today)
                get.assert_called_once_with(f"https://www.playnow.com/services2/lotto/draw/{game['archive']}/{row['date']}")
                self.assertEqual(row['drawNo'], str(payload['drawNbr']))
                self.assertEqual(row['rounds'], [{'main': payload['drawNbrs'], 'extra': [payload['bonusNbr']]}])
                draw_day = date.fromisoformat(row['date'])
                self.assertEqual(row['sourceUrl'], f"https://www.playnow.com/lottery/{game['gameKey']}-winning-numbers/"
                                 f"?date={draw_day.day}/{draw_day.month}/{draw_day.year}")

    def test_historical_errors_propagate_and_only_current_draw_may_be_pending(self):
        today = date(2026, 12, 2)  # Wednesday, following the Saturday draw.
        for pending in (HTTPError('public-api', 400, 'Bad Request', {}, None),
                        json.dumps({'drawNbr': 0, 'drawNbrs': []})):
            with self.subTest(pending=pending), patch.object(west, '_get', side_effect=[json.dumps(NOV_28), pending]) as get:
                rows = west._ca(GAME, date(2026, 11, 30), today)
                self.assertEqual([row['date'] for row in rows], ['2026-11-28'])
                self.assertEqual([call.args[0].split('/')[-1] for call in get.call_args_list],
                                 ['2026-11-28', '2026-12-02'])
        with patch.object(west, '_get', side_effect=HTTPError('public-api', 400, 'Bad Request', {}, None)):
            with self.assertRaises(HTTPError):
                west._ca(GAME, today, today)
        with patch.object(west, '_get', side_effect=[json.dumps(NOV_28), HTTPError('public-api', 503, '', {}, None)]):
            with self.assertRaises(HTTPError):
                west._ca(GAME, today, today)

    def test_misdated_incomplete_and_duplicate_numbers_are_rejected(self):
        for change in ({'drawDate': 'Nov 25, 2026'}, {'drawNbr': 0}, {'bonusNbr': None},
                       {'drawNbrs': [9, 15]}, {'bonusNbr': 9}, {'drawNbrs': [9, 15, 15, 22, 37, 46]}):
            with self.subTest(change=change), patch.object(west, '_get', return_value=json.dumps({**NOV_28, **change})):
                with self.assertRaises(ValueError):
                    west._ca(GAME, date(2026, 11, 29), date(2026, 11, 29))
