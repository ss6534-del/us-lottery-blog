from dataclasses import dataclass
from datetime import date
from html.parser import HTMLParser
import json
from pathlib import Path
import unittest

from preview_report import make_preview, preview_key


CONFIG = json.loads(Path(__file__).with_name("games.json").read_text(encoding="utf-8"))


@dataclass(frozen=True)
class Target:
    date: date
    slot: str = ""
    source: str = "https://example.org/official-schedule"
    draw_no: str | None = None
    previous: tuple[str, str] | None = None

    @property
    def stamp(self):
        return self.date.isoformat(), self.slot


def event(day, serial, main, extra, **fields):
    return {"date":day,"drawNo":str(serial),"rounds":[{"main":main,"extra":extra}],
            "sourceUrl":f"https://example.org/official-result/{serial}",**fields}


def generate(country, slug, events, day="2026-12-04", slot=""):
    game = next(g for g in CONFIG["games"] if g["country"]==country and g["gameKey"]==slug)
    return make_preview(game, CONFIG["editions"][country], events, Target(date.fromisoformat(day),slot))


class Markup(HTMLParser):
    def __init__(self, body):
        super().__init__()
        self.reports = []
        self.ids = []
        self.captions = []
        self.cells = []
        self.in_caption = False
        self.in_table = False
        self.feed(body)

    def handle_starttag(self, tag, attrs):
        values=dict(attrs)
        if values.get("data-draw-atlas-id"):
            self.ids.append(values["data-draw-atlas-id"])
        if values.get("data-article-type")=="preview":
            self.reports.append((values["lang"], values.get("class","").split()))
        if tag=="caption":
            self.in_caption=True
        if tag=="table":
            self.in_table=True

    def handle_endtag(self, tag):
        if tag=="caption":
            self.in_caption=False
        if tag=="table":
            self.in_table=False

    def handle_data(self, value):
        if self.in_caption:
            self.captions.append(value)
        if self.in_table:
            self.cells.append(value)


class PreviewReportTests(unittest.TestCase):
    def test_us_evening_includes_todays_completed_midday_and_no_future_line(self):
        rows=[event("2026-12-02",5,[4,9,10,16,23],[],drawSlot="midday"),
              event("2026-12-01",4,[4,11,12,17,25],[],drawSlot="evening")]
        result=generate("us","take-5",rows,"2026-12-02","evening")
        parsed=Markup(result["content"])
        self.assertEqual(parsed.ids,["atlas-us-take-5-preview-2026-12-02-evening"])
        self.assertIn("2026-12-02 Evening",result["title"])
        self.assertIn("2026-12-02 · midday",parsed.cells)
        self.assertNotIn("2026-12-02 · evening",parsed.cells)
        self.assertIn("Completed draws",parsed.captions[0])
        self.assertIn("official-schedule",result["content"])
        with self.assertRaises(ValueError):
            generate("us","take-5",rows,"2026-12-02","midday")
        with self.assertRaises(ValueError):
            generate("us","take-5",list(reversed(rows)),"2026-12-03","midday")

    def test_canada_both_native_bodies_share_target_and_keep_bonus_roles(self):
        rows=[event("2026-12-02",10,[8,9,15,20,29,43],[27]),
              event("2026-11-28",9,[12,20,27,31,36,40],[8])]
        result=generate("ca","lotto-649",rows,"2026-12-05")
        parsed=Markup(result["content"])
        self.assertEqual([r[0] for r in parsed.reports],["en-CA","fr-CA"])
        self.assertIn("atlas-lang-fr",parsed.reports[1][1])
        self.assertIn("Le prochain tirage",result["content"])
        self.assertIn("Avant le tirage du 2026-12-05",result["content"])
        self.assertIn("Le 8, complémentaire",result["content"])
        self.assertNotIn("2026-12-05",parsed.cells)

    def test_lucky_stars_are_separate_and_operator_sources_are_present(self):
        rows=[event("2026-12-01",1980,[5,10,13,19,40],[5,11]),
              event("2026-11-27",1979,[3,5,20,22,44],[10,11])]
        post=generate("uk","euromillions",rows,"2026-12-04")
        self.assertIn("Lucky Stars on 2026-12-01: 5, 11",post["content"])
        self.assertIn("Will 5 carry over again?",post["title"])
        self.assertIn("/official-result/1980",post["content"])
        self.assertNotIn("From the earlier bonus",post["content"])

    def test_australian_awards_are_attributed_to_completed_draw(self):
        rows=[event("2026-12-02",4789,[2,13,20,22,27,43],[26,31],
                    prizeTiers=[{"tier":1,"winners":3,"waWinners":1,"prizePerWinner":"500000.00","currency":"AUD"}]),
              event("2026-11-30",4788,[1,23,25,26,29,30],[10,27])]
        post=generate("au","weekday-windfall",rows)
        self.assertIn("Completed draw on 2026-12-02",post["content"])
        self.assertIn("A$500,000.00",post["content"])
        self.assertIn("2026-12-04",post["title"])
        self.assertIn("From the earlier bonus numbers into the later main line: 27",post["content"])

    def test_japanese_target_is_explicit_and_future_serial_is_not_inferred(self):
        rows=[event("2026-12-01",1415,[13,14,22,24,31],[30]),
              event("2026-11-24",1414,[2,10,11,24,31],[15])]
        result=generate("jp","mini-loto",rows,"2026-12-08")
        self.assertIn("2026年12月8日",result["title"])
        self.assertIn("第1415回",result["content"])
        self.assertIn("24・31",result["title"])
        self.assertNotIn("第1416回",result["content"])
        self.assertNotIn("play.google.com",result["content"])
        self.assertNotIn("apps.apple.com",result["content"])

    def test_kerala_keeps_leading_zero_and_previous_ticket_identifiers(self):
        def ticket(day,serial,series,digits):
            return {"date":day,"drawNo":serial,"ticket":{"series":series,"number":digits},
                    "sourceUrl":"https://example.org/" + serial}
        rows=[ticket("2026-12-02","DL-80","DX","006197"),ticket("2026-11-25","DL-79","DC","304023")]
        result=generate("in","dhanalekshmi",rows,"2026-12-09")
        self.assertIn("2026-12-09",result["title"])
        self.assertIn("DX 006197",result["content"])
        self.assertNotIn("atlas-ball-group",result["content"])
        self.assertIn("DL-80 · 2026-12-02", Markup(result["content"]).cells)
        rows[0]["ticket"]["number"]="6197"
        with self.assertRaises(ValueError):
            generate("in","dhanalekshmi",rows,"2026-12-09")

    def test_no_mixed_games_or_future_or_duplicated_completed_draws(self):
        row=event("2026-12-04",5,[1,2,10,20,34],[7,9])
        prior=event("2026-12-01",4,[6,7,8,9,21],[1,5])
        for rows in ([row,prior],[prior,prior],[{**prior,"country":"ca"},row]):
            with self.assertRaises(ValueError):
                generate("uk","euromillions",rows)

    def test_published_calendar_serial_is_used_but_not_guessed(self):
        target_date = date(2026,12,8)
        rows = [event("2026-12-01",1415,[13,14,22,24,31],[30]),
                event("2026-11-24",1414,[2,10,11,24,31],[15])]
        game = next(g for g in CONFIG["games"] if g["gameKey"] == "mini-loto")
        source = "https://takarakuji.rakuten.co.jp/loto/"
        announced = Target(target_date, source=source, draw_no="1416", previous=("2026-12-01", ""))
        post = make_preview(game, CONFIG["editions"]["jp"], rows, announced)
        self.assertIn("第1416回", post["title"])
        self.assertIn("第1416回", post["content"])
        self.assertNotIn("1416", Markup(post["content"]).cells)
        self.assertEqual(preview_key(game, announced), post["key"])
        self.assertEqual(post["targetDraw"], "1416")
        for invalid in (Target(target_date, source=source, draw_no="1418"),
                        Target(target_date, source=source, draw_no="1416", previous=("2026-11-24", "")),
                        Target(target_date, source="https://example.org/", draw_no="1416")):
            with self.assertRaises(ValueError):
                make_preview(game, CONFIG["editions"]["jp"], rows, invalid)


if __name__=="__main__":
    unittest.main()
