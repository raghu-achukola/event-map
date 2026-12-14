from datetime import date

DAY_ABBR = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
DAY_FULL = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
DAY_LABEL = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

_EPOCH = date(1970, 1, 1)


def unix_day(at_date_str):
    """Days since the Unix epoch for an ISO date string. Used to check
    N-week recurrence (e.g. biweekly): two dates recur on the same cycle
    iff their unix_day values are congruent mod (7 * N)."""
    return (date.fromisoformat(at_date_str) - _EPOCH).days


def phase_for(start_date_str, interval_days):
    """The phase an event_hours row should store so that start_date_str
    itself (the recurrence's first occurrence) matches."""
    return unix_day(start_date_str) % interval_days


def month_week_for(start_date_str):
    """Which occurrence of its weekday start_date_str is within its month
    (1 = first, 4 = fourth, ...), for 'Nth weekday of the month' recurrence."""
    return (date.fromisoformat(start_date_str).day - 1) // 7 + 1


def _ordinal(n):
    suffix = "th" if 11 <= n % 100 <= 13 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def _day_index(token):
    token = token.strip().lower()
    if token in DAY_ABBR:
        return DAY_ABBR.index(token)
    if token in DAY_FULL:
        return DAY_FULL.index(token)
    raise ValueError(f"unknown day name: {token}")


def _expand_day_key(key):
    """'mon' -> [0]; 'mon-fri' -> [0,1,2,3,4]; 'fri-sun' -> [4,5,6] (wraps if needed)."""
    parts = key.split("-")
    if len(parts) == 1:
        return [_day_index(parts[0])]
    if len(parts) != 2:
        raise ValueError(f"invalid day range: {key}")
    start, end = _day_index(parts[0]), _day_index(parts[1])
    days, i = [], start
    while True:
        days.append(i)
        if i == end:
            break
        i = (i + 1) % 7
    return days


def parse_hours(hours_input):
    """Accepts either a dict {"mon-fri": "11:00-20:00", "sat-sun": "10:00-20:00"}
    or the equivalent string shorthand "mon-fri:11:00-20:00, sat-sun:10:00-20:00".
    Returns [(day_of_week, open, close), ...].
    """
    if isinstance(hours_input, str):
        hours_input = dict(
            [p.strip() for p in segment.split(":", 1)]
            for segment in hours_input.split(",")
            if segment.strip()
        )

    rows = []
    for key, value in hours_input.items():
        days = _expand_day_key(key)
        open_t, close_t = [p.strip() for p in value.split("-")]
        for d in days:
            rows.append((d, open_t, close_t))
    return rows


def _time_in_range(t, open_t, close_t):
    if open_t <= close_t:
        return open_t <= t <= close_t
    return t >= open_t or t <= close_t  # wraps past midnight


def is_open_at(event, at_date_str, at_time_str):
    """event is a dict with start_date, end_date, start_time, end_time, hours
    (hours = list of {"day_of_week", "open_time", "close_time"})."""
    end_date = event.get("end_date") or event["start_date"]
    if not (event["start_date"] <= at_date_str <= end_date):
        return False

    weekday = date.fromisoformat(at_date_str).weekday()
    weekly_hours = event.get("hours") or []

    if weekly_hours:
        # Narrow down to rows whose weekday AND recurrence cadence (plain
        # weekly, every-N-weeks, or Nth-weekday-of-month) match this date --
        # this must happen even for a date-only query (at_time_str is None),
        # otherwise a Sunday-only or Wednesday-only event would incorrectly
        # show up on every day just for falling inside its overall date range.
        cadence_matches = []
        for h in weekly_hours:
            if h["day_of_week"] != weekday:
                continue
            month_week = h.get("month_week")
            if month_week is not None:
                if month_week_for(at_date_str) != month_week:
                    continue  # right weekday, wrong occurrence within the month
            else:
                interval_days = h.get("interval_days") or 7
                if interval_days != 7 and unix_day(at_date_str) % interval_days != h.get("phase"):
                    continue  # right weekday, wrong week of an N-week cycle (e.g. biweekly)
            cadence_matches.append(h)

        if not cadence_matches:
            return False
        if at_time_str is None:
            return True  # date-only query: being open at all on this day is enough
        return any(_time_in_range(at_time_str, m["open_time"], m["close_time"]) for m in cadence_matches)

    if at_time_str is None:
        return True  # no weekly hours at all -> every day in range counts as open

    open_t, close_t = event.get("start_time"), event.get("end_time")
    if not open_t or not close_t:
        return True  # no hours specified at all -> treat as all-day
    return _time_in_range(at_time_str, open_t, close_t)


def format_hours_summary(weekly_hours):
    """Group contiguous days with identical hours into compact ranges,
    e.g. [(0,11:00,20:00)...(4,...)] + [(5,10:00,20:00),(6,...)] ->
    'Mon-Fri 11:00-20:00, Sat-Sun 10:00-20:00'."""
    if not weekly_hours:
        return None
    by_day = {}
    for h in weekly_hours:
        by_day.setdefault(h["day_of_week"], []).append(
            (h["open_time"], h["close_time"], h.get("interval_days") or 7, h.get("month_week"))
        )
    for d in by_day:
        by_day[d] = tuple(sorted(by_day[d], key=lambda w: (w[0], w[1])))

    groups = []
    d = 0
    while d < 7:
        if d not in by_day:
            d += 1
            continue
        start = d
        windows = by_day[d]
        while d + 1 < 7 and by_day.get(d + 1) == windows:
            d += 1
        groups.append((start, d, windows))
        d += 1
    parts = []
    for start, end, windows in groups:
        label = DAY_LABEL[start] if start == end else f"{DAY_LABEL[start]}-{DAY_LABEL[end]}"
        window_strs = []
        for open_t, close_t, interval_days, month_week in windows:
            if month_week is not None:
                cadence = f" ({_ordinal(month_week)} of month)"
            elif interval_days != 7:
                cadence = f" (every {interval_days // 7} wks)"
            else:
                cadence = ""
            window_strs.append(f"{open_t}-{close_t}{cadence}")
        parts.append(f"{label} {', '.join(window_strs)}")
    return ", ".join(parts)
