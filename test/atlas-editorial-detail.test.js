import assert from 'node:assert/strict';
import test from 'node:test';
import {createRequire} from 'node:module';
const require = createRequire(import.meta.url);
const {article, renderReportBody} = require('../tools/draw-atlas/build-report-import');
const korean = require('../tools/draw-atlas/reports/kr.json');
const canadian = require('../tools/draw-atlas/reports/ca.json');

function report() {
  const [last, previous] = korean.chart.rows;
  return {...korean, editorialSections:[{heading:'두 회차의 본번호', text:'집계에서 보너스는 제외했습니다.'}],
    chart:{...korean.chart, editorial:{mainMax:45, current:last.main, pair:last.main.slice(0, 2), timeline:[
      {drawNo:'1250', date:'2026-11-14', numbers:previous.main},
      {drawNo:'1251', date:'2026-11-21', numbers:last.main},
    ]}}};
}

test('the editorial block is self-contained and its chart counts only main numbers', () => {
  const html = article(report());
  const section = html.slice(html.indexOf('<section class="atlas-editorial-detail"'), html.indexOf('<section class="atlas-analysis"'));
  assert.match(section, /data-atlas-editorial="v1"/);
  assert.match(section, /aria-label="18번, 2회, 이번 회차 본번호"/);
  assert.match(section, /aria-label="8번, 0회"/); // 8 was the previous bonus.
  assert.equal([...section.matchAll(/<li data-level=/g)].length,45);
  assert.equal([...section.matchAll(/data-current="true"/g)].length,6);
  assert.match(section, /1250회<\/small>/);
  assert.equal([...section.matchAll(/data-together="true"/g)].length,1);
});

test('rejects contradictory chart data; preserves older reports without history', () => {
  const invalid = report();
  invalid.chart.editorial.timeline[1].numbers = [1, 2, 3, 4, 5, 6];
  assert.throws(() => article(invalid), /must match/);
  assert.doesNotMatch(article(korean), /data-atlas-editorial/);
});

test('Canadian language variants keep their own editorial content', () => {
  const html=renderReportBody({...canadian,editorialSections:[{heading:'English insight',text:'A draw comparison.'}],
    fr:{...canadian.fr,editorialSections:[{heading:'Analyse française',text:'Les résultats du tirage.'}]}});
  assert.equal([...html.matchAll(/data-atlas-editorial="v1"/g)].length,2);
  assert.equal([...html.matchAll(/English insight/g)].length,1);
  assert.equal([...html.matchAll(/Analyse française/g)].length,1);
});
