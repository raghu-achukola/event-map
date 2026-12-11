const CATEGORY_COLORS = {
  Music: "#e11d48",
  Food: "#f59e0b",
  Art: "#8b5cf6",
  Sports: "#059669",
  Community: "#2563eb",
  DSA: "#dc2626",
  Books: "#0d9488",
  Transit: "#7e22ce",
  Film: "#be185d",
  Markets: "#ca8a04",
  Museums: "#0891b2",
  Coworking: "#ea580c",
  Lecture: "#65a30d",
  "Language Learning": "#16a34a",
  Bar: "#c026d3"
};
const DEFAULT_COLOR = "#6b7280";

function colorFor(category) {
  return CATEGORY_COLORS[category] || DEFAULT_COLOR;
}

let allEvents = [];
let activeCategories = new Set();
let timeFilter = null; // { at_date, at_time? } or null for no filter
let map, markerLayer;
let calendarCursor = new Date();

async function loadData() {
  const eventsUrl = timeFilter
    ? `/api/events?${new URLSearchParams(timeFilter).toString()}`
    : "/api/events";

  const [events, categories] = await Promise.all([
    fetch(eventsUrl).then((r) => r.json()),
    fetch("/api/categories").then((r) => r.json())
  ]);
  allEvents = events;
  if (activeCategories.size === 0) activeCategories = new Set(categories);
  renderCategoryFilters(categories);
  renderCategoryOptions(categories);
  renderAll();
}

function renderCategoryOptions(categories) {
  const datalist = document.getElementById("category-options");
  datalist.innerHTML = "";
  categories.forEach((cat) => {
    const option = document.createElement("option");
    option.value = cat;
    datalist.appendChild(option);
  });
}

function openAddEventModal() {
  document.getElementById("add-event-modal").classList.remove("hidden");
  const status = document.getElementById("add-event-status");
  status.textContent = "";
  status.className = "";
}

function closeAddEventModal() {
  document.getElementById("add-event-modal").classList.add("hidden");
  document.getElementById("add-event-form").reset();
}

async function handleAddEventSubmit(e) {
  e.preventDefault();
  const form = e.target;
  const status = document.getElementById("add-event-status");
  const data = Object.fromEntries(new FormData(form).entries());

  status.textContent = "Looking up location…";
  status.className = "pending";

  try {
    const res = await fetch("/api/events", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(data)
    });
    const body = await res.json();

    if (!res.ok) {
      status.textContent = body.error || "Something went wrong.";
      status.className = "error";
      return;
    }

    status.textContent = `Saved at: ${body.address}`;
    status.className = "success";
    await loadData();
    showMapView();
    map.setView([body.lat, body.lng], 15);
    setTimeout(closeAddEventModal, 900);
  } catch (err) {
    status.textContent = "Network error, try again.";
    status.className = "error";
  }
}

function applyTimeFilter() {
  const dateVal = document.getElementById("filter-date").value;
  const timeVal = document.getElementById("filter-time").value;
  const status = document.getElementById("time-filter-status");

  if (!dateVal) {
    status.textContent = "Pick a date first.";
    return;
  }
  timeFilter = timeVal ? { at_date: dateVal, at_time: timeVal } : { at_date: dateVal };
  status.textContent = timeVal
    ? `Showing events open on ${dateVal} at ${timeVal}`
    : `Showing events happening on ${dateVal}`;
  loadData();
}

function clearTimeFilter() {
  timeFilter = null;
  document.getElementById("filter-date").value = "";
  document.getElementById("filter-time").value = "";
  document.getElementById("time-filter-status").textContent = "";
  loadData();
}

function filterOpenNow() {
  const now = new Date();
  const pad = (n) => String(n).padStart(2, "0");
  const dateStr = `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
  const timeStr = `${pad(now.getHours())}:${pad(now.getMinutes())}`;
  document.getElementById("filter-date").value = dateStr;
  document.getElementById("filter-time").value = timeStr;
  applyTimeFilter();
}

function renderCategoryFilters(categories) {
  const container = document.getElementById("category-filters");
  container.innerHTML = "";
  categories.forEach((cat) => {
    const label = document.createElement("label");
    const checkbox = document.createElement("input");
    checkbox.type = "checkbox";
    checkbox.checked = activeCategories.has(cat);
    checkbox.addEventListener("change", () => {
      if (checkbox.checked) activeCategories.add(cat);
      else activeCategories.delete(cat);
      renderAll();
    });
    const swatch = document.createElement("span");
    swatch.style.display = "inline-block";
    swatch.style.width = "10px";
    swatch.style.height = "10px";
    swatch.style.borderRadius = "50%";
    swatch.style.background = colorFor(cat);
    label.appendChild(checkbox);
    label.appendChild(swatch);
    label.appendChild(document.createTextNode(cat));
    container.appendChild(label);
  });
}

function visibleEvents() {
  return allEvents.filter((e) => e.categories.some((c) => activeCategories.has(c)));
}

function primaryColor(ev) {
  return colorFor(ev.categories[0]);
}

function renderAll() {
  renderMap();
  renderSidebarList();
  renderCalendar();
}

const ESRI_ATTRIBUTION = "Tiles &copy; Esri";

function initMap() {
  map = L.map("map").setView([40.7128, -74.006], 12);

  const baseLayers = {
    "Light Gray": L.tileLayer(
      "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}",
      { attribution: ESRI_ATTRIBUTION, maxZoom: 19, maxNativeZoom: 16 }
    ),
    "Dark Gray": L.tileLayer(
      "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}",
      { attribution: ESRI_ATTRIBUTION, maxZoom: 19, maxNativeZoom: 16 }
    ),
    "OSM Standard": L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
      attribution: "&copy; OpenStreetMap contributors",
      maxZoom: 19
    })
  };

  baseLayers["Light Gray"].addTo(map);
  L.control.layers(baseLayers).addTo(map);

  markerLayer = L.layerGroup().addTo(map);
}

function happyHourHtml(hh) {
  if (!hh) return "";
  const parts = [];
  if (hh.cocktail_price != null) parts.push(`🍸 $${hh.cocktail_price}`);
  if (hh.wine_price != null) parts.push(`🍷 $${hh.wine_price}`);
  if (hh.beer_price != null) parts.push(`🍺 $${hh.beer_price}`);
  if (parts.length === 0 && !hh.notes) return "";
  return `
    <div class="popup-happy-hour">
      ${parts.join(" &middot; ")}
      ${hh.notes ? `<div class="popup-described">${escapeHtml(hh.notes)}</div>` : ""}
    </div>
  `;
}

function eventPopupHtml(ev) {
  const dateRange =
    ev.end_date && ev.end_date !== ev.start_date
      ? `${formatDate(ev.start_date)} – ${formatDate(ev.end_date)}`
      : formatDate(ev.start_date);
  const timeInfo = ev.hours_summary || (ev.start_time ? ev.start_time + (ev.end_time ? "–" + ev.end_time : "") : "");

  const showResolved = ev.address && ev.address !== ev.described_address;
  const primaryAddress = ev.described_address || ev.address;

  return `
    <b>${escapeHtml(ev.title)}</b>
    ${escapeHtml(ev.categories.join(", "))} &middot; ${dateRange}${timeInfo ? "<br/>" + escapeHtml(timeInfo) : ""}<br/>
    ${primaryAddress ? escapeHtml(primaryAddress) + "<br/>" : ""}
    ${showResolved ? `<span class="popup-described">resolved: ${escapeHtml(ev.address)}</span><br/>` : ""}
    ${happyHourHtml(ev.happy_hour)}
    ${ev.description ? escapeHtml(ev.description) : ""}
    ${eventLink(ev)}
  `;
}

function groupByLocation(events) {
  const groups = new Map();
  events.forEach((ev) => {
    const key = `${ev.lat.toFixed(5)},${ev.lng.toFixed(5)}`;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(ev);
  });
  return groups;
}

function renderMap() {
  markerLayer.clearLayers();
  const groups = groupByLocation(visibleEvents());

  groups.forEach((group) => {
    const [lat, lng] = [group[0].lat, group[0].lng];

    if (group.length === 1) {
      const ev = group[0];
      const marker = L.circleMarker([lat, lng], {
        radius: 8,
        fillColor: primaryColor(ev),
        fillOpacity: 0.9,
        color: "#fff",
        weight: 2
      }).addTo(markerLayer);
      marker.bindPopup(eventPopupHtml(ev));
      return;
    }

    const sameCategory = group.every((ev) => primaryColor(ev) === primaryColor(group[0]));
    const fill = sameCategory ? primaryColor(group[0]) : DEFAULT_COLOR;
    const icon = L.divIcon({
      className: "cluster-marker",
      html: `<span style="background:${fill}">${group.length}</span>`,
      iconSize: [26, 26],
      iconAnchor: [13, 13]
    });
    const marker = L.marker([lat, lng], { icon }).addTo(markerLayer);
    marker.bindPopup(group.map(eventPopupHtml).join("<hr/>"), { maxHeight: 480, maxWidth: 280 });
  });
}

function renderSidebarList() {
  const list = document.getElementById("event-list");
  list.innerHTML = "";
  const events = visibleEvents()
    .slice()
    .sort((a, b) => a.start_date.localeCompare(b.start_date))
    .slice(0, 20);

  events.forEach((ev) => {
    const li = document.createElement("li");
    li.innerHTML = `
      <div class="ev-date">${formatDate(ev.start_date)}${ev.start_time ? " · " + ev.start_time : ""}</div>
      <div class="ev-title">${escapeHtml(ev.title)}</div>
      <div>${escapeHtml(ev.categories.join(", "))}</div>
    `;
    li.addEventListener("click", () => {
      showMapView();
      map.setView([ev.lat, ev.lng], 15);
    });
    list.appendChild(li);
  });
}

function renderCalendar() {
  const year = calendarCursor.getFullYear();
  const month = calendarCursor.getMonth();
  document.getElementById("cal-month-label").textContent =
    calendarCursor.toLocaleString(undefined, { month: "long", year: "numeric" });

  const grid = document.getElementById("calendar-grid");
  grid.innerHTML = "";

  ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].forEach((d) => {
    const el = document.createElement("div");
    el.className = "cal-dow";
    el.textContent = d;
    grid.appendChild(el);
  });

  const firstDay = new Date(year, month, 1);
  const startOffset = firstDay.getDay();
  const daysInMonth = new Date(year, month + 1, 0).getDate();
  const monthEndDate = new Date(year, month, daysInMonth);

  const eventsByDate = {};
  visibleEvents().forEach((ev) => {
    const evStart = parseISODate(ev.start_date);
    const evEnd = parseISODate(ev.end_date || ev.start_date);
    const rangeStart = evStart > firstDay ? evStart : firstDay;
    const rangeEnd = evEnd < monthEndDate ? evEnd : monthEndDate;

    for (let d = new Date(rangeStart); d <= rangeEnd; d.setDate(d.getDate() + 1)) {
      if (ev.hours && ev.hours.length) {
        // event.hours day_of_week is 0=Mon..6=Sun; JS getDay() is 0=Sun..6=Sat.
        const jsDay = d.getDay();
        const isOpenThisWeekday = ev.hours.some((h) => (h.day_of_week + 1) % 7 === jsDay);
        if (!isOpenThisWeekday) continue;
      }
      const dateStr = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
      (eventsByDate[dateStr] = eventsByDate[dateStr] || []).push(ev);
    }
  });

  for (let i = 0; i < startOffset; i++) {
    const el = document.createElement("div");
    el.className = "cal-cell empty";
    grid.appendChild(el);
  }

  for (let day = 1; day <= daysInMonth; day++) {
    const dateStr = `${year}-${String(month + 1).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
    const cell = document.createElement("div");
    cell.className = "cal-cell";

    const num = document.createElement("div");
    num.className = "cal-daynum";
    num.textContent = day;
    cell.appendChild(num);

    (eventsByDate[dateStr] || []).forEach((ev) => {
      const tag = document.createElement("div");
      tag.className = "cal-event";
      tag.style.background = primaryColor(ev);
      tag.textContent = ev.title;
      tag.title = `${ev.title} (${ev.categories.join(", ")})`;
      tag.addEventListener("click", () => {
        showMapView();
        map.setView([ev.lat, ev.lng], 15);
      });
      cell.appendChild(tag);
    });

    grid.appendChild(cell);
  }
}

function showMapView() {
  document.getElementById("map-view").classList.remove("hidden");
  document.getElementById("calendar-view").classList.add("hidden");
  document.getElementById("btn-map").classList.add("active");
  document.getElementById("btn-calendar").classList.remove("active");
  setTimeout(() => map.invalidateSize(), 0);
}

function showCalendarView() {
  document.getElementById("map-view").classList.add("hidden");
  document.getElementById("calendar-view").classList.remove("hidden");
  document.getElementById("btn-map").classList.remove("active");
  document.getElementById("btn-calendar").classList.add("active");
}

function formatDate(dateStr) {
  const [y, m, d] = dateStr.split("-");
  return `${m}/${d}/${y}`;
}

function parseISODate(dateStr) {
  const [y, m, d] = dateStr.split("-").map(Number);
  return new Date(y, m - 1, d);
}

function escapeHtml(str) {
  const div = document.createElement("div");
  div.textContent = str;
  return div.innerHTML;
}

function eventLink(ev) {
  if (!ev.url || !/^https?:\/\//i.test(ev.url)) return "";
  return `<br/><a href="${escapeHtml(ev.url)}" target="_blank" rel="noopener noreferrer">More info &rarr;</a>`;
}

document.getElementById("btn-map").addEventListener("click", showMapView);
document.getElementById("btn-calendar").addEventListener("click", showCalendarView);
document.getElementById("btn-add-event").addEventListener("click", openAddEventModal);
document.getElementById("btn-cancel-add").addEventListener("click", closeAddEventModal);
document.getElementById("add-event-form").addEventListener("submit", handleAddEventSubmit);
document.getElementById("add-event-modal").addEventListener("click", (e) => {
  if (e.target.id === "add-event-modal") closeAddEventModal();
});
document.getElementById("cal-prev").addEventListener("click", () => {
  calendarCursor.setMonth(calendarCursor.getMonth() - 1);
  renderCalendar();
});
document.getElementById("cal-next").addEventListener("click", () => {
  calendarCursor.setMonth(calendarCursor.getMonth() + 1);
  renderCalendar();
});
document.getElementById("btn-filter-now").addEventListener("click", filterOpenNow);
document.getElementById("btn-filter-apply").addEventListener("click", applyTimeFilter);
document.getElementById("btn-filter-clear").addEventListener("click", clearTimeFilter);

initMap();
loadData();
