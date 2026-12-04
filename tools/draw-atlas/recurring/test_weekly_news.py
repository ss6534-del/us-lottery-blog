"""Official news collection keeps only verifiable, dated publisher links."""

from datetime import date
from email.message import Message
import gzip
from html import escape
from io import BytesIO
import json
from unittest import TestCase
from unittest.mock import patch
from urllib.parse import urlsplit
from urllib.response import addinfourl

import weekly_news as news


class PowerballTransportTests(TestCase):
    document = ('<a href="/official-story" class="card"><div class="card-title">'
                'November 25, 2026</div><div class="card-text">'
                'Powerball winner in San José</div></a>').encode("utf-8")

    def responses(self, *variants):
        replies = iter(variants)

        def open_request(request, timeout):
            encoding, body = next(replies)
            headers = Message()
            if encoding:
                headers["Content-Encoding"] = encoding
            return addinfourl(BytesIO(body), headers, request.full_url, 200)

        return patch.object(news, "urlopen", side_effect=open_request)

    def test_identity_and_gzip_return_same_official_utf8_news(self):
        expected = [{"title": "Powerball winner in San José", "date": "2026-11-25",
                     "url": "https://www.powerball.com/official-story", "language": "en"}]
        for encoding, body in ((None, self.document), ("identity", self.document),
                               ("gzip", gzip.compress(self.document))):
            with self.subTest(encoding=encoding), self.responses((encoding, body)) as opened:
                rows = news.collect_news("us", date(2026, 11, 23), date(2026, 11, 29))
                self.assertEqual(rows, expected)
                opened.assert_called_once()
                self.assertEqual(opened.call_args.args[0].get_header("Accept-encoding"), "gzip")

    def test_brotli_retries_same_official_path_with_new_query(self):
        with self.responses(("br", b""), ("gzip", gzip.compress(self.document))) as opened:
            self.assertEqual(news._download("us"), self.document.decode("utf-8"))
        first, retry = [call.args[0] for call in opened.call_args_list]
        source = urlsplit(news.SOURCES["us"][0])
        for request in (first, retry):
            target = urlsplit(request.full_url)
            self.assertEqual((target.scheme, target.netloc, target.path),
                             (source.scheme, source.netloc, source.path))
            self.assertEqual(request.get_header("Accept-encoding"), "gzip")
        self.assertNotEqual(urlsplit(first.full_url).query, urlsplit(retry.full_url).query)

    def test_repeated_brotli_fails_after_one_retry(self):
        with self.responses(("br", b""), ("br", b"")) as opened:
            with self.assertRaises(ValueError):
                news._download("us")
        self.assertEqual(opened.call_count, 2)

    def test_oversized_decoded_or_invalid_gzip_fails(self):
        for body in (gzip.compress(b"x" * 257), b"invalid gzip data"):
            with self.subTest(body=body), patch.object(news, "MAX_RESPONSE", 256):
                with self.responses(("gzip", body)) as opened:
                    with self.assertRaises(ValueError):
                        news._download("us")
                opened.assert_called_once()


class NewsParsingTests(TestCase):
    def test_powerball_same_week_only_and_no_fabricated_links(self):
        def card(day, title, href):
            return (f'<a href="{href}" class="card col-12"><div class="card-body">'
                    f'<div class="card-title lh-sm">{day}</div>'
                    f'<div class="card-text lh-sm">{title}</div></div></a>')
        html = (
            card("November 30, 2026", "Powerball next week", "/future") +
            card("November 25, 2026", "Powerball result notice", "/recent") +
            card("November 24, 2026", "Powerball player announcement", "/earlier") +
            card("November 18, 2026", "Powerball old story", "/old")
        )
        with patch.object(news, "_download", return_value=html):
            rows = news.collect_news("us", date(2026, 11, 23), date(2026, 11, 29))
        self.assertEqual([item["date"] for item in rows], ["2026-11-25", "2026-11-24"])
        self.assertEqual(rows[0]["url"], "https://www.powerball.com/recent")
        self.assertEqual(rows[0]["language"], "en")

    def test_wclc_uses_dates_and_links_from_new_official_news_cards(self):
        winner = ('<a href="/news/winners/lotto-649-win" class="blog42_item-link w-inline-block">'
                  '<div class="date"><div class="text-size-small text-weight-semibold">November 25, 2026</div>'
                  '<div>,</div></div><h3 class="heading-style-h5 is-link">LOTTO 6/49 win!</h3></a>')
        corporate = ('<a href="/news/corporate/lotto-max-update" class="blog65_item-link w-inline-block">'
                     '<div class="tag is-text date">November 24, 2026</div>'
                     '<h3 class="heading-style-h5 is-link">LOTTO MAX update &amp; results</h3></a>')
        with patch.object(news, "_download", return_value=winner + corporate + winner):
            rows = news.collect_news("ca", date(2026, 11, 23), date(2026, 11, 29))
            self.assertEqual(news.collect_news("ca", date(2026, 11, 30), date(2026, 12, 6)), [])
        self.assertEqual([(r["date"], r["title"], r["url"]) for r in rows], [
            ("2026-11-25", "LOTTO 6/49 win!", "https://www.wclc.com/news/winners/lotto-649-win"),
            ("2026-11-24", "LOTTO MAX update & results", "https://www.wclc.com/news/corporate/lotto-max-update"),
        ])
        for invalid in (winner.replace('class="date"', 'class="unknown"'),
                        winner.replace('November 25, 2026', 'unavailable'),
                        winner.replace('/news/winners/', 'https://example.org/news/winners/')):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                news._wclc(corporate + invalid)

    def test_allwyn_parses_publisher_cards(self):
        uk = ('<div role="listitem" class="w-dyn-item"><p class="l-featured_heading">'
              'National Lottery announces a draw update</p><div class="l-post_upper">'
              '<div class="l-featured_post-date">November 24, 2026</div></div>'
              '<a href="/insights/national-lottery-draw-update" class="l-button">Read more</a></div>')
        self.assertEqual(news._allwyn(uk)[0]["url"],
                         "https://www.allwyn.co.uk/insights/national-lottery-draw-update")

    def test_lotterywest_astro_tiles_use_official_display_date(self):
        tile = [0, {"blogPostType": [0, "mediaCenter"], "slug": [0, "lotto-news"],
                    "title": [0, "Saturday Lotto news"],
                    "excerpt": [0, "26 November 2026"],
                    "publishedAt": [0, "2026-11-27T02:20:11Z"]}]
        props = escape(json.dumps({"tiles": [1, [tile]]}), quote=True)
        html = f'<astro-island props="{props}"></astro-island>'
        with patch.object(news, "_download", return_value=html):
            rows = news.collect_news("au", date(2026, 11, 23), date(2026, 11, 29))
        self.assertEqual(rows[0]["date"], "2026-11-26")
        self.assertEqual(rows[0]["url"],
                         "https://www.lotterywest.wa.gov.au/lotterywest/media-centre/lotto-news")

    def test_dhlottery_uses_dated_official_title_search(self):
        document = json.dumps({"data": {"list": [
            {"pstNo": 2167, "pstTtlCn": "로또 추첨 현장 공개", "pstRegYmd": "20261124"},
            {"pstNo": 2166, "pstTtlCn": "이전 보도자료", "pstRegYmd": "20261119"},
        ]}}, ensure_ascii=False)
        with patch.object(news, "_download", return_value=document):
            rows = news.collect_news("kr", date(2026, 11, 23), date(2026, 11, 29))
        self.assertEqual(len(rows), 1)
        self.assertIn("srchKind=title", rows[0]["url"])
        self.assertEqual(rows[0]["language"], "ko")

    def test_kerala_prd_and_japan_news_use_original_language_and_dates(self):
        kerala = json.dumps([{
            "date": "2026-11-24T10:15:00",
            "title": {"rendered": "സംസ്ഥാന ഭാഗ്യക്കുറി നറുക്കെടുപ്പ് അറിയിപ്പ്"},
            "link": "https://prdlive.kerala.gov.in/news/408999",
        }], ensure_ascii=False)
        with patch.object(news, "_download", return_value=kerala):
            items = news.collect_news("in", date(2026, 11, 23), date(2026, 11, 29))
        self.assertEqual(items[0]["language"], "ml")
        self.assertEqual(items[0]["url"], "https://prdlive.kerala.gov.in/news/408999")

        japan = ('<a href="/news/recent/?newsId=261124" class="m_list2_linkArrow m_linkArrow">'
                 '<span class="u_spHide u_ib">2026/11/24</span>'
                 '<p class="m_thumbSet_row u_spHide">ロト6のお知らせ</p></a>')
        with patch.object(news, "_download", return_value=japan):
            items = news.collect_news("jp", date(2026, 11, 23), date(2026, 11, 29))
        self.assertEqual(items[0]["date"], "2026-11-24")
        self.assertEqual(items[0]["url"],
                         "https://www.takarakuji-official.jp/news/recent/?newsId=261124")

        featured = ('<div class="m_card3"><a href="/news/recent/?newsId=261123">'
                    '<img alt="ロト7最新情報"><p class="m_card3_date">2026/11/23</p>'
                    '<p class="m_card3_ttl">ロト7最新情報</p></a></div>')
        with patch.object(news, "_download", return_value=featured + japan):
            items = news.collect_news("jp", date(2026, 11, 23), date(2026, 11, 29))
        self.assertEqual(len(items), 2)
        self.assertEqual(items[1]["url"],
                         "https://www.takarakuji-official.jp/news/recent/?newsId=261123")

    def test_readable_official_list_with_no_same_week_story_is_empty(self):
        old = ('<a href="/old-powerball" class="card"><div class="card-title">'
               'November 08, 2026</div><div class="card-text">Powerball older story</div></a>')
        with patch.object(news, "_download", return_value=old):
            self.assertEqual(news.collect_news("us", date(2026, 11, 23),
                                               date(2026, 11, 29)), [])

    def test_cross_site_and_broken_source_do_not_publish_as_empty(self):
        hostile = ('<a href="https://other.example/story" class="card">'
                   '<div class="card-title">November 24, 2026</div>'
                   '<div class="card-text">Powerball result</div></a>')
        with patch.object(news, "_download", return_value=hostile):
            with self.assertRaises(ValueError):
                news.collect_news("us", date(2026, 11, 23), date(2026, 11, 29))
        with patch.object(news, "_download", return_value="<h1>Latest News</h1>"):
            with self.assertRaises(ValueError):
                news.collect_news("us", date(2026, 11, 23), date(2026, 11, 29))
