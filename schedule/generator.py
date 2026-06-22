import calendar
from datetime import date, datetime, timedelta
from typing import Optional
from config import STATUS_COLORS, STATUS_LABELS, STATUS_CANCELLED

TIME_SLOTS = [f"{h:02d}:{m:02d}" for h in range(8, 23) for m in (0, 30)]


def _time_to_minutes(t: str) -> int:
    try:
        h, m = t.split(":")
        return int(h) * 60 + int(m)
    except Exception:
        return 0


def _order_spans_slot(order: dict, slot: str) -> bool:
    start = order.get("time_start", "")
    end = order.get("time_end", "")
    if not start or not end:
        return False
    slot_min = _time_to_minutes(slot)
    start_min = _time_to_minutes(start)
    end_min = _time_to_minutes(end)
    return start_min <= slot_min < end_min


def generate_monthly_schedule(year: int, month: int, orders: list[dict], special_dates: list[str] = None) -> str:
    special_dates = special_dates or []
    cal = calendar.monthcalendar(year, month)
    month_days = []
    for week in cal:
        for d in week:
            if d != 0:
                month_days.append(date(year, month, d))

    date_orders: dict[str, list[dict]] = {}
    for d in month_days:
        ds = d.strftime("%Y-%m-%d")
        date_orders[ds] = [o for o in orders if o.get("activity_date") == ds and o.get("status") != STATUS_CANCELLED]

    weekday_names = ["一", "二", "三", "四", "五", "六", "日"]
    month_zh = f"{year}年{month:02d}月"

    html_parts = [f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="UTF-8">
<title>{month_zh} 活動時間表</title>
<style>
  @import url('https://fonts.googleapis.com/css2?family=Noto+Sans+TC:wght@400;500;700&display=swap');
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{
    font-family: 'Noto Sans TC', Arial, sans-serif;
    font-size: 11px;
    background: #f5f5f5;
    color: #222;
  }}
  h1 {{
    text-align: center;
    padding: 12px;
    background: #1565C0;
    color: #fff;
    font-size: 16px;
    letter-spacing: 2px;
  }}
  .legend {{
    display: flex;
    gap: 10px;
    padding: 8px 14px;
    background: #fff;
    border-bottom: 1px solid #ddd;
    flex-wrap: wrap;
  }}
  .legend-item {{
    display: flex;
    align-items: center;
    gap: 4px;
    font-size: 10px;
  }}
  .legend-dot {{
    width: 12px;
    height: 12px;
    border-radius: 2px;
    border: 1px solid #aaa;
  }}
  .schedule-wrap {{
    overflow-x: auto;
  }}
  table.sched {{
    border-collapse: collapse;
    width: 100%;
    min-width: 900px;
    background: #fff;
  }}
  table.sched th, table.sched td {{
    border: 1px solid #ddd;
    padding: 2px 4px;
    vertical-align: top;
  }}
  .th-time {{
    background: #37474F;
    color: #fff;
    font-size: 10px;
    min-width: 52px;
    text-align: center;
    font-weight: 500;
  }}
  .th-date {{
    background: #1565C0;
    color: #fff;
    text-align: center;
    font-size: 10px;
    min-width: 110px;
    padding: 4px 6px;
  }}
  .th-date.special {{
    background: #E65100;
  }}
  .th-date.weekend {{
    background: #283593;
  }}
  .th-date .day-num {{
    font-size: 16px;
    font-weight: 700;
    line-height: 1.2;
  }}
  .th-date .day-week {{
    font-size: 9px;
    opacity: 0.85;
  }}
  .time-cell {{
    background: #ECEFF1;
    text-align: center;
    font-size: 9px;
    color: #546E7A;
    padding: 2px 4px;
    white-space: nowrap;
  }}
  .order-cell {{
    min-height: 22px;
    font-size: 9px;
  }}
  .order-block {{
    border-radius: 3px;
    padding: 2px 4px;
    margin: 1px 0;
    border-left: 3px solid rgba(0,0,0,0.2);
    line-height: 1.4;
  }}
  .order-block .ob-service {{ font-weight: 700; font-size: 9.5px; }}
  .order-block .ob-meta {{ color: rgba(0,0,0,0.6); font-size: 8.5px; }}
  .boat-count-badge {{
    display: inline-block;
    background: #1565C0;
    color: #fff;
    border-radius: 10px;
    padding: 0 5px;
    font-size: 8px;
    font-weight: 700;
  }}
  .conflict {{ background: #FFCDD2 !important; }}
  .empty-cell {{ background: #FAFAFA; }}
  .total-row th, .total-row td {{
    background: #F3F4F6;
    font-size: 9px;
    text-align: center;
  }}
</style>
</head>
<body>
<h1>🐉 海泓龍舟 {month_zh} 活動時間表</h1>
<div class="legend">
"""]

    for status, color in STATUS_COLORS.items():
        label = STATUS_LABELS.get(status, status)
        html_parts.append(f'  <div class="legend-item"><div class="legend-dot" style="background:{color}"></div>{label}</div>\n')

    html_parts.append("""</div>
<div class="schedule-wrap">
<table class="sched">
<thead>
<tr>
  <th class="th-time">時間</th>
""")

    for d in month_days:
        ds = d.strftime("%Y-%m-%d")
        wd = weekday_names[d.weekday()]
        is_special = ds in special_dates
        is_weekend = d.weekday() >= 5
        extra_class = "special" if is_special else ("weekend" if is_weekend else "")
        html_parts.append(
            f'  <th class="th-date {extra_class}">'
            f'<div class="day-num">{d.day}</div>'
            f'<div class="day-week">（{wd}）</div>'
            + (" 🌟" if is_special else "")
            + "</th>\n"
        )

    html_parts.append("</tr>\n</thead>\n<tbody>\n")

    for slot in TIME_SLOTS:
        html_parts.append(f'<tr>\n  <td class="time-cell">{slot}</td>\n')
        for d in month_days:
            ds = d.strftime("%Y-%m-%d")
            day_orders = date_orders.get(ds, [])
            slot_orders = [o for o in day_orders if _order_spans_slot(o, slot)]

            total_boats = sum(int(o.get("boat_count", 0) or 0) for o in slot_orders)
            is_conflict = total_boats > 10

            if slot_orders:
                cell_class = "order-cell" + (" conflict" if is_conflict else "")
                html_parts.append(f'  <td class="{cell_class}">\n')
                for o in slot_orders:
                    color = STATUS_COLORS.get(o.get("status", ""), "#eee")
                    handler = o.get("handler", "")
                    client = o.get("client_org", "")[:8]
                    boats = o.get("boat_count", "")
                    amount = o.get("total_amount", "")
                    svc = o.get("service_type", "")[:10]
                    html_parts.append(
                        f'    <div class="order-block" style="background:{color}">\n'
                        f'      <div class="ob-service">{svc}</div>\n'
                        f'      <div class="ob-meta">'
                        f'{client} @{handler} '
                        f'<span class="boat-count-badge">⛵{boats}</span> '
                        f'HK${amount}'
                        f'</div>\n'
                        f'    </div>\n'
                    )
                html_parts.append("  </td>\n")
            else:
                html_parts.append('  <td class="empty-cell"></td>\n')
        html_parts.append("</tr>\n")

    html_parts.append("""<tr class="total-row">
  <th>總計</th>
""")
    for d in month_days:
        ds = d.strftime("%Y-%m-%d")
        day_orders = date_orders.get(ds, [])
        n = len(day_orders)
        boats = sum(int(o.get("boat_count", 0) or 0) for o in day_orders)
        if n:
            html_parts.append(f'  <td>{n}單 ⛵{boats}</td>\n')
        else:
            html_parts.append("  <td>—</td>\n")
    html_parts.append("</tr>\n</tbody>\n</table>\n</div>\n</body>\n</html>")

    return "".join(html_parts)


def generate_daily_schedule(target_date: str, orders: list[dict]) -> str:
    try:
        d = datetime.strptime(target_date, "%Y-%m-%d").date()
    except ValueError:
        d = date.today()

    weekday_names = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]
    date_label = f"{d.year}年{d.month:02d}月{d.day:02d}日 {weekday_names[d.weekday()]}"

    day_orders = [o for o in orders if o.get("activity_date") == target_date and o.get("status") != STATUS_CANCELLED]

    html_parts = [f"""<!DOCTYPE html>
<html lang="zh-Hant">
<head>
<meta charset="UTF-8">
<title>{date_label} 時間表</title>
<style>
  @import url('https://fonts.googleapis.com/css2?family=Noto+Sans+TC:wght@400;700&display=swap');
  * {{ box-sizing: border-box; margin: 0; padding: 0; }}
  body {{ font-family: 'Noto Sans TC', Arial, sans-serif; font-size: 12px; background: #f5f5f5; color: #222; }}
  h1 {{ padding: 12px; background: #1565C0; color: #fff; font-size: 15px; text-align: center; }}
  .timeline {{ max-width: 700px; margin: 16px auto; }}
  .slot {{ display: flex; gap: 10px; margin-bottom: 4px; align-items: flex-start; }}
  .slot-time {{ min-width: 60px; text-align: right; color: #546E7A; font-size: 10px; padding-top: 5px; }}
  .slot-line {{ width: 2px; background: #ccc; margin: 0 6px; min-height: 24px; }}
  .slot-content {{ flex: 1; }}
  .order-card {{
    border-radius: 6px;
    padding: 8px 12px;
    margin-bottom: 4px;
    border-left: 4px solid rgba(0,0,0,0.25);
  }}
  .oc-title {{ font-weight: 700; font-size: 12px; }}
  .oc-meta {{ font-size: 10px; color: rgba(0,0,0,0.6); margin-top: 2px; }}
  .oc-amount {{ font-size: 11px; font-weight: 700; color: #1565C0; margin-top: 2px; }}
  .empty {{ color: #bbb; font-size: 10px; padding: 4px 0; }}
</style>
</head>
<body>
<h1>🐉 海泓龍舟 {date_label}</h1>
<div class="timeline">
"""]

    if not day_orders:
        html_parts.append('<div style="text-align:center; padding:30px; color:#999;">今日暫無活動</div>')
    else:
        for o in sorted(day_orders, key=lambda x: _time_to_minutes(x.get("time_start", "00:00"))):
            color = STATUS_COLORS.get(o.get("status", ""), "#eee")
            status_label = STATUS_LABELS.get(o.get("status", ""), o.get("status", ""))
            html_parts.append(f"""
  <div class="order-card" style="background:{color}">
    <div class="oc-title">{o.get('service_type', '—')} — {o.get('client_org', '—')}</div>
    <div class="oc-meta">
      ⏰ {o.get('time_start', '—')} - {o.get('time_end', '—')} &nbsp;|&nbsp;
      ⛵ {o.get('boat_count', '—')} 艘 &nbsp;|&nbsp;
      @{o.get('handler', '—')} &nbsp;|&nbsp;
      {status_label}
    </div>
    <div class="oc-meta">聯絡：{o.get('client_contact', '—')} {o.get('client_phone', '')}</div>
    <div class="oc-amount">HK${float(o.get('total_amount', 0)):,.0f}</div>
    <div class="oc-meta" style="font-size:9px; color:#777;">{o.get('doc_number', '')}</div>
  </div>
""")

    html_parts.append("</div>\n</body>\n</html>")
    return "".join(html_parts)
