"""Protect the weekly Blogger article's identity, languages, and ticket format."""

from importlib import import_module
from datetime import datetime, timezone
from unittest import TestCase

from draw_calendar import DrawTarget
from test_weekly_model import CONFIG, SEEDS, WEEK, archive, make_brief, selected
from weekly_html import render_weekly
from weekly_model import make_weekly_report


DrawMarkers = import_module("feed-check").DrawMarkers


def brief(country):
    game = selected(country)
    return make_brief(game, archive(game))


class WeeklyHtmlTests(TestCase):
    def test_all_editions_have_one_identity_sources_and_country_style(self):
        for country in SEEDS:
            with self.subTest(country=country):
                article = brief(country)
                html = render_weekly(article)
                markers = DrawMarkers()
                markers.feed(html)
                markers.close()
                self.assertEqual(markers.ids, {article["weeklyId"]})
                self.assertIn('class="atlas-report atlas-weekly', html)
                self.assertIn('class="atlas-report-sources"', html)
                self.assertIn('class="atlas-report-draws', html)
                self.assertIn(f'href="{article["sources"][0]["url"]}"', html)

    def test_canada_has_one_french_and_one_english_body(self):
        html = render_weekly(brief("ca"))
        self.assertEqual(html.count("atlas-lang-en"), 1)
        self.assertEqual(html.count("atlas-lang-fr"), 1)
        self.assertEqual(html.count('class="atlas-report-title"'), 1)
        self.assertIn("Tirage à suivre", html)
        self.assertIn("Calendrier officiel du tirage", html)

    def test_calendar_story_is_visible_before_charts_and_has_its_own_citations(self):
        report = brief('ca')
        page = render_weekly(report)
        self.assertLess(page.index('atlas-week-story'), page.index('atlas-report-draws'))
        self.assertEqual(page.count('atlas-week-story'), 2)
        self.assertIn('numéros principaux différents', page)
        self.assertIn('<details><summary>Sources</summary>', page)
        self.assertIn(report['weekStory']['sources'][0]['url'], page)
        self.assertNotIn('bonus number', render_weekly(brief('in')))

    def test_india_displays_verified_tickets_without_example_purchases(self):
        article = brief("in")
        html = render_weekly(article)
        self.assertIn('class="atlas-report-draws atlas-ticket-draws"', html)
        self.assertIn("431120", html)
        self.assertIn("…1120", html)
        self.assertNotIn("atlas-weekly-examples", html)
        article["exampleSets"] = [{"main": [1, 2, 3, 4, 5, 6]}]
        with self.assertRaisesRegex(ValueError, "invented Kerala ticket"):
            render_weekly(article)

    def test_rejects_unverified_link_schemes(self):
        article = brief("kr")
        article["sources"] = [{"label": "Unsafe source", "url": "http://example.com"}]
        with self.assertRaisesRegex(ValueError, "HTTPS source"):
            render_weekly(article)

    def test_official_news_is_sourced_escaped_and_omitted_when_empty(self):
        article = brief("kr")
        self.assertNotIn("atlas-weekly-news", render_weekly(article))
        article["newsItems"] = [{
            "date": "2026-11-20", "title": "공지 <script>alert(1)</script>",
            "url": "https://www.dhlottery.co.kr/news?id=1&part=2",
            "summary": "추첨 <결과> 안내", "language": "ko",
        }]
        html = render_weekly(article)
        self.assertEqual(html.count('class="atlas-weekly-news-item"'), 1)
        self.assertIn("복권 공식 소식", html)
        self.assertIn('<time datetime="2026-11-20">2026-11-20</time>', html)
        self.assertIn('href="https://www.dhlottery.co.kr/news?id=1&amp;part=2"', html)
        self.assertIn("공지 &lt;script&gt;alert(1)&lt;/script&gt;", html)
        self.assertIn("추첨 &lt;결과&gt; 안내", html)
        self.assertNotIn("<script>", html)

    def test_canada_keeps_official_original_language_in_french_view(self):
        article = brief("ca")
        article["newsItems"] = [{
            "date": "2026-11-20", "title": "Lottery bulletin",
            "url": "https://www.lotto.ca/en/news", "language": "en",
        }]
        html = render_weekly(article)
        self.assertEqual(html.count("Lottery bulletin"), 2)
        self.assertEqual(html.count('class="atlas-weekly-news-item" lang="en"'), 2)
        self.assertIn("official lottery news", html)
        self.assertIn("Actualités officielles des loteries", html)

    def test_news_requires_real_https_link_and_published_date(self):
        article = brief("us")
        article["newsItems"] = [{
            "date": "2026-11-20", "title": "Official notice",
            "url": "http://powerball.com/notice", "language": "en",
        }]
        with self.assertRaisesRegex(ValueError, "HTTPS official news link"):
            render_weekly(article)
        article["newsItems"][0]["url"] = "https://powerball.com/notice"
        article["newsItems"][0]["date"] = "2026-11-33"
        with self.assertRaises(ValueError):
            render_weekly(article)
        article["newsItems"][0]["date"] = "2026-11-24"
        with self.assertRaisesRegex(ValueError, "already be published"):
            render_weekly(article)

    def test_korean_news_outage_is_disclosed_next_to_the_original_source(self):
        article = brief("kr")
        article["unavailableNewsSource"] = "https://www.dhlottery.co.kr/news"
        html = render_weekly(article)
        self.assertIn("동행복권 보도자료에 접속할 수 없어", html)
        self.assertIn('href="https://www.dhlottery.co.kr/news"', html)

    def test_japanese_news_keeps_its_date_and_original_language(self):
        article = brief("jp")
        article["newsItems"] = [{"title": "年末の抽せん日程のお知らせ", "date": "2026-11-20",
                                 "language": "ja", "url": "https://www.takarakuji-official.jp/news/123"}]
        body = render_weekly(article)
        self.assertIn('<time datetime="2026-11-20">2026-11-20</time>', body)
        self.assertIn('lang="ja"', body)
        self.assertIn("年末の抽せん日程のお知らせ", body)
        article["newsItems"][0]["language"] = "ko"
        with self.assertRaisesRegex(ValueError, "headline language differs"):
            render_weekly(article)

    def test_evening_take5_can_cite_its_own_completed_midday_result(self):
        game = next(g for g in CONFIG["games"] if g["gameKey"] == "take-5")
        rows = archive(game)
        rows[0].update(date="2026-11-23", drawSlot="midday")
        rows[1].update(date="2026-11-22", drawSlot="evening")
        rows[2].update(date="2026-11-22", drawSlot="midday")
        for row in rows[3:]:
            row["drawSlot"] = "evening"
        as_of = datetime(2026,11,23,16,tzinfo=timezone.utc)
        cutoff = as_of.replace(hour=22)
        target = DrawTarget(WEEK, "evening", cutoff, ("2026-11-23", "midday"),
                            "https://nylottery.ny.gov/draw-games/")
        article = make_weekly_report(game, CONFIG["editions"]["us"], rows, WEEK, target, as_of)
        self.assertIn("2026-11-23 (evening)", article["title"])
        self.assertIn("2026-11-23 · midday", render_weekly(article))
