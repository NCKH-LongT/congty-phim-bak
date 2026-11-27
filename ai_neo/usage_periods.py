"""Calendar reporting periods in Vietnam time; database timestamps remain UTC."""

from datetime import date, datetime, time, timedelta, timezone
import re


VIETNAM_TIME = timezone(timedelta(hours=7))
PERIODS = {'all': 'Tất cả thời gian', 'day': 'Theo ngày', 'week': 'Theo tuần', 'month': 'Theo tháng'}


def usage_window(period='all', on_date=''):
    if period not in PERIODS:
        raise ValueError('Chọn thống kê theo ngày, tuần, tháng hoặc tất cả thời gian.')
    if on_date and not re.fullmatch(r'\d{4}-\d{2}-\d{2}', on_date):
        raise ValueError('Ngày lọc phải có định dạng YYYY-MM-DD.')
    try:
        anchor = date.fromisoformat(on_date) if on_date else datetime.now(VIETNAM_TIME).date()
        start = anchor
        if period == 'week':
            start -= timedelta(days=start.weekday())
        elif period == 'month':
            start = start.replace(day=1)
        if period == 'month':
            end = start.replace(year=start.year + 1, month=1) if start.month == 12 else start.replace(month=start.month + 1)
        else:
            end = start + timedelta(days=7 if period == 'week' else 1)
        lower = datetime.combine(start, time.min, VIETNAM_TIME).astimezone(timezone.utc)
        upper = datetime.combine(end, time.min, VIETNAM_TIME).astimezone(timezone.utc)
    except (ValueError, OverflowError) as error:
        raise ValueError('Ngày lọc không hợp lệ hoặc nằm ngoài phạm vi hỗ trợ.') from error
    label = 'Tất cả thời gian' if period == 'all' else f'{start:%d/%m/%Y} – {end - timedelta(days=1):%d/%m/%Y}'
    if period == 'day':
        label = f'Ngày {start:%d/%m/%Y}'
    return {'period': period, 'date': anchor.isoformat(), 'label': label,
            'start': lower.isoformat(sep=' ', timespec='seconds')[:19] if period != 'all' else None,
            'end': upper.isoformat(sep=' ', timespec='seconds')[:19] if period != 'all' else None}


def usage_time_clause(window, alias='u'):
    if not window['start']:
        return '', ()
    return f' AND {alias}.created_at>=? AND {alias}.created_at<?', (window['start'], window['end'])
