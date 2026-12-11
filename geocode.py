import json
import urllib.parse
import urllib.request

NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "event-map-personal-project/0.1 (local use)"

# NYC bounding box, used as a soft bias so short queries like
# "Washington Square Park" resolve to the NYC one, not a namesake elsewhere.
NYC_VIEWBOX = "-74.3,40.9,-73.6,40.5"  # left,top,right,bottom


def geocode(query):
    """Resolve a free-text place name or address to coordinates.

    Returns {"lat": float, "lng": float, "display_name": str} or None if
    nothing matched.
    """
    params = {
        "q": query,
        "format": "json",
        "limit": 1,
        "viewbox": NYC_VIEWBOX,
        "bounded": 0,  # bias toward NYC but don't exclude real matches elsewhere
    }
    url = f"{NOMINATIM_URL}?{urllib.parse.urlencode(params)}"
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})

    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            results = json.loads(resp.read())
    except Exception as exc:
        return {"error": f"geocoding request failed: {exc}"}

    if not results:
        return None

    top = results[0]
    return {
        "lat": float(top["lat"]),
        "lng": float(top["lon"]),
        "display_name": top["display_name"],
    }
