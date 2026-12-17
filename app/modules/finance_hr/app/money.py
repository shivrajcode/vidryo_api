"""Exact money and BS date helpers. The model must not add these numbers."""

MONTH_LENGTHS = {
    1: 31, 2: 31, 3: 32, 4: 32, 5: 31, 6: 31,
    7: 30, 8: 30, 9: 29, 10: 29, 11: 30, 12: 30,
}

# Demo "today" matches the live rojesh dashboard when we checked it.
TODAY = (2083, 8, 29)
CLOSED_DAYS = {"2083-08-10"}


def bs_str(y, m, d):
    return f"{y:04d}-{m:02d}-{d:02d}"


def add_days(y, m, d, n):
    y, m, d = y, m, d + n
    while d > MONTH_LENGTHS[m]:
        d -= MONTH_LENGTHS[m]
        m += 1
        if m > 12:
            m = 1
            y += 1
    while d < 1:
        m -= 1
        if m < 1:
            m = 12
            y -= 1
        d += MONTH_LENGTHS[m]
    return y, m, d


def grouped(n):
    n = int(n)
    sign = "-" if n < 0 else ""
    s = str(abs(n))
    if len(s) <= 3:
        return sign + s
    tail, head = s[-3:], s[:-3]
    parts = []
    while head:
        parts.append(head[-2:])
        head = head[:-2]
    parts.reverse()
    return sign + ",".join(parts) + "," + tail


def rupee(n):
    return "Rs " + grouped(n)


def months_overdue(due, today=TODAY):
    y, m, d = due
    ty, tm, td = today
    months = (ty - y) * 12 + (tm - m)
    if td < d:
        months -= 1
    if months > 0:
        return months
    if (y, m, d) < today:
        return 0
    return -1


def fee_bucket(due, today=TODAY):
    months = months_overdue(due, today)
    if months < 0:
        return None
    if months == 0:
        return "under_1m"
    if months <= 3:
        return "1_to_3m"
    return "over_3m"


def month_bounds(year, month):
    return bs_str(year, month, 1), bs_str(year, month, MONTH_LENGTHS[month])
