import json
import mimetypes
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs

from db import get_connection, init_db
from geocode import geocode
from hours import format_hours_summary, is_open_at, parse_hours

PUBLIC_DIR = Path(__file__).parent / "public"
PORT = 3131


class Handler(BaseHTTPRequestHandler):
    def _send_json(self, data, status=200):
        body = json.dumps(data).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_static(self, rel_path):
        if rel_path == "" or rel_path == "/":
            rel_path = "index.html"
        file_path = (PUBLIC_DIR / rel_path.lstrip("/")).resolve()
        if PUBLIC_DIR.resolve() not in file_path.parents and file_path != PUBLIC_DIR.resolve():
            self.send_response(403)
            self.end_headers()
            return
        if not file_path.is_file():
            self.send_response(404)
            self.end_headers()
            return
        content_type, _ = mimetypes.guess_type(str(file_path))
        body = file_path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", content_type or "application/octet-stream")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/events":
            self._handle_get_events(parse_qs(parsed.query))
        elif parsed.path == "/api/categories":
            self._handle_get_categories()
        elif parsed.path == "/api/geocode":
            self._handle_geocode(parse_qs(parsed.query))
        else:
            self._send_static(parsed.path)

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path == "/api/events":
            self._handle_create_event()
        else:
            self.send_response(404)
            self.end_headers()

    def do_DELETE(self):
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/events/"):
            event_id = parsed.path.rsplit("/", 1)[-1]
            self._handle_delete_event(event_id)
        else:
            self.send_response(404)
            self.end_headers()

    def do_PATCH(self):
        parsed = urlparse(self.path)
        if parsed.path.startswith("/api/events/"):
            event_id = parsed.path.rsplit("/", 1)[-1]
            self._handle_update_event(event_id)
        else:
            self.send_response(404)
            self.end_headers()

    def _handle_get_events(self, query):
        sql = "SELECT * FROM events WHERE 1=1"
        params = []
        if "category" in query:
            sql += " AND id IN (SELECT event_id FROM event_categories WHERE category = ?)"
            params.append(query["category"][0])
        if "from" in query:
            sql += " AND start_date >= ?"
            params.append(query["from"][0])
        if "to" in query:
            sql += " AND start_date <= ?"
            params.append(query["to"][0])
        sql += " ORDER BY start_date, start_time"

        conn = get_connection()
        try:
            rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
            self._attach_categories(conn, rows)
            self._attach_hours(conn, rows)
            self._attach_happy_hour(conn, rows)

            at_date, at_time = self._resolve_time_filter(query)
            if at_date is not None:
                rows = [r for r in rows if is_open_at(r, at_date, at_time)]

            self._send_json(rows)
        finally:
            conn.close()

    @staticmethod
    def _resolve_time_filter(query):
        """Returns (at_date, at_time) or (None, None) if no time filter requested.
        at_time may be None (date-only filter)."""
        if "open_now" in query:
            now = datetime.now()
            return now.strftime("%Y-%m-%d"), now.strftime("%H:%M")
        if "at_date" in query:
            return query["at_date"][0], (query.get("at_time") or [None])[0]
        return None, None

    def _attach_categories(self, conn, rows):
        if not rows:
            return
        ids = [r["id"] for r in rows]
        placeholders = ",".join("?" * len(ids))
        # "Community" is a catch-all tag; sort it last so a more specific
        # category (e.g. Transit, Sports) wins for marker/calendar color.
        cat_rows = conn.execute(
            f"""SELECT event_id, category FROM event_categories
                WHERE event_id IN ({placeholders})
                ORDER BY (category = 'Community'), category""",
            ids,
        ).fetchall()
        by_event = {}
        for cr in cat_rows:
            by_event.setdefault(cr["event_id"], []).append(cr["category"])
        for r in rows:
            r["categories"] = by_event.get(r["id"], [])

    def _attach_hours(self, conn, rows):
        if not rows:
            return
        ids = [r["id"] for r in rows]
        placeholders = ",".join("?" * len(ids))
        hour_rows = conn.execute(
            f"SELECT event_id, day_of_week, open_time, close_time, interval_days, phase, month_week FROM event_hours "
            f"WHERE event_id IN ({placeholders}) ORDER BY day_of_week",
            ids,
        ).fetchall()
        by_event = {}
        for hr in hour_rows:
            by_event.setdefault(hr["event_id"], []).append(
                {
                    "day_of_week": hr["day_of_week"],
                    "open_time": hr["open_time"],
                    "close_time": hr["close_time"],
                    "interval_days": hr["interval_days"],
                    "phase": hr["phase"],
                    "month_week": hr["month_week"],
                }
            )
        for r in rows:
            r["hours"] = by_event.get(r["id"], [])
            r["hours_summary"] = format_hours_summary(r["hours"])

    def _attach_happy_hour(self, conn, rows):
        if not rows:
            return
        ids = [r["id"] for r in rows]
        placeholders = ",".join("?" * len(ids))
        hh_rows = conn.execute(
            f"SELECT event_id, cocktail_price, beer_price, wine_price, notes FROM happy_hour "
            f"WHERE event_id IN ({placeholders})",
            ids,
        ).fetchall()
        by_event = {hh["event_id"]: dict(hh) for hh in hh_rows}
        for r in rows:
            r["happy_hour"] = by_event.get(r["id"])

    def _handle_get_categories(self):
        conn = get_connection()
        try:
            rows = conn.execute(
                "SELECT DISTINCT category FROM event_categories ORDER BY (category = 'Community'), category"
            ).fetchall()
            self._send_json([r["category"] for r in rows])
        finally:
            conn.close()

    def _handle_geocode(self, query):
        q = (query.get("q") or [""])[0].strip()
        if not q:
            self._send_json({"error": "missing q param"}, 400)
            return
        result = geocode(q)
        if result is None:
            self._send_json({"error": f"no match found for '{q}'"}, 404)
            return
        if "error" in result:
            self._send_json(result, 502)
            return
        self._send_json(result)

    def _handle_create_event(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length else b"{}"
        try:
            body = json.loads(raw)
        except json.JSONDecodeError:
            self._send_json({"error": "invalid JSON"}, 400)
            return

        required = ["title", "start_date"]
        if any(not body.get(f) for f in required):
            self._send_json({"error": "title, start_date are required"}, 400)
            return

        categories = self._parse_categories(body)
        if not categories:
            self._send_json({"error": "at least one category is required"}, 400)
            return

        lat, lng, address = body.get("lat"), body.get("lng"), body.get("address")
        place = body.get("place")
        described_address = body.get("described_address") or place

        if (lat is None or lng is None) and place:
            geo = geocode(place)
            if geo is None:
                self._send_json({"error": f"couldn't find a location for '{place}'"}, 422)
                return
            if "error" in geo:
                self._send_json({"error": geo["error"]}, 502)
                return
            lat, lng = geo["lat"], geo["lng"]
            address = address or geo["display_name"]

        if lat is None or lng is None:
            self._send_json({"error": "provide either lat/lng or a place to geocode"}, 400)
            return

        weekly_hours = []
        if body.get("hours"):
            try:
                weekly_hours = parse_hours(body["hours"])
            except ValueError as exc:
                self._send_json({"error": f"invalid hours: {exc}"}, 400)
                return

        conn = get_connection()
        try:
            cur = conn.execute(
                """
                INSERT INTO events
                    (title, description, lat, lng, address, described_address, start_date, start_time, end_date, end_time, url)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    body["title"],
                    body.get("description"),
                    lat,
                    lng,
                    address,
                    described_address,
                    body["start_date"],
                    body.get("start_time"),
                    body.get("end_date") or body["start_date"],
                    body.get("end_time"),
                    body.get("url"),
                ),
            )
            event_id = cur.lastrowid
            conn.executemany(
                "INSERT INTO event_categories (event_id, category) VALUES (?, ?)",
                [(event_id, cat) for cat in categories],
            )
            if weekly_hours:
                conn.executemany(
                    "INSERT INTO event_hours (event_id, day_of_week, open_time, close_time) VALUES (?, ?, ?, ?)",
                    [(event_id, d, o, c) for d, o, c in weekly_hours],
                )
            conn.commit()
            row = dict(conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone())
            self._attach_categories(conn, [row])
            self._attach_hours(conn, [row])
            self._send_json(row, 201)
        finally:
            conn.close()

    def _handle_update_event(self, event_id):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length else b"{}"
        try:
            body = json.loads(raw)
        except json.JSONDecodeError:
            self._send_json({"error": "invalid JSON"}, 400)
            return

        conn = get_connection()
        try:
            existing = conn.execute("SELECT id FROM events WHERE id = ?", (event_id,)).fetchone()
            if existing is None:
                self._send_json({"error": "event not found"}, 404)
                return

            # Simple column fields: only touch what's actually present in the body.
            column_fields = ["title", "description", "lat", "lng", "address", "described_address",
                              "start_date", "start_time", "end_date", "end_time", "url"]
            updates = {f: body[f] for f in column_fields if f in body}

            place = body.get("place")
            if place and "lat" not in body and "lng" not in body:
                geo = geocode(place)
                if geo is None:
                    self._send_json({"error": f"couldn't find a location for '{place}'"}, 422)
                    return
                if "error" in geo:
                    self._send_json({"error": geo["error"]}, 502)
                    return
                updates["lat"], updates["lng"] = geo["lat"], geo["lng"]
                updates["address"] = body.get("address") or geo["display_name"]
                updates.setdefault("described_address", body.get("described_address") or place)

            if updates:
                set_clause = ", ".join(f"{k} = ?" for k in updates)
                conn.execute(f"UPDATE events SET {set_clause} WHERE id = ?", (*updates.values(), event_id))

            if "categories" in body or "category" in body:
                categories = self._parse_categories(body)
                if not categories:
                    self._send_json({"error": "at least one category is required"}, 400)
                    return
                conn.execute("DELETE FROM event_categories WHERE event_id = ?", (event_id,))
                conn.executemany(
                    "INSERT INTO event_categories (event_id, category) VALUES (?, ?)",
                    [(event_id, cat) for cat in categories],
                )

            if "hours" in body:
                conn.execute("DELETE FROM event_hours WHERE event_id = ?", (event_id,))
                if body["hours"]:
                    try:
                        weekly_hours = parse_hours(body["hours"])
                    except ValueError as exc:
                        self._send_json({"error": f"invalid hours: {exc}"}, 400)
                        return
                    conn.executemany(
                        "INSERT INTO event_hours (event_id, day_of_week, open_time, close_time) VALUES (?, ?, ?, ?)",
                        [(event_id, d, o, c) for d, o, c in weekly_hours],
                    )

            conn.commit()
            row = dict(conn.execute("SELECT * FROM events WHERE id = ?", (event_id,)).fetchone())
            self._attach_categories(conn, [row])
            self._attach_hours(conn, [row])
            self._send_json(row)
        finally:
            conn.close()

    @staticmethod
    def _parse_categories(body):
        raw = body.get("categories")
        if raw is None:
            raw = body.get("category")
        if raw is None:
            return []
        if isinstance(raw, str):
            parts = raw.split(",")
        else:
            parts = raw
        seen = []
        for p in parts:
            p = str(p).strip()
            if p and p not in seen:
                seen.append(p)
        return seen

    def _handle_delete_event(self, event_id):
        conn = get_connection()
        try:
            conn.execute("DELETE FROM events WHERE id = ?", (event_id,))
            conn.commit()
        finally:
            conn.close()
        self.send_response(204)
        self.end_headers()

    def log_message(self, format, *args):
        pass


def main():
    init_db()
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"event-map running at http://localhost:{PORT}")
    server.serve_forever()


if __name__ == "__main__":
    main()
