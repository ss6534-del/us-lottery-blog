from datetime import date
import unittest
from unittest.mock import call, patch
from urllib.error import URLError

import discover_asia


DAY = '2026-11-27'
DRAW = 'SK-79'
DOCUMENT = 'a65bc0c8-1dec-485d-a8f5-a2aa22259219'
PDF = 'https://www.lotteryagent.kerala.gov.in/results/' + DOCUMENT
CALENDAR = 'https://keralalotterycheck.com'
DAY_PATH = '/en/results/' + DAY
DETAIL_PATH = DAY_PATH + '/suvarna-keralam-sk-79'
MIRROR = 'https://keralalottery-hub.com/draws/' + DRAW
DAY_PAGE = f'<a href="{DETAIL_PATH}">Suvarna Keralam SK-79</a>'
PDF_LINK = f'<a href="{PDF}" target="_blank">Official PDF</a>'


class KeralaPdfLocationTests(unittest.TestCase):
    def setUp(self):
        get = patch.object(discover_asia, '_get')
        self.get = get.start()
        self.addCleanup(get.stop)

    def lookup(self):
        return discover_asia._public_kerala_pdf(DAY, DRAW, DOCUMENT)

    def test_primary_calendar_links_to_document_from_official_index(self):
        self.get.side_effect = [DAY_PAGE, PDF_LINK]
        self.assertEqual(self.lookup(), PDF)
        self.assertEqual(self.get.call_args_list, [call(CALENDAR + DAY_PATH), call(CALENDAR + DETAIL_PATH)])

    def test_missing_day_entry_or_unavailable_calendar_uses_draw_specific_mirror(self):
        for first_reply in ('<p>No draw entry yet</p>', URLError('calendar unavailable')):
            with self.subTest(first_reply=first_reply):
                self.get.reset_mock()
                self.get.side_effect = [first_reply, PDF_LINK]
                self.assertEqual(self.lookup(), PDF)
                self.assertEqual(self.get.call_args_list, [call(CALENDAR + DAY_PATH), call(MIRROR)])

    def test_missing_pdf_on_primary_detail_still_uses_mirror(self):
        self.get.side_effect = [DAY_PAGE, '<p>SK-79 results</p>', PDF_LINK]
        self.assertEqual(self.lookup(), PDF)
        self.assertEqual(self.get.call_args_list[-1], call(MIRROR))

    def test_matching_draw_name_cannot_substitute_for_official_pdf_link(self):
        wrong_uuid = 'e05bc0c8-1dec-485d-a8f5-a2aa22259219'
        wrong_link = PDF.replace(DOCUMENT, wrong_uuid)
        for mirror_body in (f'<a href="{wrong_link}">SK-79 official</a>',
                            f'<p>SK-79 official PDF: {PDF}</p>',
                            f'<a href="https://example.com/results/{DOCUMENT}">SK-79</a>'):
            with self.subTest(mirror_body=mirror_body):
                self.get.reset_mock()
                self.get.side_effect = [DAY_PAGE, f'<a href="{wrong_link}">SK-79</a>', mirror_body]
                with self.assertRaises(ValueError):
                    self.lookup()
                self.assertEqual(self.get.call_args_list[-1], call(MIRROR))


class JapanPublishedPrizeTests(unittest.TestCase):
    def test_results_table_keeps_only_published_amounts_and_counts(self):
        rows = [
            ('回号', '第0702回'), ('抽せん日', '2026/11/06'),
            ('本数字', '1', '5', '11', '14', '16', '30', '36'),
            ('ボーナス数字', '(10)', '(28)'),
            ('1等', '該当なし', '該当なし'), ('2等', '7口', '7,649,700円'),
            ('3等', '86口', '未確定'), ('4等', '未確定', '7,800円'),
            ('キャリーオーバー', '684,155,655円'),
        ]
        raw = '<table class="tblNumberGuid">' + ''.join(
            '<tr>' + ''.join('<td>' + value + '</td>' for value in row) + '</tr>' for row in rows) + '</table>'
        with patch.object(discover_asia, '_get', return_value=raw):
            [event] = discover_asia._japan_month('loto7', date(2026, 11, 1), date(2026, 11, 10))
        self.assertEqual(event['rounds'][0]['extra'], [10, 28])
        self.assertEqual(event['prizeTiers'], [
            {'tier': 1, 'winners': 0, 'currency': 'JPY'},
            {'tier': 2, 'winners': 7, 'prizePerWinner': '7649700', 'currency': 'JPY'},
            {'tier': 3, 'winners': 86, 'currency': 'JPY'}])
        self.assertEqual(event['carryoverYen'], 684155655)

    def test_changed_or_empty_optional_fields_do_not_block_a_draw(self):
        self.assertEqual(discover_asia._jp_prizes({'1等': ['?'], '2等': ['2,40口', '2000円'],
                                                 'キャリーオーバー': ['---']}), {})
        self.assertEqual(discover_asia._jp_prizes({'キャリーオーバー': ['0円']}), {'carryoverYen': 0})


if __name__ == '__main__':
    unittest.main()
