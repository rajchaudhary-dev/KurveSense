/* KurveSense Hotspots Page (M3) — Hard-braking detection, clustering, and authority reports */

const EARTH_R = 6371000;
const STATUS_KEY = "kurvesense_hotspot_status_v1";
const UPLOAD_KEY = "kurvesense_uploaded_trips_v1";

const state = {
  cfg: null,
  origin: null,
  bends: [],
  junctions: [],
  realTrips: null,
  uploadedTrips: [],
  hotspots: [],
  map: null,
  layerGroup: null,
};

function toXY(lat, lon) {
  const { lat0, lon0 } = state.origin;
  const cos0 = Math.cos((lat0 * Math.PI) / 180);
  return {
    x: EARTH_R * ((lon - lon0) * Math.PI) / 180 * cos0,
    y: EARTH_R * ((lat - lat0) * Math.PI) / 180,
  };
}

function bearingDeg(p1, p2) {
  const b = (Math.atan2(p2.x - p1.x, p2.y - p1.y) * 180) / Math.PI;
  return (b + 360) % 360;
}

function angleDiffDeg(a, b) {
  const d = Math.abs(a - b) % 360;
  return d > 180 ? 360 - d : d;
}

function compassDir(deg) {
  const dirs = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];
  return dirs[Math.round(deg / 45) % 8];
}

function loadStatusMap() {
  try {
    return JSON.parse(localStorage.getItem(STATUS_KEY) || "{}");
  } catch (_) {
    return {};
  }
}

function saveStatus(siteKey, status) {
  const map = loadStatusMap();
  map[siteKey] = status;
  localStorage.setItem(STATUS_KEY, JSON.stringify(map));
}

function loadUploadedTrips() {
  try {
    return JSON.parse(localStorage.getItem(UPLOAD_KEY) || "[]");
  } catch (_) {
    return [];
  }
}

function detectHardBraking(trips) {
  const thresh = state.cfg.hard_braking_threshold_ms2;
  const maxImpossible = 12.0;
  const events = [];

  for (const trip of trips) {
    const pts = trip.points || [];
    const vid = trip.vehicle_id || trip.trip_id || "unknown";
    for (let i = 1; i < pts.length; i++) {
      const p0 = pts[i - 1];
      const p1 = pts[i];
      if ((p0.accuracy_m && p0.accuracy_m > 25) || (p1.accuracy_m && p1.accuracy_m > 25)) continue;
      const t0 = Date.parse(p0.timestamp) / 1000;
      const t1 = Date.parse(p1.timestamp) / 1000;
      const dt = t1 - t0;
      if (!Number.isFinite(dt) || dt <= 0 || dt > 2.0) continue;
      const v0 = Number(p0.speed_kmh);
      const v1 = Number(p1.speed_kmh);
      if (!Number.isFinite(v0) || !Number.isFinite(v1) || v0 < 20.0) continue;
      const decel = (v0 - v1) / 3.6 / dt;
      if (decel < thresh || decel > maxImpossible) continue;

      const xy0 = toXY(p0.lat, p0.lon);
      const xy1 = toXY(p1.lat, p1.lon);
      events.push({
        trip_id: trip.trip_id || vid,
        vehicle_id: vid,
        timestamp: p1.timestamp,
        epoch_s: t1,
        lat: p1.lat,
        lon: p1.lon,
        x: xy1.x,
        y: xy1.y,
        heading_deg: Math.round(bearingDeg(xy0, xy1) * 10) / 10,
        entry_speed_kmh: v0,
        exit_speed_kmh: v1,
        decel_ms2: Math.round(decel * 100) / 100,
        simulated: Boolean(trip.simulated),
        source: trip.source || (trip.simulated ? "Simulated" : "Real GPS"),
      });
    }
  }
  return events;
}

function findNearbyFeature(x, y) {
  let bestLabel = "None within 80 m";
  let bestDist = 80;

  for (const b of state.bends) {
    const bxy = toXY(b.apex_lat, b.apex_lon);
    const d = Math.hypot(x - bxy.x, y - bxy.y);
    if (d < bestDist) {
      bestDist = d;
      bestLabel = `Bend ${b.bend_id} (R=${Math.round(b.radius_m)} m, ${b.highway})`;
    }
  }
  for (const j of state.junctions) {
    const jxy = toXY(j.lat, j.lon);
    const d = Math.hypot(x - jxy.x, y - jxy.y);
    if (d < bestDist) {
      bestDist = d;
      bestLabel = `${j.arms >= 4 ? "Crossroads" : "T-junction"} (${j.arms} arms)`;
    }
  }
  return bestLabel;
}

function clusterHotspots(events) {
  const radiusM = state.cfg.hotspot_radius_m;
  const windowS = state.cfg.hotspot_window_days * 86400;
  const minVeh = state.cfg.hotspot_min_vehicles;
  const used = new Array(events.length).fill(false);
  const clusters = [];

  for (let i = 0; i < events.length; i++) {
    if (used[i]) continue;
    const seed = events[i];
    const group = [seed];
    used[i] = true;
    for (let j = i + 1; j < events.length; j++) {
      if (used[j]) continue;
      const ev = events[j];
      if (Math.abs(ev.epoch_s - seed.epoch_s) > windowS) continue;
      if (angleDiffDeg(ev.heading_deg, seed.heading_deg) > 45) continue;
      if (Math.hypot(ev.x - seed.x, ev.y - seed.y) <= radiusM) {
        group.push(ev);
        used[j] = true;
      }
    }
    const vehicles = new Set(group.map((g) => g.vehicle_id));
    if (vehicles.size >= minVeh) {
      const lat = group.reduce((s, g) => s + g.lat, 0) / group.length;
      const lon = group.reduce((s, g) => s + g.lon, 0) / group.length;
      const x = group.reduce((s, g) => s + g.x, 0) / group.length;
      const y = group.reduce((s, g) => s + g.y, 0) / group.length;
      const dates = group.map((g) => g.timestamp.slice(0, 10)).sort();
      const isSim = group.some((g) => g.simulated);
      const source = isSim ? "Simulated Fleet" : group[0].source || "Uploaded GPS";
      clusters.push({
        site_key: `${lat.toFixed(4)}_${lon.toFixed(4)}_${Math.round(seed.heading_deg / 30)}`,
        lat: Number(lat.toFixed(6)),
        lon: Number(lon.toFixed(6)),
        heading_deg: seed.heading_deg,
        event_count: group.length,
        vehicle_count: vehicles.size,
        date_start: dates[0],
        date_end: dates[dates.length - 1],
        min_speed_kmh: Math.min(...group.map((g) => g.entry_speed_kmh)).toFixed(1),
        max_speed_kmh: Math.max(...group.map((g) => g.entry_speed_kmh)).toFixed(1),
        nearby: findNearbyFeature(x, y),
        source,
        simulated: isSim,
      });
    }
  }
  return clusters.sort((a, b) => b.vehicle_count - a.vehicle_count || b.event_count - a.event_count);
}

function buildEmailHref(h) {
  const subject = encodeURIComponent(`KurveSense Unsafe Braking Site Report (${h.lat}, ${h.lon})`);
  const body = encodeURIComponent(
    `Unsafe Braking Hotspot Report\n` +
      `Coordinates: ${h.lat}, ${h.lon}\n` +
      `Direction: ${h.heading_deg} deg (${compassDir(h.heading_deg)})\n` +
      `Events: ${h.event_count} across ${h.vehicle_count} distinct vehicles\n` +
      `Dates: ${h.date_start} to ${h.date_end}\n` +
      `Entry speeds: ${h.min_speed_kmh} - ${h.max_speed_kmh} km/h\n` +
      `Nearby feature: ${h.nearby}\n` +
      `Data source: ${h.source}\n`
  );
  // Recipient intentionally empty; nothing sent automatically
  return `mailto:?subject=${subject}&body=${body}`;
}

function recomputeAndRender() {
  const dataset = document.getElementById("datasetSelect").value;
  const isAmbedkar = dataset === "ambedkar";
  const trips = [];
  if (!isAmbedkar && state.realTrips) trips.push(...state.realTrips.trips);
  if (isAmbedkar && state.fleet) trips.push(...state.fleet.trips);
  for (const t of state.uploadedTrips) {
    trips.push(t);
  }

  if (isAmbedkar && state.fleetVal) {
    document.getElementById("simAccuracyText").textContent =
      `Simulation accuracy (1 Hz GPS noise, not real-world): found ${state.fleetVal.true_positives}/${state.fleetVal.injected_sites} known sites, ${state.fleetVal.false_positives} false flags (${state.fleetVal.hard_braking_events} events across ${state.fleetVal.vehicles} vehicles).`;
  } else if (state.realTrips && state.realTrips.missing) {
    document.getElementById("simAccuracyText").textContent = "Download PVS first (see README)";
  } else {
    const ptsCount = (state.realTrips?.trips || []).reduce((s, t) => s + t.points.length, 0);
    document.getElementById("simAccuracyText").textContent =
      `Real Brazil PVS trips: ${(state.realTrips?.trips || []).length} trips, ${ptsCount} GPS points (loaded in memory from dataset_gps.csv).`;
  }

  const events = detectHardBraking(trips);
  state.hotspots = clusterHotspots(events);
  const anySim = isAmbedkar || state.hotspots.some((h) => h.simulated);

  document.getElementById("simBadge").classList.toggle("hidden", !anySim);
  document.getElementById("printWatermark").classList.toggle("active", anySim);

  state.layerGroup.clearLayers();
  if (!isAmbedkar && state.realTrips) {
    for (const rt of state.realTrips.trips) {
      L.polyline(rt.points.map((p) => [p.lat, p.lon]), { color: "#1a73e8", weight: 3, opacity: 0.65 }).addTo(state.layerGroup);
    }
  }
  for (const ev of events) {
    const m = L.circleMarker([ev.lat, ev.lon], {
      radius: ev.simulated ? 3 : 6,
      color: ev.simulated ? "#f59e0b" : "#22c55e",
      fillOpacity: 0.85,
    }).addTo(state.layerGroup);
    m.bindPopup(`<b>${ev.source}</b><br/>${ev.entry_speed_kmh} → ${ev.exit_speed_kmh} km/h (${ev.decel_ms2} m/s²)`);
  }
  const listEl = document.getElementById("hotspotList");
  listEl.innerHTML = "";
  const statusMap = loadStatusMap();

  if (state.hotspots.length === 0) {
    listEl.innerHTML = '<div class="note">No unsafe hotspots (&ge;3 distinct vehicles) flagged for the selected trips.</div>';
  }

  const bounds = [];
  state.hotspots.forEach((h, idx) => {
    bounds.push([h.lat, h.lon]);
    const curStatus = statusMap[h.site_key] || "New";
    const marker = L.circleMarker([h.lat, h.lon], {
      radius: 9,
      color: "#ffffff",
      fillColor: "#dc2626",
      fillOpacity: 0.9,
      weight: 2,
    }).addTo(state.layerGroup);
    marker.bindPopup(`<b>Unsafe Site #${idx + 1}</b><br/>${h.vehicle_count} vehicles, ${h.event_count} events<br/>${h.nearby}`);

    const card = document.createElement("div");
    card.className = "hotspot-card";
    card.innerHTML = `
      <h3>
        <span>#${idx + 1} Unsafe (${h.vehicle_count} vehicles, ${h.event_count} events)</span>
        <select class="status-sel no-print" data-key="${h.site_key}">
          <option value="New" ${curStatus === "New" ? "selected" : ""}>New</option>
          <option value="Reported" ${curStatus === "Reported" ? "selected" : ""}>Reported</option>
          <option value="Inspected" ${curStatus === "Inspected" ? "selected" : ""}>Inspected</option>
        </select>
      </h3>
      <div>Coords: <code>${h.lat}, ${h.lon}</code> &middot; Dir: ${h.heading_deg}&deg; (${compassDir(h.heading_deg)})</div>
      <div>Dates: ${h.date_start} to ${h.date_end} &middot; Speeds: ${h.min_speed_kmh}–${h.max_speed_kmh} km/h</div>
      <div>Nearby: ${h.nearby}</div>
      <div>Source: <b>${h.source}</b> &middot; Status: <b>${curStatus}</b></div>
      <div class="row no-print" style="margin-top:0.25rem;">
        <button class="btn-focus" data-lat="${h.lat}" data-lon="${h.lon}">Zoom</button>
        <a href="${h.simulated ? "#" : buildEmailHref(h)}" class="${h.simulated ? "disabled-link" : ""}">
          <button ${h.simulated ? 'disabled title="Email disabled for simulated data"' : ""}>Email Draft</button>
        </a>
      </div>
    `;
    listEl.appendChild(card);
  });

  // Also list individual real hard-braking events so single-trip real events can be inspected
  const realEvents = events.filter((e) => !e.simulated);
  if (realEvents.length > 0) {
    const hdr = document.createElement("div");
    hdr.className = "note";
    hdr.style.fontWeight = "700";
    hdr.textContent = `Real GPS Hard-Braking Events (${realEvents.length}):`;
    listEl.appendChild(hdr);
    for (const ev of realEvents) {
      bounds.push([ev.lat, ev.lon]);
      const card = document.createElement("div");
      card.className = "hotspot-card";
      card.style.borderLeftColor = "#22c55e";
      card.innerHTML = `
        <div><b>${ev.trip_id}</b> &middot; ${ev.entry_speed_kmh} &rarr; ${ev.exit_speed_kmh} km/h (${ev.decel_ms2} m/s&sup2;)</div>
        <div>Coords: <code>${ev.lat}, ${ev.lon}</code> &middot; ${ev.timestamp.slice(0, 19).replace("T", " ")}</div>
        <div class="row no-print"><button class="btn-focus" data-lat="${ev.lat}" data-lon="${ev.lon}">Zoom to event</button></div>
      `;
      listEl.appendChild(card);
    }
  }

  if (bounds.length) state.map.fitBounds(bounds, { padding: [40, 40] });

  listEl.querySelectorAll(".status-sel").forEach((sel) => {
    sel.addEventListener("change", (e) => {
      saveStatus(e.target.dataset.key, e.target.value);
      recomputeAndRender();
    });
  });
  listEl.querySelectorAll(".btn-focus").forEach((btn) => {
    btn.addEventListener("click", (e) => {
      state.map.setView([Number(e.target.dataset.lat), Number(e.target.dataset.lon)], 16);
    });
  });
}

function downloadCsv() {
  const statusMap = loadStatusMap();
  const rows = ["watermark,lat,lon,direction_deg,events,vehicles,date_start,date_end,min_speed_kmh,max_speed_kmh,nearby,source,status"];
  for (const h of state.hotspots) {
    const wm = h.simulated ? "SIMULATED DATA" : "REAL";
    const st = statusMap[h.site_key] || "New";
    rows.push(
      `"${wm}",${h.lat},${h.lon},${h.heading_deg},${h.event_count},${h.vehicle_count},${h.date_start},${h.date_end},${h.min_speed_kmh},${h.max_speed_kmh},"${h.nearby}","${h.source}","${st}"`
    );
  }
  const blob = new Blob([rows.join("\n")], { type: "text/csv" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "kurvesense_hotspots_report.csv";
  a.click();
}

function parseCsvUpload(text, name) {
  const lines = text.trim().split(/\r?\n/);
  const headers = lines[0].split(",").map((h) => h.trim().toLowerCase());
  const latI = headers.indexOf("lat");
  const lonI = headers.indexOf("lon");
  const tsI = headers.indexOf("timestamp");
  const spdI = headers.indexOf("speed");
  const vehI = headers.indexOf("vehicle_id");
  const pts = [];
  for (let i = 1; i < lines.length; i++) {
    const c = lines[i].split(",");
    const lat = parseFloat(c[latI]);
    const lon = parseFloat(c[lonI]);
    if (!Number.isFinite(lat) || !Number.isFinite(lon)) continue;
    pts.push({
      timestamp: tsI >= 0 ? c[tsI] : new Date(Date.now() + i * 1000).toISOString(),
      lat,
      lon,
      speed_kmh: spdI >= 0 ? parseFloat(c[spdI]) || 40 : 40,
    });
  }
  return {
    trip_id: name,
    vehicle_id: vehI >= 0 ? lines[1]?.split(",")[vehI] || name : name,
    simulated: false,
    points: pts,
  };
}

async function init() {
  const [cfg, roads, bends, junctions, realTrips, fleet, fleetVal] = await Promise.all([
    fetch("data/config.json").then((r) => r.json()),
    fetch("data/roads.json").then((r) => r.json()),
    fetch("data/bends.json").then((r) => r.json()),
    fetch("data/junctions.json").then((r) => r.json()),
    loadOriginalPvsTrips(),
    fetch("data/fleet_trips.json").then((r) => (r.ok ? r.json() : { trips: [] })).catch(() => ({ trips: [] })),
    fetch("data/fleet_validation.json").then((r) => (r.ok ? r.json() : null)).catch(() => null),
  ]);

  state.cfg = cfg;
  state.origin = roads.origin;
  state.bends = bends.bends;
  state.junctions = junctions.junctions;
  state.realTrips = realTrips;
  state.fleet = fleet;
  state.fleetVal = fleetVal;
  state.uploadedTrips = loadUploadedTrips();

  document.getElementById("simAccuracyText").textContent =
    "Real Brazil PVS trips: 4 trips, 4741 GPS points, 5 hard-braking events detected (validation/real_braking_check.md).";

  state.map = L.map("map").setView([state.origin.lat0, state.origin.lon0], 11);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: "&copy; OpenStreetMap contributors",
    maxZoom: 19,
  }).addTo(state.map);
  for (const c of roads.corridors) {
    L.polyline(c.coords, { color: "#475569", weight: 2, opacity: 0.45 }).addTo(state.map);
  }
  state.layerGroup = L.layerGroup().addTo(state.map);

  document.getElementById("datasetSelect").addEventListener("change", recomputeAndRender);
  document.getElementById("btnCsv").addEventListener("click", downloadCsv);
  document.getElementById("btnPrint").addEventListener("click", () => window.print());
  document.getElementById("btnClearUploads").addEventListener("click", () => {
    state.uploadedTrips = [];
    localStorage.removeItem(UPLOAD_KEY);
    recomputeAndRender();
  });
  document.getElementById("fileInput").addEventListener("change", async (e) => {
    for (const f of e.target.files) {
      const txt = await f.text();
      if (f.name.toLowerCase().endsWith(".csv")) {
        state.uploadedTrips.push(parseCsvUpload(txt, f.name));
      }
    }
    localStorage.setItem(UPLOAD_KEY, JSON.stringify(state.uploadedTrips));
    recomputeAndRender();
  });

  recomputeAndRender();
}

init().catch((err) => {
  console.error(err);
  document.getElementById("hotspotList").textContent = `Error loading hotspots: ${err.message}`;
});
