"""
Лідген-дашборд одного власника, два проєкти з перемикачем в інтерфейсі (/ps&innleks/, з 01.12.2026; /inlex/ і /protech/ — редіректи):
  inlex   — INN-LEKS (innleks.com),            customer_id 3682200696 → data.json
  protech — Protech Solutions (protech-solutions.com.ua), 9218859970 → data-protech.json
Запуск: python3 build_data_api.py [inlex|protech|all]   (без аргументу = all)

Лідогенерація: без виручки/ROAS.
Підтверджені ліди — журнал клієнта, Google Sheet LEADS_SHEET_ID (одна таблиця на обидва проєкти):
  inlex   — вкладка «Сайт Inn-Leks»;
  protech — усі вкладки з «Ліди сайт» у назві (по місяцях, з 06.2025).
Кожен рядок = лід, A = дата (дд.мм.рр), B = джерело, C = інструмент.
Ліди тижня/місяця = кількість рядків з датою в періоді (Inlex звірено з таблицею клієнта 30.11.2026: 4/5/6).
У data.json потрапляють лише кількості, без ПІБ/телефонів.

Основні конверсії = стовпець «Конверсії» Google Ads (metrics.conversions; він враховує й цілі рівня
кампаній, напр. file_download у Protech) + добір по діях force_primary: all_conversions − conversions.
Inlex: generate_lead до ~16.11 помилково був secondary → без добору 09–15.11 = 0 замість 1
(Влад: рахувати як основну, як у його таблиці 1/0/3).
Розбивка по діях = all_conversions по conversion_action_name (вкл. secondary, напр. click_insta).
Новий блок vs інші звіти: топ-5 ключових слів кампанії за витратами.
"""
import json
import os
import sys
from datetime import datetime, date, timedelta
from collections import defaultdict

sys.path.insert(0, '/Users/vlad/claude_gads/api mcc')
from google.ads.googleads.client import GoogleAdsClient  # noqa: E402
from sheets_client import SheetsClient  # noqa: E402

LEADS_SHEET_ID = '1STUBuFhUSYqyAs7mnDT4xpyQ8Q3dNwruuuBuXSkMsIc'

CLIENT = GoogleAdsClient.load_from_storage('/Users/vlad/claude_gads/api mcc/google-ads.yaml')
GS = CLIENT.get_service('GoogleAdsService')
HERE = os.path.dirname(os.path.abspath(__file__))
TOP_KEYWORDS = 5
PS = 'http://www.protech-solutions.com.ua - GA4 (web) '

# Рядки «Конверсії за діями». Кілька дій в одній групі = одна подія різними тегами
# (GA4 + тег Ads) → беремо MAX, а не суму, щоб не задвоювати.
# always=True — рядок показується завжди (як у таблиці клієнта), інакше лише якщо є дані.
PROJECTS = {
    'inlex': {
        'name': 'INN-LEKS', 'logo': 'logo-inlex.png', 'out': 'data.json',
        'cid': '3682200696',
        # generate_lead до ~16.11 помилково був secondary — Влад: рахувати як основну
        'force_primary': ['innleks (web) generate_lead'],
        # добір лише за період помилки: з 10.12 форму рахує form_submit (основна), а generate_lead
        # знову secondary — без цієї межі та сама заявка рахувалась двічі
        'force_primary_until': date(2026, 11, 16),
        'first_monday': date(2026, 11, 9),  # перший тиждень з витратами
        'first_month': date(2026, 11, 1),   # календарні місяці (ліди сайту — з 1-го числа)
        # до листопада — вкладка «Сайт Inn-Leks»; з грудня 2026 клієнт веде помісячні
        # «<Місяць> 2026 Ліди сайт Інн-Лекс» → беремо обидва варіанти
        'leads_tabs': ['Сайт Inn-Leks'],
        'leads_tabs_contains': 'Ліди сайт',
        'leads_tabs_inlex': True,
        'leads_breakdown_col': 2,           # C = інструмент
        'action_groups': [
            ('Відправка форм',      ['innleks (web) generate_lead', 'form_submit'], True),
            ('Кліки на телефон',    ['click_tel', 'innleks (web) click_phone'],     True),
            ('Перехід в Instagram', ['innleks (web) click_insta'],                  True),
            ('Дзвінки з оголошень', ['Дзвінки з оголошень'],                        False),
            ('Telegram',            ['innleks (web) click_tg (1)'],                 False),
            ('WhatsApp',            ['innleks (web) click_whatsapp (1)'],           False),
            ('Viber',               ['innleks (web) click_viber'],                  False),
            ('Копіювання email',    ['innleks (web) email_copy (1)'],               False),
            ('Facebook',            ['innleks (web) click_FB'],                     False),
            ('YouTube',             ['innleks (web) click_youtube'],                False),
        ],
    },
    'protech': {
        'name': 'Protech Solutions', 'logo': 'logo-protech.png', 'out': 'data-protech.json',
        'cid': '9218859970',
        'first_monday': date(2026, 1, 5),
        'first_month': date(2026, 1, 1),
        'leads_tabs_contains': 'Ліди сайт',  # помісячні вкладки «<Місяць> [2026] Ліди сайт[ PS]»
        'leads_tabs_inlex': False,           # без вкладок INN-LEKS («… Ліди сайт Інн-Лекс»)
        'leads_breakdown_col': 1,            # B = джерело (Сайт PS / Сайт / E-mail / Telegram …)
        'action_groups': [
            ('Відправка форм',             ['form_submit1', PS + 'form_submit'], True),
            ('Кліки на телефон',           [PS + 'click_tel'], True),
            ('Binotel: замовлення дзвінка', ['Binotel GetCall - Call requested', PS + 'binotel_gc_call_requested'], True),
            ('Binotel: контакт у чаті',    ['Binotel Chat - Send contact received', PS + 'binotel_oc_contact_received'], True),
            ('Binotel: чат відбувся',      [PS + 'binotel_oc_chat_happened'], False),
            ('Дзвінки з оголошень',        ['Calls from Smart Campaign Ads',
                                            'Дзвінки з оголошень із розумних кампаній для дзвінків'], False),
            ('Завантаження файлів',        [PS + 'file_download'], False),
            ('Перехід в Telegram',         ['переход в TG'], False),
            ('Форма для лідів (Google)',   ['Форма для лідів (надсилання)'], False),
        ],
    },
}

# Поточний проєкт — виставляється configure(); функції нижче читають ці глобальні
CID = FIRST_MONDAY = FIRST_MONTH = None
ACTION_GROUPS, ACTION_TO_GROUP, P = [], {}, {}


def configure(pid):
    global CID, FIRST_MONDAY, FIRST_MONTH, ACTION_GROUPS, ACTION_TO_GROUP, P
    P = PROJECTS[pid]
    CID, FIRST_MONDAY, FIRST_MONTH = P['cid'], P['first_monday'], P['first_month']
    ACTION_GROUPS = P['action_groups']
    ACTION_TO_GROUP = {a: g for g, acts, _ in ACTION_GROUPS for a in acts}

MATCH_UA = {'EXACT': 'Точна', 'PHRASE': 'Фразова', 'BROAD': 'Широка'}
CTYPE = {'SEARCH': 'Search', 'PERFORMANCE_MAX': 'PMax', 'DEMAND_GEN': 'Demand Gen',
         'DISPLAY': 'Display', 'SHOPPING': 'Shopping', 'VIDEO': 'Video'}


def _last_sunday(today):
    return today - timedelta(days=(today.weekday() + 1) % 7)


def _last_finished_month_end(today):
    return today.replace(day=1) - timedelta(days=1)


_TODAY = datetime.now().date()
LAST_SUNDAY_END = _last_sunday(_TODAY)
LAST_MONTH_END = _last_finished_month_end(_TODAY)


def fmt(d):
    return d.strftime('%Y-%m-%d')


def weekly_ranges(first_mon, last_sun):
    out, d = [], first_mon
    while d <= last_sun:
        out.append((d, min(d + timedelta(days=6), last_sun)))
        d += timedelta(days=7)
    return out


def monthly_ranges(first_day, last_day):
    out = []
    y, m = first_day.year, first_day.month
    while True:
        nxt = date(y + 1, 1, 1) if m == 12 else date(y, m + 1, 1)
        start = max(first_day, date(y, m, 1))
        end = min(last_day, nxt - timedelta(days=1))
        if start > last_day:
            break
        out.append((start, end))
        y, m = nxt.year, nxt.month
    return out


def label_period(a, b):
    return f'{a.strftime("%d.%m")}-{b.strftime("%d.%m.%Y")}'


# ────── API ──────

def fetch_metrics(date_from, date_to):
    q = f"""
      SELECT segments.date, campaign.id, campaign.name, campaign.advertising_channel_type,
             metrics.cost_micros, metrics.impressions, metrics.clicks, metrics.conversions,
             metrics.search_impression_share, metrics.search_top_impression_share,
             metrics.search_absolute_top_impression_share
      FROM campaign
      WHERE segments.date BETWEEN '{fmt(date_from)}' AND '{fmt(date_to)}'
    """
    out = {}
    for r in GS.search(customer_id=CID, query=q):
        m = r.metrics
        out[(r.campaign.id, r.segments.date)] = {
            'name': r.campaign.name,
            'channel': r.campaign.advertising_channel_type.name,
            'cost': m.cost_micros / 1e6, 'imp': m.impressions, 'clk': m.clicks,
            'conv': m.conversions,
            'is': m.search_impression_share or 0,
            'top_is': m.search_top_impression_share or 0,
            'first_is': m.search_absolute_top_impression_share or 0,
        }
    return out


def fetch_actions(date_from, date_to):
    """{(campaign_id, date, action_name): all_conversions}."""
    q = f"""
      SELECT segments.date, campaign.id, segments.conversion_action_name, metrics.all_conversions
      FROM campaign
      WHERE segments.date BETWEEN '{fmt(date_from)}' AND '{fmt(date_to)}'
    """
    out = defaultdict(float)
    for r in GS.search(customer_id=CID, query=q):
        out[(r.campaign.id, r.segments.date, r.segments.conversion_action_name)] += r.metrics.all_conversions
    return out


def _forced_filter():
    acts = P.get('force_primary') or []
    return "(" + ", ".join("'" + a.replace("'", "\\'") + "'" for a in acts) + ")" if acts else None


def fetch_forced_backfill(date_from, date_to):
    """{(campaign_id, date): all_conversions − conversions} по діях force_primary —
    дія, яку власник вважає основною, але в історії вона була secondary (не потрапила в «Конверсії»)."""
    flt = _forced_filter()
    until = P.get('force_primary_until')
    if until:
        date_to = min(date_to, until)
    if not flt or date_from > date_to:
        return {}
    q = f"""
      SELECT segments.date, campaign.id, segments.conversion_action_name, metrics.conversions, metrics.all_conversions
      FROM campaign
      WHERE segments.date BETWEEN '{fmt(date_from)}' AND '{fmt(date_to)}'
        AND segments.conversion_action_name IN {flt}
    """
    out = defaultdict(float)
    for r in GS.search(customer_id=CID, query=q):
        out[(r.campaign.id, r.segments.date)] += max(0.0, r.metrics.all_conversions - r.metrics.conversions)
    return out


def fetch_keyword_backfill(date_from, date_to):
    """{(ad_group_id, criterion_id): добір по force_primary} для ключових слів."""
    flt = _forced_filter()
    until = P.get('force_primary_until')
    if until:
        date_to = min(date_to, until)
    if not flt or date_from > date_to:
        return {}
    q = f"""
      SELECT ad_group.id, ad_group_criterion.criterion_id, segments.conversion_action_name,
             metrics.conversions, metrics.all_conversions
      FROM keyword_view
      WHERE segments.date BETWEEN '{fmt(date_from)}' AND '{fmt(date_to)}'
        AND segments.conversion_action_name IN {flt}
    """
    out = defaultdict(float)
    for r in GS.search(customer_id=CID, query=q):
        out[(r.ad_group.id, r.ad_group_criterion.criterion_id)] += max(0.0, r.metrics.all_conversions - r.metrics.conversions)
    return out


def fetch_keywords(date_from, date_to):
    """Агреговано за період: {campaign_id: [kw, ...]} відсортовано за витратами.
    Конверсії = metrics.conversions + добір force_primary (як і на рівні кампаній)."""
    kfix = fetch_keyword_backfill(date_from, date_to)
    q = f"""
      SELECT campaign.id, ad_group.id, ad_group.name, ad_group_criterion.criterion_id,
             ad_group_criterion.keyword.text, ad_group_criterion.keyword.match_type,
             metrics.cost_micros, metrics.impressions, metrics.clicks, metrics.conversions,
             metrics.search_impression_share, metrics.search_top_impression_share
      FROM keyword_view
      WHERE segments.date BETWEEN '{fmt(date_from)}' AND '{fmt(date_to)}'
        AND metrics.impressions > 0
    """
    by = defaultdict(list)
    for r in GS.search(customer_id=CID, query=q):
        m, k = r.metrics, r.ad_group_criterion.keyword
        cost, clk, imp = m.cost_micros / 1e6, m.clicks, m.impressions
        conv = m.conversions + kfix.get((r.ad_group.id, r.ad_group_criterion.criterion_id), 0.0)
        by[r.campaign.id].append({
            'text': k.text,
            'match': MATCH_UA.get(k.match_type.name, k.match_type.name.title()),
            'ad_group': r.ad_group.name,
            'spend': round(cost, 2), 'imp': imp, 'clk': clk,
            'ctr': round(clk / imp * 100, 2) if imp else 0,
            'cpc': round(cost / clk, 2) if clk else 0,
            'conv': round(conv, 2),
            'cpa': round(cost / conv, 2) if conv else None,
            'is': round(m.search_impression_share * 100, 1) if m.search_impression_share else None,
            'top_is': round(m.search_top_impression_share * 100, 1) if m.search_top_impression_share else None,
        })
    for cid in by:
        by[cid].sort(key=lambda x: (-x['spend'], -x['imp']))
    return by


def _is_inlex_tab(title):
    """Вкладка журналу належить INN-LEKS (а не Protech)."""
    t = title.lower()
    return any(k in t for k in ('інн-лекс', 'іннлекс', 'inn-leks', 'innleks'))


def _row_is_inlex(tab_is_inlex, source):
    """Чий лід: колонка B «Джерело» важливіша за вкладку. 28.12.2026: 4 ліди «Сайт PS» за 22.12
    клієнт вніс у вкладку Інн-Лекс — Влад: це ліди PS. Інше джерело (E-mail, Telegram…) — за вкладкою."""
    s = (source or '').strip().lower()
    if s.startswith('сайт ps'):
        return False
    if _is_inlex_tab(s):
        return True
    return tab_is_inlex


def fetch_leads():
    """[(date, розбивка)] з журналу лідів клієнта (розбивка = колонка leads_breakdown_col)."""
    sh = SheetsClient()
    want_inlex = P.get('leads_tabs_inlex', False)
    tabs = list(P.get('leads_tabs') or [])
    if P.get('leads_tabs_contains'):
        # вкладки обох проєктів: рядок із «чужим» джерелом переходить у свій проєкт
        tabs += [t for t in sh.get_titles(LEADS_SHEET_ID)
                 if P['leads_tabs_contains'] in t and t not in tabs]
    print(f'  leads tabs: {len(tabs)}')
    col = P['leads_breakdown_col']
    out, bad, fixed, moved = [], 0, 0, 0
    for tab in tabs:
        tab_inlex = _is_inlex_tab(tab)
        for r in sh.read(LEADS_SHEET_ID, f"'{tab}'!A2:C3000"):
            if not r or not str(r[0]).strip():
                continue
            if _row_is_inlex(tab_inlex, r[1] if len(r) > 1 else '') != want_inlex:
                continue
            if tab_inlex != want_inlex:
                moved += 1
            try:
                d = datetime.strptime(str(r[0]).strip(), '%d.%m.%y').date()
            except ValueError:
                bad += 1
                continue
            if d > _TODAY:  # описка в році (напр. 31.12.26 у грудні-2025) — зсуваємо на рік назад
                d = d.replace(year=d.year - 1)
                fixed += 1
            out.append((d, (r[col].strip() if len(r) > col and r[col].strip() else 'Інше')))
    if bad:
        print(f'  ⚠️ leads: {bad} рядків з нерозпізнаною датою пропущено')
    if fixed:
        print(f'  ⚠️ leads: {fixed} дат з майбутнього виправлено на рік назад')
    if moved:
        print(f'  ⚠️ leads: {moved} рядків з іншої вкладки (джерело в колонці B — цей проєкт)')
    return out


def leads_in(leads, a, b):
    """(кількість, {інструмент: кількість}) за період; None якщо період ще не покритий журналом."""
    hits = [t for d, t in leads if a <= d <= b]
    by = defaultdict(int)
    for t in hits:
        by[t] += 1
    return len(hits), dict(by)


# ────── агрегація ──────

def derive(o):
    o['ctr'] = o['clk'] / o['imp'] * 100 if o['imp'] else 0
    o['cpc'] = o['cost'] / o['clk'] if o['clk'] else 0
    o['cpa'] = o['cost'] / o['conv'] if o['conv'] else 0
    o['cr'] = o['conv'] / o['clk'] * 100 if o['clk'] else 0


def group_actions(raw):
    """{action_name: value} → {group: value} (MAX у межах групи)."""
    g = defaultdict(float)
    for a, v in raw.items():
        grp = ACTION_TO_GROUP.get(a)
        if grp:
            g[grp] = max(g[grp], v)
    return dict(g)


def agg_period(metrics_d, actions_d, a, b):
    def inr(s):
        return a <= date.fromisoformat(s) <= b

    by_camp = {}
    for (cid, d), row in metrics_d.items():
        if not inr(d):
            continue
        c = by_camp.setdefault(cid, {'name': row['name'], 'channel': row['channel'], 'cost': 0, 'imp': 0,
                                     'clk': 0, 'conv': 0, 'is_num': 0, 'top_num': 0, 'first_num': 0,
                                     'is_den': 0, 'raw_actions': defaultdict(float)})
        c['cost'] += row['cost']; c['imp'] += row['imp']; c['clk'] += row['clk']; c['conv'] += row['conv']
        if row['imp'] and row['is']:
            c['is_num'] += row['is'] * row['imp']; c['top_num'] += row['top_is'] * row['imp']
            c['first_num'] += row['first_is'] * row['imp']; c['is_den'] += row['imp']

    overall_raw = defaultdict(float)
    for (cid, d, act), v in actions_d.items():
        if not inr(d):
            continue
        overall_raw[act] += v
        if cid in by_camp:
            by_camp[cid]['raw_actions'][act] += v

    for c in by_camp.values():
        c['is'] = c['is_num'] / c['is_den'] * 100 if c['is_den'] else 0
        c['top'] = c['top_num'] / c['is_den'] * 100 if c['is_den'] else 0
        c['first'] = c['first_num'] / c['is_den'] * 100 if c['is_den'] else 0
        c['actions'] = group_actions(c['raw_actions'])
        derive(c)

    overall = {k: sum(c[k] for c in by_camp.values()) for k in ('cost', 'imp', 'clk', 'conv')}
    overall['actions'] = group_actions(overall_raw)
    derive(overall)
    return {'overall': overall, 'by_camp': by_camp}


def daily_chart(metrics_d, a, b, leads_log):
    """Денні точки всередині періоду. Відносні метрики без знаменника (ціна ліда в день
    без лідів, ціна конверсії без конверсій тощо) = None — графік такі точки пропускає, а не малює 0."""
    days, d = [], a
    while d <= b:
        days.append(fmt(d)); d += timedelta(days=1)
    per = {x: {'cost': 0, 'imp': 0, 'clk': 0, 'conv': 0, 'leads': 0} for x in days}
    for (cid, ds), row in metrics_d.items():
        if ds in per:
            for k in ('cost', 'imp', 'clk', 'conv'):
                per[ds][k] += row[k]
    for ld, _ in leads_log:
        if fmt(ld) in per:
            per[fmt(ld)]['leads'] += 1
    for o in per.values():
        derive(o)
        o['cpl'] = o['cost'] / o['leads'] if o['leads'] else None
        if not o['conv']: o['cpa'] = None
        if not o['clk']: o['cpc'] = None; o['cr'] = None
        if not o['imp']: o['ctr'] = None
    keys = [('spend', 'cost'), ('leads', 'leads'), ('cpl', 'cpl'), ('conversions', 'conv'),
            ('cpa', 'cpa'), ('clicks', 'clk'), ('impressions', 'imp'), ('cpc', 'cpc'),
            ('ctr', 'ctr'), ('cr', 'cr')]
    r2 = lambda v: None if v is None else round(v, 2)
    return {'labels': [date.fromisoformat(x).strftime('%d.%m') for x in days],
            'series': {out: [r2(per[x][k]) for x in days] for out, k in keys}}


# ────── збірка періоду ──────

def pct_delta(cur, prev):
    if cur is None or prev is None or prev == 0:
        return None
    return round((cur - prev) / prev * 100, 2)


def build_period(agg, agg_prev, a, b, prev_range, leads, leads_prev, keywords, lead_types=None, lead_types_prev=None):
    o = agg['overall']
    p = agg_prev['overall'] if agg_prev else None

    cpl = o['cost'] / leads if leads else None
    cpl_prev = (p['cost'] / leads_prev) if (p and leads_prev and p['cost'] > 0) else None

    def kpi(key, label, cur, prv, unit, inverted=False, as_int=False):
        if as_int:
            cur = int(round(cur)) if cur is not None else None
            prv = int(round(prv)) if prv is not None else None
        else:
            cur = round(cur, 2) if cur is not None else None
            prv = round(prv, 2) if prv is not None else None
        return {'key': key, 'label': label, 'value': cur, 'unit': unit,
                'delta_pct': pct_delta(cur, prv), 'prev': prv, 'delta_inverted': inverted}

    P = (lambda k: p[k]) if p else (lambda k: None)
    kpi_main = [
        kpi('spend', 'Бюджет', o['cost'], P('cost'), 'грн', True),
        kpi('leads', 'Ліди (підтверджені)', leads, leads_prev if p else None, '', as_int=True),
        kpi('cpl', 'Ціна ліда', cpl, cpl_prev, 'грн', True),
        kpi('conversions', 'Конверсії (основні)', o['conv'], P('conv'), '', as_int=True),
    ]
    kpi_sec = [
        kpi('cpa', 'Ціна конверсії', o['cpa'] or None, (P('cpa') or None) if p else None, 'грн', True),
        kpi('clicks', 'Кліки', o['clk'], P('clk'), '', as_int=True),
        kpi('cpc', 'CPC (ціна кліку)', o['cpc'], P('cpc'), 'грн', True),
        kpi('ctr', 'CTR', o['ctr'], P('ctr'), '%'),
    ]

    def row(name, cur, prv, unit, inverted=False, bold=False):
        r = {'name': name, 'current': round(cur, 2) if cur is not None else None,
             'previous': round(prv, 2) if prv is not None else None, 'unit': unit}
        if inverted: r['delta_inverted'] = True
        if bold: r['bold'] = True
        return r

    metrics = [
        row('Бюджет', o['cost'], P('cost'), 'грн', True),
        row('Покази', o['imp'], P('imp'), ''),
        row('Кліки', o['clk'], P('clk'), ''),
        row('CPC (ціна за клік)', o['cpc'], P('cpc'), 'грн', True),
        row('CTR (клікабельність)', o['ctr'], P('ctr'), '%'),
        row('Кіл-ть конверсій (основних)', o['conv'], P('conv'), '', bold=True),
        row('Ціна конверсії', o['cpa'] or None, (P('cpa') or None) if p else None, 'грн', True),
        row('Конверсія сайту', o['cr'], P('cr'), '%'),
        row('Кіл-ть лідів (підтверджених)', leads, leads_prev if p else None, '', bold=True),
    ]
    lt, ltp = lead_types or {}, lead_types_prev or {}
    for t in sorted(set(lt) | set(ltp), key=lambda x: (-lt.get(x, 0), x)):
        metrics.append(row(f'· {t}', lt.get(t, 0), ltp.get(t, 0) if p else None, ''))
    metrics.append(row('Ціна ліда', cpl, cpl_prev, 'грн', True, bold=True))

    pa = p['actions'] if p else {}
    actions = [row(g, o['actions'].get(g, 0), pa.get(g, 0) if p else None, '')
               for g, _, always in ACTION_GROUPS
               if always or o['actions'].get(g) or pa.get(g)]

    camps = []
    for cid, c in agg['by_camp'].items():
        if c['cost'] <= 0 and c['conv'] <= 0:
            continue
        pc = agg_prev['by_camp'].get(cid) if agg_prev else None
        Q = (lambda k: pc[k]) if pc else (lambda k: None)
        details = [
            row('Витрати', c['cost'], Q('cost'), 'грн', True),
            row('Покази', c['imp'], Q('imp'), ''),
            row('Кліки', c['clk'], Q('clk'), ''),
            row('CTR', c['ctr'], Q('ctr'), '%'),
            row('CPC', c['cpc'], Q('cpc'), 'грн', True),
            row('Конверсії (основні)', c['conv'], Q('conv'), ''),
            row('Ціна конверсії', c['cpa'] or None, (Q('cpa') or None) if pc else None, 'грн', True),
            row('Конверсія сайту', c['cr'], Q('cr'), '%'),
        ]
        pca = pc['actions'] if pc else {}
        for g, _, _ in ACTION_GROUPS:
            if c['actions'].get(g) or pca.get(g):
                details.append(row(f'· {g}', c['actions'].get(g, 0), pca.get(g, 0) if pc else None, ''))
        if CTYPE.get(c['channel'], 'Search') == 'Search':
            details += [
                row('Частка показів (IS)', c['is'], Q('is'), '%'),
                row('Показів у верхній частині', c['top'], Q('top'), '%'),
                row('Показів на 1-й позиції', c['first'], Q('first'), '%'),
            ]
        kws = keywords.get(cid, [])
        top = kws[:TOP_KEYWORDS]
        top_spend = sum(k['spend'] for k in top)
        camps.append({
            'name': c['name'], 'type': CTYPE.get(c['channel'], 'Search'),
            'summary': {
                'spend': round(c['cost'], 2), 'clicks': c['clk'], 'ctr': round(c['ctr'], 2),
                'cpc': round(c['cpc'], 2), 'conversions': round(c['conv'], 2),
                'cpa': round(c['cpa'], 2) if c['conv'] else None,
            },
            'details': details,
            'keywords': top,
            'keywords_meta': {
                'total_with_impr': len(kws),
                'top_share_pct': round(top_spend / c['cost'] * 100, 1) if c['cost'] else 0,
            },
        })
    camps.sort(key=lambda x: -x['summary']['spend'])

    return {
        'label': label_period(a, b),
        'period': {'current': {'from': fmt(a), 'to': fmt(b)},
                   'previous': {'from': fmt(prev_range[0]), 'to': fmt(prev_range[1])} if prev_range else None},
        'kpi': kpi_main, 'kpi_secondary': kpi_sec,
        'metrics': metrics, 'actions': actions, 'campaigns': camps,
    }


def month_plan():
    """[(a, b, prev_range, partial)] — завершені місяці + поточний «місяць до вчора».
    Завершений місяць порівнюється з попереднім повним місяцем (для першого — з місяцем
    до старту реклами: витрат 0, але ліди сайту є). Поточний неповний — з тими ж днями
    попереднього місяця (1..N vs 1..N), щоб порівняння було чесним."""
    def prev_full(a):
        pe = a - timedelta(days=1)
        return (pe.replace(day=1), pe)

    plan = [(a, b, prev_full(a), False) for a, b in monthly_ranges(FIRST_MONTH, LAST_MONTH_END)]
    yesterday = _TODAY - timedelta(days=1)
    cur_start = yesterday.replace(day=1)
    if cur_start > LAST_MONTH_END and cur_start >= FIRST_MONTH:
        pa, pe = prev_full(cur_start)
        n = (yesterday - cur_start).days
        plan.append((cur_start, yesterday, (pa, min(pa + timedelta(days=n), pe)), True))
    return plan


def build_project(pid):
    configure(pid)
    print(f'=== {pid}: {P["name"]} ({CID})')
    leads_log = fetch_leads()
    print(f'Leads log: {len(leads_log)} rows')
    weeks = weekly_ranges(FIRST_MONDAY, LAST_SUNDAY_END)
    week_plan = [(a, b, weeks[i - 1] if i else None, False) for i, (a, b) in enumerate(weeks)]
    months = month_plan()

    all_ranges = [(a, b) for a, b, _, _ in week_plan + months] + [p for _, _, p, _ in week_plan + months if p]
    full_from = min(a for a, _ in all_ranges)
    full_to = max(b for _, b in all_ranges)
    print(f'Fetching {full_from}..{full_to} ...')
    metrics_d = fetch_metrics(full_from, full_to)
    actions_d = fetch_actions(full_from, full_to)
    print(f'  {len(metrics_d)} (campaign, day) rows, {len(actions_d)} action rows')

    # Основні конверсії = стовпець «Конверсії» (metrics.conversions) + добір force_primary (див. docstring)
    backfill = fetch_forced_backfill(full_from, full_to)
    if backfill:
        print(f'  force_primary backfill: +{sum(backfill.values()):.0f} conv')
    for key, v in backfill.items():
        if key in metrics_d:
            metrics_d[key]['conv'] += v
    for key, v in backfill.items():  # конверсія в день без рядка метрик — не губимо
        if key not in metrics_d and v:
            any_row = next((r for (c, _), r in metrics_d.items() if c == key[0]), None)
            metrics_d[key] = {'name': any_row['name'] if any_row else str(key[0]),
                              'channel': any_row['channel'] if any_row else 'SEARCH',
                              'cost': 0, 'imp': 0, 'clk': 0, 'conv': v,
                              'is': 0, 'top_is': 0, 'first_is': 0}

    def build_all(plan):
        out = []
        for a, b, prev, partial in plan:
            agg = agg_period(metrics_d, actions_d, a, b)
            agg_prev = agg_period(metrics_d, actions_d, *prev) if prev else None
            leads, types = leads_in(leads_log, a, b)
            leads_prev, types_prev = leads_in(leads_log, *prev) if prev else (None, None)
            per = build_period(agg, agg_prev, a, b, prev, leads, leads_prev, fetch_keywords(a, b),
                               types, types_prev)
            per['chart'] = daily_chart(metrics_d, a, b, leads_log)
            if partial:
                per['partial'] = True
            out.append(per)
        return out

    data = {
        'client': {'name': P['name'], 'logo': P['logo'], 'id': pid},
        'agency': {'name': 'Bohatyrov Marketing'},
        'updated_at': datetime.now().isoformat() + 'Z',
        'source': 'google_ads_api',
        'weekly': build_all(week_plan),
        'monthly': build_all(months),
    }
    path = os.path.join(HERE, P['out'])
    with open(path, 'w') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f'OK: {len(data["weekly"])} weeks, {len(data["monthly"])} months → {path}')
    for kind in ('weekly', 'monthly'):
        if not data[kind]:
            continue
        lw = data[kind][-1]
        k = {x['key']: x['value'] for x in lw['kpi'] + lw['kpi_secondary']}
        print(f'Latest {kind} ({lw["label"]}{", partial" if lw.get("partial") else ""}): spend={k["spend"]} '
              f'conv={k["conversions"]} leads={k["leads"]} cpl={k["cpl"]} clicks={k["clicks"]} '
              f'campaigns={len(lw["campaigns"])}')


def main():
    arg = sys.argv[1] if len(sys.argv) > 1 else 'all'
    for pid in (PROJECTS if arg == 'all' else [arg]):
        build_project(pid)


if __name__ == '__main__':
    main()
