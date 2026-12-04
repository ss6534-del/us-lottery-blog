'use strict';

// Executed only on a published report. The existing Blogger app card supplies the screenshot and store destinations.
function presentAtlasArticle() {
  const body = document.querySelector('#draw-atlas.atlas-post #Blog1 .post-body');
  const card = body?.querySelector(':scope > aside.atlas-app-card[data-app-edition]');
  if (!card || !/^\/\d{4}\/\d{2}\/[^/]+\.html$/.test(location.pathname)) return;
  const country = card.dataset.appEdition;
  if (!['us', 'ca', 'uk', 'au', 'in', 'kr'].includes(country)) return;
  const reports = [...body.querySelectorAll('.atlas-report[data-country]')].filter(el => el.dataset.country === country);
  const report = reports.find(el => getComputedStyle(el).display !== 'none');
  if (!report) return;
  const result = report.querySelector(':scope > .atlas-report-draws, :scope > .atlas-weekly-draws');
  const lead = result || report.querySelector(':scope > .atlas-report-lead');
  const insight = report.querySelector('.atlas-editorial-detail > .atlas-editorial-insight') ||
    report.querySelector(':scope > .atlas-editorial-detail, :scope > .atlas-weekly-stats, :scope > .atlas-analysis, :scope > .atlas-report-section');
  if (!lead || !insight) return;
  const isWeekly = report.classList.contains('atlas-weekly');
  const isPreview = report.classList.contains('atlas-draw-preview');
  const reader = window.drawAtlasReader;
  const nativeLang = (report.lang || 'en').split('-')[0];
  const lang = reader?.hasLanguagePreference && !new URL(location.href).searchParams.has('original') ? reader.language : nativeLang;
  const wording = {
    en: ['Check this draw in the app', 'Browse this week’s draws in the app', 'Explore more results and number history on your phone.'],
    fr: ['Consultez ce tirage sur mobile', 'Retrouvez les tirages de la semaine sur mobile', 'Retrouvez les résultats et l’historique des numéros dans l’application.'],
    ko: ['이번 회차를 앱에서 보기', '이번 주 추첨을 앱에서 보기', '앱에서 회차별 결과와 지난 번호를 확인해 보세요.'],
    ja: ['この抽せん結果をアプリで見る', '今週の抽せんをアプリで見る', 'アプリで抽せん結果と過去の番号を確認できます。'],
    ml: ['ഈ നറുക്കെടുപ്പിന്റെ ഫലം ആപ്പിൽ കാണൂ', 'ഈ ആഴ്ചയിലെ നറുക്കെടുപ്പുകൾ ആപ്പിൽ കാണൂ', 'നറുക്കെടുപ്പ് ഫലങ്ങളും മുൻ നമ്പറുകളും ആപ്പിൽ കാണാം.'],
  };
  const copy = wording[lang] || wording.en;
  const quick = document.createElement('p');
  quick.className = 'atlas-article-quick';
  quick.lang = lang;
  quick.setAttribute('translate', 'no');
  const prompt = document.createElement('strong');
  const previewPrompt = {ko: '지난 당첨번호를 앱에서 비교해 보세요', en: 'Compare past draws in the app',
    fr: 'Comparez les tirages précédents dans l’application', ja: '過去の抽せん結果をアプリで比較',
    ml: 'മുൻ നറുക്കെടുപ്പ് ഫലങ്ങൾ ആപ്പിൽ താരതമ്യം ചെയ്യൂ'};
  prompt.textContent = isPreview ? (previewPrompt[lang] || previewPrompt.en) : copy[isWeekly ? 1 : 0];
  quick.append(prompt);

  let group = card.querySelector('.atlas-install-options');
  for (const link of [...card.querySelectorAll('a.atlas-install[href]')]) {
    const url = new URL(link.href);
    if (url.protocol !== 'https:') continue;
    const play = url.hostname === 'play.google.com' && url.pathname === '/store/apps/details';
    const apple = url.hostname === 'apps.apple.com' && /\/id\d+\/?$/.test(url.pathname);
    if (!play && !apple) continue;
    const store = play ? 'Google Play' : 'App Store';
    link.target = '_blank';
    link.relList.add('noopener');
    link.dataset.atlasStore = play ? 'google_play' : 'app_store';
    if (!group) {
      group = document.createElement('div');
      group.className = 'atlas-install-options';
      link.before(group);
    }
    if (!group.contains(link)) group.append(link);
    if (play && !link.querySelector('img')) {
      link.classList.add('atlas-install-play');
      const badge = document.createElement('img');
      const badgeLang = Object.hasOwn(wording, lang) ? lang : 'en';
      badge.src = 'https://play.google.com/intl/en_us/badges/static/images/badges/' + badgeLang + '_badge_web_generic.png';
      badge.alt = store;
      badge.width = 155;
      badge.height = 60;
      link.replaceChildren(badge);
    }
    const shortLink = document.createElement('a');
    shortLink.textContent = store;
    shortLink.href = url.href;
    shortLink.target = '_blank';
    shortLink.rel = 'noopener';
    shortLink.dataset.atlasStore = link.dataset.atlasStore;
    quick.append(shortLink);
  }
  if (!quick.querySelector('a')) return;
  card.dataset.storeBadges = 'true';
  card.setAttribute('translate', 'no');
  if (card.lang.split('-')[0] !== lang) {
    const description = card.querySelector('.atlas-app-copy p');
    if (description) { description.textContent = copy[2]; description.lang = lang; }
  }
  quick.dataset.atlasPlacement = 'after_results';
  card.dataset.atlasPlacement = 'after_analysis';
  const repeatNote = result?.nextElementSibling;
  (repeatNote?.tagName === 'P' && !repeatNote.className ? repeatNote : lead).after(quick);
  insight.after(card);

  function recordStoreClick(event) {
    if (!event.isTrusted || (event.type === 'auxclick' ? event.button !== 1 : event.button !== 0)) return;
    const link = event.target.closest?.('a[data-atlas-store]');
    const placement = link?.closest('[data-atlas-placement]');
    if (!placement || ![quick, card].includes(placement)) return;
    if (typeof window.gtag === 'function') window.gtag('event', 'app_store_click', {
      cta_position: placement.dataset.atlasPlacement, store_platform: link.dataset.atlasStore,
      article_country: country, article_type: isPreview ? 'preview' : isWeekly ? 'weekly' : 'daily', game_key: report.dataset.game || '',
    });
  }
  body.addEventListener('click', recordStoreClick);
  body.addEventListener('auxclick', recordStoreClick);
}

const styles = `
#draw-atlas.atlas-post .atlas-article-quick{display:flex;flex-wrap:wrap;align-items:baseline;gap:.25rem 1rem;border-block:1px solid var(--line,#c7d0c7);padding:.65rem 0;margin:1rem 0;line-height:1.5}
#draw-atlas.atlas-post .atlas-article-quick strong{font:inherit;font-weight:700}
#draw-atlas.atlas-post .atlas-article-quick a{font-weight:700;white-space:nowrap;text-decoration:underline;text-underline-offset:.2em}
#draw-atlas.atlas-post .atlas-editorial-detail{margin-block:1.5rem;min-width:0}
#draw-atlas.atlas-post .atlas-editorial-detail figure{margin:1.25rem 0 1.5rem;max-width:34rem}
#draw-atlas.atlas-post .atlas-editorial-detail figcaption{font-weight:700;margin-bottom:.5rem}
#draw-atlas.atlas-post .atlas-editorial-detail figcaption small{display:block;font-weight:400;margin-top:.3rem}
#draw-atlas.atlas-post .atlas-number-map{display:grid;grid-template-columns:repeat(7,minmax(0,1fr));gap:3px;max-width:26rem;list-style:none;margin:0;padding:0}
#draw-atlas.atlas-post .atlas-number-map li{margin:0;list-style:none;border-radius:3px;border:1px solid #a9bab0;padding:.22em 0;text-align:center;line-height:1.25;background:#f5f6f2;color:#18382e}
#draw-atlas.atlas-post .atlas-number-map li::marker{content:''}#draw-atlas.atlas-post .atlas-number-map li[data-level='1']{background:#e1eee4}#draw-atlas.atlas-post .atlas-number-map li[data-level='2']{background:#b6d3bd}#draw-atlas.atlas-post .atlas-number-map li[data-level='3']{background:#7eb093}#draw-atlas.atlas-post .atlas-number-map li[data-level='4']{background:#376a52;color:white}#draw-atlas.atlas-post .atlas-number-map li[data-current]{border:2px solid #141f17}
#draw-atlas.atlas-post .atlas-number-map b,#draw-atlas.atlas-post .atlas-number-map small{display:block}
#draw-atlas.atlas-post .atlas-pair-history{display:flex;flex-wrap:wrap;gap:5px;list-style:none;padding:0;margin:0}
#draw-atlas.atlas-post .atlas-pair-history li{display:flex;min-width:3.3rem;flex-direction:column;align-items:center;border:1px solid #a9bab0;border-radius:4px;padding:.25rem .35rem;line-height:1.4;margin:0;font-variant-numeric:tabular-nums}
#draw-atlas.atlas-post .atlas-pair-history li[data-together]{background:#234d3b;color:white}`;

function patchArticlePresentation(xml) {
  const id = 'draw-atlas-article-presentation';
  const block = `<style id='${id}-style' type='text/css'>${styles}\n</style>\n` +
    `<script id='${id}' type='text/javascript'>\n//<![CDATA[\ndocument.addEventListener('DOMContentLoaded', ${presentAtlasArticle.toString()}, {once:true});\n//]]>\n</script>`;
  const existing = /<style id='draw-atlas-article-presentation-style'[\s\S]*?<\/style>\s*<script id='draw-atlas-article-presentation'[\s\S]*?<\/script>/;
  if (existing.test(xml)) return xml.replace(existing, () => block);
  if (!xml.includes('</body>')) throw new Error('Missing Blogger body');
  return xml.replace('</body>', () => block + '\n</body>');
}

if (require.main === module) {
  const fs = require('node:fs');
  const path = require('node:path');
  const [source, output] = process.argv.slice(2);
  if (!source || !output || path.resolve(source) === path.resolve(output)) throw new Error('Supply source and distinct output XML');
  fs.writeFileSync(output, patchArticlePresentation(fs.readFileSync(source, 'utf8')), 'utf8');
}
module.exports = {patchArticlePresentation, presentAtlasArticle};
