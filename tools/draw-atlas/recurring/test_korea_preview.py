import unittest
from datetime import date, datetime, timedelta, timezone
from importlib import import_module
from io import BytesIO
from tempfile import TemporaryDirectory
from pathlib import Path
import json
from unittest.mock import patch
from urllib.error import HTTPError

from korea_preview import CACHE_COLLECTION, CACHE_QUERY, CACHE_URL, KST, cached_history, load_history, official_window, prepare, publication_window, run
import daily


TARGET = date(2026, 12, 5)
NOW = datetime(2026, 12, 4, 12, tzinfo=KST)
KEY = "atlas-kr-lotto-645-preview-2026-12-05"
LINES = [[9, 18, 24, 38, 43, 44], [1, 13, 18, 26, 34, 38], [4, 5, 25, 28, 32, 42],
         [16, 22, 23, 24, 27, 28], [8, 14, 21, 22, 42, 45], [16, 18, 27, 36, 38, 42],
         [2, 11, 16, 25, 34, 35], [1, 5, 18, 23, 27, 28], [14, 18, 19, 29, 40, 45],
         [9, 19, 23, 28, 33, 44]]


def history():
    return [{"date": (TARGET - timedelta(weeks=10-i)).isoformat(), "drawNo": str(1243+i),
             "rounds": [{"main": row, "extra": [7]}]} for i, row in enumerate(LINES)]


class KoreaPreviewTests(unittest.TestCase):
    def cache_docs(self):
        def field(n):
            return {'integerValue': str(n)}
        docs = []
        for r in reversed(history()):
            balls = r['rounds'][0]
            docs.append({'name': f"{CACHE_COLLECTION}/{r['drawNo']}", 'fields': {
                'round': field(r['drawNo']), 'drawDate': {'stringValue': r['date']},
                'numbers': {'arrayValue': {'values': [field(n) for n in balls['main']]}},
                'bonus': field(balls['extra'][0])}})
        return docs

    def cache_response(self, docs):
        response = BytesIO(json.dumps({'documents': docs}).encode())
        response.geturl = lambda: CACHE_URL + '?' + CACHE_QUERY
        return response

    def test_fallback_for_transient_failure_labels_actual_source(self):
        error503 = HTTPError('https://example.org', 503, 'unavailable', None, None)
        for problem in [TimeoutError(), error503]:
            with (patch('korea_preview.discover_asia.history', side_effect=problem),
                  patch('korea_preview.urlopen', return_value=self.cache_response(self.cache_docs()))):
                rows, source = load_history(TARGET)
                post = prepare(rows, TARGET, source)
                self.assertEqual((source, post['targetDraw']), ('lottogold_cache', 1253))
                self.assertIn('한국 앱에 보관된 회차별 기록', post['content'])
                self.assertNotIn('동행복권에서 확인한', post['content'])
                self.assertIn('1252회 추첨 결과와 회차별 이력', post['content'])
                self.assertIn('19번, 이번 주에도', post['title'])

    def test_never_fallback_for_invalid_official_data_or_not_found(self):
        for err in [ValueError('corrupt JSON'), HTTPError('https://example.org',404,'not found',None,None)]:
            with (patch('korea_preview.discover_asia.history', side_effect=err),
                  patch('korea_preview.cached_history') as cache,
                  self.assertRaises(type(err))):
                try:
                    load_history(TARGET)
                finally:
                    cache.assert_not_called()
        with (patch('korea_preview.discover_asia.history', return_value=history()[:-1]),
              patch('korea_preview.cached_history') as cache, self.assertRaises(ValueError)):
            try:
                run(clock=lambda: NOW)
            finally:
                cache.assert_not_called()

    def test_cache_rejects_path_round_date_wrong_count_and_duplicate_bonus(self):
        mutations = [lambda d: d.pop(),
                     lambda d: d[0].update(name='projects/other/databases/lotto/documents/lotto_history/1252'),
                     lambda d: d[0]['fields'].update(round={'integerValue':'1'}),
                     lambda d: d[0]['fields'].update(drawDate={'stringValue':'2026-11-27'}),
                     lambda d: d[0]['fields'].update(bonus={'integerValue':'9'}),
                     lambda d: d[0]['fields'].update(bonus={'integerValue':'46'}),
                     lambda d: d[0]['fields']['numbers']['arrayValue']['values'].pop()]
        for bad in mutations:
            docs = self.cache_docs()
            bad(docs)
            with (patch('korea_preview.urlopen', return_value=self.cache_response(docs)),
                  self.assertRaises(ValueError)):
                prepare(cached_history(TARGET), TARGET, 'lottogold_cache')

    def test_target_future_draw_and_separate_marker(self):
        post = prepare(history(), TARGET)
        self.assertEqual((post['targetDraw'], post['latestConfirmedDraw']), (1253, 1252))
        self.assertTrue(post['title'].startswith("로또 6/45 1253회 대비"))
        self.assertIn('1246·1250·1252회', post['content'])
        self.assertIn('18(5회)', post['content'])
        self.assertEqual(post['content'].count('<li data-level='), 45)
        self.assertEqual(post['content'].count('data-current="true"'), 6)
        self.assertIn('atlas-draw-preview', post['content'])
        self.assertIn('data-article-type="preview"', post['content'])
        parser = import_module('feed-check').DrawMarkers()
        parser.feed(post['content'])
        self.assertEqual(parser.ids, {KEY})
        self.assertEqual(daily.checkpoint({"country":"kr", "gameKey":"lotto-645", "after":"2026-11-21"},
                                        {KEY, 'atlas-kr-lotto-645-2026-11-28'}), ('2026-11-28', ''))

    def test_rejects_stale_gapped_or_already_completed_draw(self):
        for bad in [history()[:-1], history()[1:], history()+[{"date": TARGET.isoformat()}]]:
            with self.assertRaises(ValueError):
                official_window(bad, TARGET)

    def test_korean_cutoff_and_sunday_rollover(self):
        self.assertEqual(publication_window(NOW)[0], TARGET)
        self.assertEqual(publication_window(datetime(2026,12,5,15,tzinfo=timezone.utc))[0], date(2026,12,12))
        with patch('korea_preview.BloggerClient.from_env') as factory:
            self.assertEqual(run(True, clock=lambda: datetime(2026,12,5,11,tzinfo=timezone.utc)), 'skipped')
            self.assertEqual(run(True, clock=lambda: NOW, only_date=date(2026,11,28)), 'skipped')
            factory.assert_not_called()

    def test_read_only_export_and_late_fetch_abort(self):
        with (TemporaryDirectory() as temp,
              patch('korea_preview.discover_asia.history', return_value=history()),
              patch('korea_preview.BloggerClient.from_env') as factory):
            path = Path(temp)/'preview.json'
            self.assertEqual(run(output=path, clock=lambda: NOW),'preview')
            self.assertEqual(json.loads(path.read_text(encoding='utf-8'))['key'],KEY)
            factory.assert_not_called()
            factory.return_value.inventory.return_value = {}
            ticks = iter([NOW, datetime(2026,12,5,20,tzinfo=KST)])
            self.assertEqual(run(True, clock=lambda:next(ticks)),'skipped')
            factory.return_value.publish_once.assert_not_called()

    def test_publish_once_and_existing_check(self):
        with (patch('korea_preview.discover_asia.history', return_value=history()) as src,
              patch('korea_preview.BloggerClient.from_env') as factory):
            client = factory.return_value
            client.inventory.return_value = {}
            client.publish_once.return_value = {'url':'https://goldnum.blogspot.com/example.html','outcome':'published'}
            self.assertEqual(run(True, clock=lambda: NOW), 'published')
            self.assertEqual(client.publish_once.call_args.args[0], KEY)
            client.inventory.return_value = {KEY:{'status':'LIVE','url':'https://goldnum.blogspot.com/example.html'}}
            self.assertEqual(run(True, clock=lambda: NOW), 'existing')
            self.assertEqual(client.publish_once.call_count,1)
            self.assertEqual(src.call_count,1)


if __name__ == '__main__':
    unittest.main()
