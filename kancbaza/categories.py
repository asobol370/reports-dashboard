"""
Kancbaza — блок «Категорії товарів: витрати на рекламу → фактична віддача» (місячні звіти).

ВИТРАТИ ПО КАТЕГОРІЇ (Google Ads):
  • товарна частина PMax/Shopping — shopping_performance_view по product_item_id (= артикул Horoshop,
    суфікс «_ru» відрізаємо) → категорія товару з каталогу Horoshop. Тут точно.
  • не-товарна частина (пошук, PMax поза товарною стрічкою) НЕ розмазується:
      – кампанія явно під категорію (CAMPAIGN_ROW_RULES) → в цю категорію;
      – PMax/Shopping, у якої ≥ DOMINANT_SHARE товарних витрат в одній категорії → залишок туди ж;
      – решта → «Не розподілено» з підрядками (бренд / Пакунок / загальні PMax / інше).
  • Meta — CSV без розбивки по товарах → окремий рядок «Meta (без розбивки)».

ФАКТИЧНА ВІДДАЧА (Horoshop):
  • замовлення місяця з utm_source=google + utm_medium cpc/ppc/paid, статуси як у дашборді (2,3,6);
    скасовані (4) не враховуються; статус 2 «в роботі» показується окремо (wip).
  • виручка рахується ПО ПОЗИЦІЯХ замовлення за категорією товару; якщо на замовлення діяла
    знижка/купон — позиції пропорційно масштабуються до total_sum.
"""
from collections import defaultdict

# ─────────── КОНФІГ (правити тут) ───────────
MARGIN_DEFAULT = 0.47
PAPER_ROW = 'Папір офісний (А4, А3, кольоровий)'
MARGINS = {          # маржа по рядку таблиці; решта — MARGIN_DEFAULT
    PAPER_ROW: 0.20,
}

# Рядок таблиці за шляхом категорії Horoshop: перший збіг префікса; інакше — категорія 1-го рівня.
ROW_RULES = [
    ('Офіс/Папір та вироби з паперу/Папір офісний', PAPER_ROW),
    ('Офіс/Папір та вироби з паперу', 'Офіс · блокноти, конверти, етикетки та ін. паперове'),
    ('Офіс', 'Офіс · приладдя, папки, письмове'),
]
UNKNOWN_ROW = 'Товари, яких уже немає в каталозі'
OTHER_ROW = 'Інші категорії'
MINOR_SHARE = 0.01   # категорія з часткою < 1% і витрат, і виручки → в «Інші категорії»

# Порядок для не-товарної частини кампанії (пошук, PMax поза товарною стрічкою):
# 1) кампанія явно під категорію (ключове слово в назві, lower-case) → цей рядок;
CAMPAIGN_ROW_RULES = [
    ('папір', PAPER_ROW),
    ('cosmetic', 'Косметика та аксесуари'),
    ('косметик', 'Косметика та аксесуари'),
]
# 2) бренд / програма / загальні → підрядки «Не розподілено»;
UNALLOC_RULES = [
    ('brand', 'Бренд (пошук за назвою магазину)'),
    ('пакунок', 'Пакунок Школяра (замовлення з різних категорій)'),
    ('general', 'Загальні PMax: показ поза товарною стрічкою'),
    ('загальн', 'Загальні PMax: показ поза товарною стрічкою'),
]
# 3) тематична PMax/Shopping, у якої ≥ DOMINANT_SHARE товарних витрат в одній категорії → туди ж;
DOMINANT_SHARE = 0.90
# 4) решта → «Не розподілено».
UNALLOC_PMAX = 'Інші PMax: показ поза товарною стрічкою'
UNALLOC_OTHER = 'Інші пошукові / загальні кампанії'

ROAS_MIN_SPEND = 300   # грн: менше — ROAS не показуємо (реклама майже не крутилась, цифра без сенсу)

SUCCESS_STATUSES = {2, 3, 6}
WIP_STATUSES = {2}
GOOGLE_PAID = lambda s, m: s == 'google' and m in ('cpc', 'ppc', 'paid')
META_PAID = lambda s, m: s in ('facebook', 'instagram', 'fb', 'ig') and m in ('cpc', 'ppc', 'paid')


# ─────────── helpers ───────────
def sdiv(a, b):
    return a / b if b else 0


def norm_path(p):
    return '/'.join(s.strip() for s in (p or '').split('/') if s.strip())


def base_row(path):
    if not path:
        return UNKNOWN_ROW
    for prefix, row in ROW_RULES:
        if path == prefix or path.startswith(prefix):
            return row
    return path.split('/')[0]


def margin_of(row):
    return MARGINS.get(row, MARGIN_DEFAULT)


def article_of_item(item_id):
    return (item_id or '').split('_')[0].strip()


def pct_delta(cur, prev):
    if not prev:
        return None
    return round((cur - prev) / prev * 100, 1)


# ─────────── джерела ───────────
def google_products(gs, cid, date_from, date_to):
    """Товарні рядки PMax/Shopping: [(campaign_id, item_id, cost, conv_value)]."""
    q = f"""
      SELECT campaign.id, segments.product_item_id, metrics.cost_micros, metrics.conversions_value
      FROM shopping_performance_view
      WHERE segments.date BETWEEN '{date_from}' AND '{date_to}'
    """
    out = []
    for r in gs.search(customer_id=cid, query=q):
        out.append((r.campaign.id, r.segments.product_item_id,
                    r.metrics.cost_micros / 1e6, r.metrics.conversions_value))
    return out


# ─────────── розрахунок «сирих» сум по базових рядках ───────────
def raw_month(a, b, orders, catalog, spv, g_daily, meta_hits):
    """
    orders  — сирі замовлення Horoshop (усі), фільтруємо тут
    catalog — {article: 'шлях/категорії'}
    spv     — google_products() за місяць
    g_daily — {(date, campaign_id): {name, channel_type, spend, revenue, ...}} (як у build_data)
    """
    days = set()
    d = a
    from datetime import timedelta
    while d <= b:
        days.add(d.strftime('%Y-%m-%d'))
        d += timedelta(days=1)

    rows = defaultdict(lambda: {'spend': 0.0, 'cab': 0.0, 'spend_shop': 0.0, 'spend_campaign': 0.0,
                                'fact': 0.0, 'wip': 0.0, 'orders': set(), 'lines': 0, 'units': 0})

    # 1) кампанії місяця
    camp = defaultdict(lambda: {'name': '', 'type': '', 'spend': 0.0, 'cab': 0.0})
    for (dd, cid), r in g_daily.items():
        if dd in days:
            c = camp[cid]
            c['name'], c['type'] = r['name'], r['channel_type']
            c['spend'] += r['spend']
            c['cab'] += r['revenue']

    # 2) товарна частина
    shop_by_camp = defaultdict(lambda: {'spend': 0.0, 'cab': 0.0, 'by_row': defaultdict(float)})
    for cid, item, cost, cv in spv:
        row = base_row(catalog.get(article_of_item(item)))
        rows[row]['spend'] += cost
        rows[row]['spend_shop'] += cost
        rows[row]['cab'] += cv
        s = shop_by_camp[cid]
        s['spend'] += cost
        s['cab'] += cv
        s['by_row'][row] += cost

    # 3) не-товарна частина кожної кампанії
    unalloc = defaultdict(lambda: {'spend': 0.0, 'cab': 0.0, 'campaigns': []})
    allocated_campaigns = []
    for cid, c in camp.items():
        s = shop_by_camp.get(cid, {'spend': 0.0, 'cab': 0.0, 'by_row': {}})
        rest_spend = c['spend'] - s['spend']
        rest_cab = c['cab'] - s['cab']
        if abs(rest_spend) < 0.005 and abs(rest_cab) < 0.005:
            continue
        nm = c['name'].lower()
        top_row, top_share = None, 0
        if s['spend'] > 0:
            top_row, top_spend = max(s['by_row'].items(), key=lambda kv: kv[1])
            top_share = top_spend / s['spend']
        target = next((row for kw, row in CAMPAIGN_ROW_RULES if kw in nm), None)
        how = 'назва кампанії'
        grp = None if target else next((g for kw, g in UNALLOC_RULES if kw in nm), None)
        if not target and not grp and top_row and top_share >= DOMINANT_SHARE:
            target, how = top_row, f'{top_share * 100:.0f}% товарних витрат кампанії'
        if target:
            rows[target]['spend'] += rest_spend
            rows[target]['spend_campaign'] += rest_spend
            rows[target]['cab'] += rest_cab
            allocated_campaigns.append({'campaign': c['name'], 'row': target, 'spend': round(rest_spend, 2), 'how': how})
            continue
        if not grp:
            grp = UNALLOC_PMAX if c['type'] in ('PERFORMANCE_MAX', 'SHOPPING') else UNALLOC_OTHER
        u = unalloc[grp]
        u['spend'] += rest_spend
        u['cab'] += rest_cab
        u['campaigns'].append({'name': c['name'], 'spend': round(rest_spend, 2),
                               'shop_top_row': top_row, 'shop_top_share': round(top_share * 100)})

    # 4) фактична виручка по позиціях
    g_orders = []
    meta_fact = {'fact': 0.0, 'orders': 0}
    for o in orders:
        if o['stat_created'][:10] not in days or int(o['stat_status']) not in SUCCESS_STATUSES:
            continue
        an = o.get('analytics') or {}
        src = (an.get('utm_source') or '').lower()
        med = (an.get('utm_medium') or '').lower()
        if META_PAID(src, med):
            meta_fact['fact'] += float(o['total_sum'])
            meta_fact['orders'] += 1
            continue
        if not GOOGLE_PAID(src, med):
            continue
        g_orders.append(o)
        lines = [p for p in o.get('products') or [] if float(p.get('total_price') or 0) > 0 or p.get('type') == 'product']
        lsum = sum(float(p.get('total_price') or 0) for p in lines)
        k = sdiv(float(o['total_sum']), lsum) if lsum else 0
        wip = int(o['stat_status']) in WIP_STATUSES
        for p in lines:
            row = base_row(catalog.get(p.get('article')))
            v = float(p.get('total_price') or 0) * k
            r = rows[row]
            r['fact'] += v
            if wip:
                r['wip'] += v
            r['orders'].add(o['order_id'])
            r['lines'] += 1
            r['units'] += int(p.get('quantity') or 0)

    meta = None
    if meta_hits is not None:
        meta = {'spend': sum(r['spend'] for r in meta_hits), 'cab': sum(r['revenue'] for r in meta_hits), **meta_fact}

    return {
        'rows': rows, 'unalloc': unalloc, 'allocated_campaigns': allocated_campaigns, 'meta': meta,
        'google_spend': sum(c['spend'] for c in camp.values()),
        'google_cab': sum(c['cab'] for c in camp.values()),
        'google_fact': sum(float(o['total_sum']) for o in g_orders),
        'google_wip': sum(float(o['total_sum']) for o in g_orders if int(o['stat_status']) in WIP_STATUSES),
        'google_orders': len(g_orders),
        'shop_spend': sum(s['spend'] for s in shop_by_camp.values()),
    }


# ─────────── фінальний блок для data.json ───────────
def build_block(cur, prev):
    tot_spend = cur['google_spend']
    tot_fact = cur['google_fact']

    # мінорні категорії → «Інші категорії» (за поточним місяцем; попередній групуємо так само)
    main_rows = set()
    for name, r in cur['rows'].items():
        if name == UNKNOWN_ROW:
            continue
        if sdiv(r['spend'], tot_spend) >= MINOR_SHARE or sdiv(r['fact'], tot_fact) >= MINOR_SHARE:
            main_rows.add(name)

    def group(raw_rows):
        g = defaultdict(lambda: {'spend': 0.0, 'cab': 0.0, 'spend_shop': 0.0, 'spend_campaign': 0.0,
                                 'fact': 0.0, 'wip': 0.0, 'orders': set(), 'lines': 0, 'units': 0,
                                 'members': [], 'margin_x_fact': 0.0})
        for name, r in raw_rows.items():
            key = name if name in main_rows else OTHER_ROW
            t = g[key]
            for k in ('spend', 'cab', 'spend_shop', 'spend_campaign', 'fact', 'wip', 'lines', 'units'):
                t[k] += r[k]
            t['orders'] |= r['orders']
            t['margin_x_fact'] += r['fact'] * margin_of(name)
            if key == OTHER_ROW and (r['spend'] > 0.5 or r['fact'] > 0.5):
                t['members'].append(name)
        return g

    gc = group(cur['rows'])
    gp = group(prev['rows']) if prev else {}

    out_rows = []
    for name, r in gc.items():
        if r['spend'] < 0.5 and r['fact'] < 0.5:
            continue
        m = sdiv(r['margin_x_fact'], r['fact']) if r['fact'] else margin_of(name)
        p = gp.get(name)
        roas_ok = r['spend'] >= ROAS_MIN_SPEND
        roas_fact = sdiv(r['fact'], r['spend']) * 100 if roas_ok else None
        out_rows.append({
            'name': name,
            'other': name == OTHER_ROW,
            'members': sorted(r['members']),
            'spend': round(r['spend'], 2),
            'spend_shop': round(r['spend_shop'], 2),
            'spend_campaign': round(r['spend_campaign'], 2),
            'spend_pct': round(sdiv(r['spend'], tot_spend) * 100, 1),
            'cab': round(r['cab'], 2),
            'fact': round(r['fact'], 2),
            'fact_wip': round(r['wip'], 2),
            'fact_pct': round(sdiv(r['fact'], tot_fact) * 100, 1),
            'orders': len(r['orders']), 'lines': r['lines'], 'units': r['units'],
            'roas_cab': round(sdiv(r['cab'], r['spend']) * 100, 0) if roas_ok else None,
            'roas_fact': round(roas_fact, 0) if roas_fact is not None else None,
            'low_spend': not roas_ok,
            'margin': round(m, 3),
            'breakeven_roas': round(100 / m, 0) if m else None,
            'below_breakeven': (roas_fact is not None and m and roas_fact < 100 / m),
            'margin_result': round(r['fact'] * m - r['spend'], 0),
            'prev_spend': round(p['spend'], 2) if p else None,
            'prev_fact': round(p['fact'], 2) if p else None,
            'd_spend': pct_delta(r['spend'], p['spend']) if p else None,
            'd_fact': pct_delta(r['fact'], p['fact']) if p else None,
        })
    out_rows.sort(key=lambda x: (x['other'], -(x['spend'] + x['fact'] / 10)))

    pu = prev['unalloc'] if prev else {}
    un_parts = []
    for name, u in sorted(cur['unalloc'].items(), key=lambda kv: -kv[1]['spend']):
        if u['spend'] < 0.5 and abs(u['cab']) < 0.5:
            continue
        pp = pu.get(name)
        un_parts.append({
            'name': name, 'spend': round(u['spend'], 2),
            'spend_pct': round(sdiv(u['spend'], tot_spend) * 100, 1),
            'cab': round(u['cab'], 2),
            'roas_cab': round(sdiv(u['cab'], u['spend']) * 100, 0) if u['spend'] > 0.5 else None,
            'campaigns': sorted(u['campaigns'], key=lambda c: -c['spend']),
            'd_spend': pct_delta(u['spend'], pp['spend']) if pp else None,
        })
    un_spend = sum(u['spend'] for u in cur['unalloc'].values())
    un_cab = sum(u['cab'] for u in cur['unalloc'].values())
    prev_un = sum(u['spend'] for u in pu.values()) if prev else None

    margin_total_x = sum(r['margin_x_fact'] for r in gc.values())
    wm = sdiv(margin_total_x, tot_fact)
    prev_tot = prev['google_spend'] if prev else None
    prev_fact = prev['google_fact'] if prev else None

    meta = None
    if cur['meta']:
        mm = cur['meta']
        pm = (prev or {}).get('meta') or None
        meta = {
            'spend': round(mm['spend'], 2), 'cab': round(mm['cab'], 2),
            'fact': round(mm['fact'], 2), 'orders': mm['orders'],
            'roas_cab': round(sdiv(mm['cab'], mm['spend']) * 100, 0) if mm['spend'] else None,
            'roas_fact': round(sdiv(mm['fact'], mm['spend']) * 100, 0) if mm['spend'] else None,
            'margin': MARGIN_DEFAULT, 'breakeven_roas': round(100 / MARGIN_DEFAULT, 0),
            'below_breakeven': bool(mm['spend'] and sdiv(mm['fact'], mm['spend']) < 1 / MARGIN_DEFAULT),
            'margin_result': round(mm['fact'] * MARGIN_DEFAULT - mm['spend'], 0),
            'd_spend': pct_delta(mm['spend'], pm['spend']) if pm else None,
            'd_fact': pct_delta(mm['fact'], pm['fact']) if pm else None,
        }

    rows_spend = sum(r['spend'] for r in gc.values())
    rows_fact = sum(r['fact'] for r in gc.values())
    rows_cab = sum(r['cab'] for r in gc.values())
    checks = {
        'google_spend': round(tot_spend, 2),
        'rows_plus_unalloc_spend': round(rows_spend + un_spend, 2),
        'spend_diff': round(tot_spend - rows_spend - un_spend, 2),
        'google_cab': round(cur['google_cab'], 2),
        'rows_plus_unalloc_cab': round(rows_cab + un_cab, 2),
        'google_fact_orders_total_sum': round(tot_fact, 2),
        'rows_fact': round(rows_fact, 2),
        'fact_diff': round(tot_fact - rows_fact, 2),
    }

    return {
        'rows': out_rows,
        'unallocated': {
            'spend': round(un_spend, 2), 'spend_pct': round(sdiv(un_spend, tot_spend) * 100, 1),
            'cab': round(un_cab, 2),
            'roas_cab': round(sdiv(un_cab, un_spend) * 100, 0) if un_spend else None,
            'd_spend': pct_delta(un_spend, prev_un) if prev else None,
            'parts': un_parts,
        },
        'allocated_by_campaign': cur['allocated_campaigns'],
        'meta': meta,
        'total': {
            'spend': round(tot_spend, 2), 'cab': round(cur['google_cab'], 2),
            'fact': round(tot_fact, 2), 'fact_wip': round(cur['google_wip'], 2),
            'orders': cur['google_orders'],
            'shop_spend_pct': round(sdiv(cur['shop_spend'], tot_spend) * 100, 1),
            'roas_cab': round(sdiv(cur['google_cab'], tot_spend) * 100, 0),
            'roas_fact': round(sdiv(tot_fact, tot_spend) * 100, 0),
            'margin': round(wm, 3),
            'breakeven_roas': round(100 / wm, 0) if wm else None,
            'below_breakeven': bool(wm and sdiv(tot_fact, tot_spend) < 1 / wm),
            'margin_result': round(margin_total_x - tot_spend, 0),
            'd_spend': pct_delta(tot_spend, prev_tot) if prev else None,
            'd_fact': pct_delta(tot_fact, prev_fact) if prev else None,
        },
        'config': {
            'margin_default': MARGIN_DEFAULT,
            'margins': MARGINS,
            'roas_min_spend': ROAS_MIN_SPEND,
        },
        'checks': checks,
    }
