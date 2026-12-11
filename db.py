import os
import sqlite3
from pathlib import Path

# Data lives outside the application code path by default (./data/), and can
# be pointed anywhere else (e.g. a synced folder outside the repo entirely)
# via EVENT_MAP_DB_PATH. This keeps the actual event data out of version
# control while the app code gets committed normally.
DB_PATH = Path(os.environ.get("EVENT_MAP_DB_PATH", Path(__file__).parent / "data" / "events.db"))
DB_PATH.parent.mkdir(parents=True, exist_ok=True)

SCHEMA = """
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    description TEXT,
    lat REAL NOT NULL,
    lng REAL NOT NULL,
    address TEXT,
    described_address TEXT,
    start_date TEXT NOT NULL,
    start_time TEXT,
    end_date TEXT,
    end_time TEXT,
    url TEXT
);

CREATE TABLE IF NOT EXISTS event_categories (
    event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    category TEXT NOT NULL,
    PRIMARY KEY (event_id, category)
);

CREATE INDEX IF NOT EXISTS idx_event_categories_category ON event_categories(category);

-- day_of_week: 0=Monday .. 6=Sunday (Python date.weekday() convention).
-- Only used for events whose hours vary by weekday (e.g. a holiday market
-- open 11-8 on weekdays, 10-8 on weekends). Events without rows here fall
-- back to the simple start_time/end_time on the events row, applied to
-- every day in [start_date, end_date].
-- interval_days/phase support N-week recurrence (e.g. biweekly = 14): a row
-- only matches a candidate date when that date's days-since-epoch count is
-- congruent to `phase` mod `interval_days`. interval_days=7 (the default)
-- makes phase irrelevant -- every week on day_of_week matches, as before.
-- PK includes open_time (not just event_id+day_of_week) so a day can carry
-- more than one window, e.g. a lunch session and a late-night session.
-- month_week supports "Nth weekday of the month" recurrence (e.g. a book
-- club on the 4th Tuesday) -- a different shape than interval_days/phase
-- since months aren't a fixed number of days. When set, a row matches a
-- candidate date iff day_of_week matches AND ((day_of_month-1)//7)+1 ==
-- month_week; interval_days/phase are ignored for that row.
CREATE TABLE IF NOT EXISTS event_hours (
    event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
    day_of_week INTEGER NOT NULL CHECK (day_of_week BETWEEN 0 AND 6),
    open_time TEXT NOT NULL,
    close_time TEXT NOT NULL,
    interval_days INTEGER NOT NULL DEFAULT 7,
    phase INTEGER,
    month_week INTEGER,
    PRIMARY KEY (event_id, day_of_week, open_time)
);

-- Happy hour pricing, boiled down to the three core categories so they're
-- comparable/filterable across bars. cocktail/beer/wine_price are the exact
-- discounted $ amount (resolve "half off" / "$X off" to the actual price
-- when the base price is known). Anything that doesn't reduce to one of
-- those three numbers (oyster specials, % off food, late-night-only windows,
-- etc.) goes in notes as free text.
CREATE TABLE IF NOT EXISTS happy_hour (
    event_id INTEGER PRIMARY KEY REFERENCES events(id) ON DELETE CASCADE,
    cocktail_price REAL,
    beer_price REAL,
    wine_price REAL,
    notes TEXT
);
"""


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def _migrate(conn):
    """Add columns to an existing db created before they existed, without
    touching data already in it."""
    existing_cols = {row["name"] for row in conn.execute("PRAGMA table_info(events)")}
    if "described_address" not in existing_cols:
        conn.execute("ALTER TABLE events ADD COLUMN described_address TEXT")
        conn.commit()

    existing_hours_cols = {row["name"] for row in conn.execute("PRAGMA table_info(event_hours)")}
    if "interval_days" not in existing_hours_cols:
        conn.execute("ALTER TABLE event_hours ADD COLUMN interval_days INTEGER NOT NULL DEFAULT 7")
        conn.execute("ALTER TABLE event_hours ADD COLUMN phase INTEGER")
        conn.commit()
        existing_hours_cols.update({"interval_days", "phase"})
    if "month_week" not in existing_hours_cols:
        conn.execute("ALTER TABLE event_hours ADD COLUMN month_week INTEGER")
        conn.commit()

    hours_table_sql = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'event_hours'"
    ).fetchone()
    if hours_table_sql and "day_of_week, open_time" not in hours_table_sql["sql"]:
        existing_hours_cols = {row["name"] for row in conn.execute("PRAGMA table_info(event_hours)")}
        month_week_select = "month_week" if "month_week" in existing_hours_cols else "NULL"
        conn.executescript(f"""
            CREATE TABLE event_hours_new (
                event_id INTEGER NOT NULL REFERENCES events(id) ON DELETE CASCADE,
                day_of_week INTEGER NOT NULL CHECK (day_of_week BETWEEN 0 AND 6),
                open_time TEXT NOT NULL,
                close_time TEXT NOT NULL,
                interval_days INTEGER NOT NULL DEFAULT 7,
                phase INTEGER,
                month_week INTEGER,
                PRIMARY KEY (event_id, day_of_week, open_time)
            );
            INSERT INTO event_hours_new SELECT event_id, day_of_week, open_time, close_time, interval_days, phase, {month_week_select} FROM event_hours;
            DROP TABLE event_hours;
            ALTER TABLE event_hours_new RENAME TO event_hours;
        """)
        conn.commit()


def init_db():
    conn = get_connection()
    try:
        conn.executescript(SCHEMA)
        _migrate(conn)
    finally:
        conn.close()


if __name__ == "__main__":
    init_db()
