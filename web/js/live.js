/* KurveSense Live Mode — Real-time device GPS, Open-Meteo live weather, voice & Overpass fallback */

const EARTH_R = 6371000;

const state = {
  cfg: null,
  regions: [],
  activeRegion: null,
  voiceActive: false,
  watchId: null,
  wakeLock: null,
  mode: "dry", // auto-updated from Open-Meteo live weather
  lastWeatherFetchMs: 0,
  lastWeatherCoords: null,
  overpassFetchedFor: null,
  overpassBusy: false,
  outsideCovered: false,
  lastGpsPos: null,
  prevFix: null,
  recordedPoints: [],
  warnedHazards: new Set(),
  map: null,
  vehicleMarker: null,
  trailLine: null,
  localLayer: null,
};

// --- Geometry helpers ---
function toXY(lat, lon, origin) {
  const cos0 = Math.cos((origin.lat0 * Math.PI) / 180);
  return {
    x: EARTH_R * ((lon - origin.lon0) * Math.PI) / 180 * cos0,
    y: EARTH_R * ((lat - origin.lat0) * Math.PI) / 180,
  };
}

function xyToLatLon(x, y, origin) {
  const cos0 = Math.cos((origin.lat0 * Math.PI) / 180);
  return [
    origin.lat0 + (y / EARTH_R) * (180 / Math.PI),
    origin.lon0 + (x / (EARTH_R * cos0)) * (180 / Math.PI),
  ];
}

function bearingDeg(p1, p2) {
  const b = (Math.atan2(p2.x - p1.x, p2.y - p1.y) * 180) / Math.PI;
  return (b + 360) % 360;
}

function angleDiffDeg(a, b) {
  let d = Math.abs(a - b) % 360;
  return d > 180 ? 360 - d : d;
}

function floorTo5(val) {
  return Math.max(5, Math.floor(val / 5) * 5);
}

function buildRegionContext(name, origin, rawCorridors, rawBends, rawJunctions) {
  const corridors = rawCorridors.map((c) => {
    const xy = c.coords.map(([lat, lon]) => toXY(lat, lon, origin));
    const cumDist = [0];
    for (let i = 0; i < xy.length - 1; i++) {
      cumDist.push(cumDist[i] + Math.hypot(xy[i + 1].x - xy[i].x, xy[i + 1].y - xy[i].y));
    }
    return { ...c, xy, cumDist };
  });
  const bendsByCorridor = new Map();
  for (const b of rawBends) {
    if (!bendsByCorridor.has(b.corridor_id)) bendsByCorridor.set(b.corridor_id, []);
    bendsByCorridor.get(b.corridor_id).push(b);
  }
  const junctionsByCorridor = new Map();
  for (const j of rawJunctions) {
    if (!junctionsByCorridor.has(j.corridor_id)) junctionsByCorridor.set(j.corridor_id, []);
    junctionsByCorridor.get(j.corridor_id).push(j);
  }
  return { name, origin, corridors, bendsByCorridor, junctionsByCorridor };
}

function projectPointToCorridor(ptXY, corr) {
  let bestDist = Infinity;
  let bestAlong = 0;
  let bestSegHeading = 0;
  const pts = corr.xy;
  for (let i = 0; i < pts.length - 1; i++) {
    const a = pts[i];
    const b = pts[i + 1];
    const dx = b.x - a.x;
    const dy = b.y - a.y;
    const len2 = dx * dx + dy * dy;
    if (len2 < 1e-6) continue;
    const t = Math.max(0, Math.min(1, ((ptXY.x - a.x) * dx + (ptXY.y - a.y) * dy) / len2));
    const px = a.x + t * dx;
    const py = a.y + t * dy;
    const d = Math.hypot(ptXY.x - px, ptXY.y - py);
    if (d < bestDist) {
      bestDist = d;
      bestAlong = corr.cumDist[i] + t * Math.sqrt(len2);
      bestSegHeading = bearingDeg(a, b);
    }
  }
  return { distM: bestDist, alongM: bestAlong, segHeadingDeg: bestSegHeading };
}

function matchAcrossRegions(lat, lon, headingDeg) {
  let best = null;
  for (const reg of state.regions) {
    const ptXY = toXY(lat, lon, reg.origin);
    for (const corr of reg.corridors) {
      const proj = projectPointToCorridor(ptXY, corr);
      if (proj.distM > 60) continue;
      const hDiffFwd = headingDeg !== null ? angleDiffDeg(headingDeg, proj.segHeadingDeg) : 0;
      const hDiffRev = headingDeg !== null ? angleDiffDeg(headingDeg, (proj.segHeadingDeg + 180) % 360) : 0;
      const minHDiff = Math.min(hDiffFwd, hDiffRev);
      if (headingDeg !== null && minHDiff > 75) continue;
      const score = proj.distM + minHDiff * 0.3;
      if (!best || score < best.score) {
        best = {
          region: reg,
          corridor: corr,
          distM: proj.distM,
          alongM: proj.alongM,
          forward: hDiffFwd <= hDiffRev,
          score,
        };
      }
    }
  }
  return best;
}

// --- Physics & Voice ---
function safeSpeedKmh(bend) {
  const f = state.cfg.bend_friction_f[state.mode];
  const e = state.cfg.superelevation_e;
  const raw = Math.sqrt(127 * bend.radius_m * Math.max(0, e + f));
  return Math.min(raw, bend.road_speed_cap_kmh);
}

function stoppingDistanceM(vMs) {
  const t = state.cfg.reaction_time_s;
  const mu = state.cfg.braking_friction[state.mode];
  return vMs * t + (vMs * vMs) / (2 * 9.81 * mu);
}

function speakText(text) {
  if (!state.voiceActive || !("speechSynthesis" in window)) return;
  window.speechSynthesis.cancel();
  const utter = new SpeechSynthesisUtterance(text);
  utter.rate = 1.02;
  window.speechSynthesis.speak(utter);
}

function bendDirForTrip(bend, forward) {
  if (forward) return bend.direction;
  return bend.direction === "left" ? "right" : "left";
}

function setStatus(level, headline, sub) {
  const card = document.getElementById("statusCard");
  card.className = `status-card ${level}`;
  document.getElementById("statusHeadline").textContent = headline;
  document.getElementById("statusSub").textContent = sub;
}

// --- Open-Meteo Live Weather API (free, CORS, no API key) ---
async function updateLiveWeather(lat, lon) {
  const now = Date.now();
  const movedFar =
    state.lastWeatherCoords &&
    Math.hypot(
      (lat - state.lastWeatherCoords[0]) * 111000,
      (lon - state.lastWeatherCoords[1]) * 111000
    ) > 3000;
  if (now - state.lastWeatherFetchMs < 300000 && !movedFar) return;

  state.lastWeatherFetchMs = now;
  state.lastWeatherCoords = [lat, lon];

  try {
    const url =
      `https://api.open-meteo.com/v1/forecast?latitude=${lat.toFixed(4)}&longitude=${lon.toFixed(4)}` +
      `&current=temperature_2m,precipitation,rain,weather_code`;
    const data = await fetch(url).then((r) => r.json());
    const cur = data.current || {};
    const rain = Number(cur.rain || 0);
    const precip = Number(cur.precipitation || 0);
    const code = Number(cur.weather_code || 0);
    const temp = cur.temperature_2m !== undefined ? `${cur.temperature_2m}°C` : "--";
    // WMO wet codes: drizzle/rain/showers/thunderstorm (51-67, 80-82, 95-99)
    const wetCode = (code >= 51 && code <= 67) || (code >= 80 && code <= 82) || code >= 95;
    const isWet = rain > 0 || precip > 0 || wetCode;

    state.mode = isWet ? "wet" : "dry";
    document.getElementById("weatherStatus").textContent =
      `Open-Meteo live: ${temp}, precip ${precip} mm`;
    const pill = document.getElementById("weatherPill");
    pill.textContent = isWet ? `Wet · ${temp}` : `Dry · ${temp}`;
    pill.className = isWet ? "pill warn" : "pill";
  } catch (_) {
    document.getElementById("weatherStatus").textContent = "Weather API offline — using Dry";
    document.getElementById("weatherPill").textContent = "Dry (offline)";
  }
}

// --- On-demand Overpass fallback when driving outside pre-loaded regions ---
function threePointRadius(p1, p2, p3) {
  const a = Math.hypot(p2.x - p3.x, p2.y - p3.y);
  const b = Math.hypot(p1.x - p3.x, p1.y - p3.y);
  const c = Math.hypot(p1.x - p2.x, p1.y - p2.y);
  const area2 = Math.abs((p2.x - p1.x) * (p3.y - p1.y) - (p2.y - p1.y) * (p3.x - p1.x));
  if (area2 < 1e-6 || a < 1e-6 || b < 1e-6 || c < 1e-6) return Infinity;
  return (a * b * c) / (2 * area2);
}

function fitCircleLS(pts) {
  const n = pts.length;
  if (n < 3) return Infinity;
  let mx = 0, my = 0;
  for (const p of pts) { mx += p.x; my += p.y; }
  mx /= n; my /= n;
  let suu = 0, svv = 0, suv = 0, suuu = 0, svvv = 0, suvv = 0, svuu = 0;
  for (const p of pts) {
    const u = p.x - mx, v = p.y - my;
    suu += u * u; svv += v * v; suv += u * v;
    suuu += u * u * u; svvv += v * v * v;
    suvv += u * v * v; svuu += v * u * u;
  }
  const det = suu * svv - suv * suv;
  if (Math.abs(det) < 1e-9) return Infinity;
  const uc = (0.5 * (suuu + suvv) * svv - 0.5 * (svvv + svuu) * suv) / det;
  const vc = (suu * 0.5 * (svvv + svuu) - suv * 0.5 * (suuu + suvv)) / det;
  let r2 = 0;
  for (const p of pts) r2 += (p.x - mx - uc) ** 2 + (p.y - my - vc) ** 2;
  return Math.sqrt(r2 / n);
}

function setMapNotice(text, tone = "", sub = "") {
  const el = document.getElementById("mapNotice");
  const card = document.getElementById("outsideNotice");
  if (!text) {
    el.className = "map-notice hidden";
    el.textContent = "";
    card.className = "status-card amber hidden";
    return;
  }
  el.className = `map-notice ${tone}`.trim();
  el.textContent = text;
  card.className = `status-card ${tone === "danger" ? "red" : tone === "ok" ? "green" : "amber"}`;
  document.getElementById("outsideTitle").textContent = text;
  document.getElementById("outsideSub").textContent = sub || "2 km radius around your live GPS position.";
}

async function fetchLocalOverpassRoads(lat, lon) {
  if (state.overpassBusy) return;
  if (
    state.overpassFetchedFor &&
    Math.hypot((lat - state.overpassFetchedFor[0]) * 111000, (lon - state.overpassFetchedFor[1]) * 111000) < 1500
  ) {
    return;
  }
  state.overpassBusy = true;
  state.overpassFetchedFor = [lat, lon];
  setMapNotice(
    "Outside covered area",
    "warn",
    "Processing 2 km radius around your live location..."
  );
  document.getElementById("roadInfo").textContent = "Outside covered area — fetching 2 km radius from OSM...";

  try {
    const classes = [...state.cfg.main_road_classes, ...state.cfg.side_road_classes].join("|");
    const q = `[out:json][timeout:30];way["highway"~"^(${classes})$"](around:2000,${lat.toFixed(5)},${lon.toFixed(5)});out body;>;out skel qt;`;
    const body = "data=" + encodeURIComponent(q);
    const urls = [
      ...(state.cfg.overpass_urls || ["https://overpass-api.de/api/interpreter"]),
      "https://overpass.private.coffee/api/interpreter",
    ];
    let raw = null;
    for (const url of urls) {
      try {
        const resp = await fetch(url, { method: "POST", body });
        if (resp.ok) {
          raw = await resp.json();
          break;
        }
      } catch (_) {}
    }
    if (!raw) throw new Error("Overpass unavailable");

    const origin = { lat0: lat, lon0: lon };
    const nodes = new Map();
    const nodeArms = new Map();
    const ways = [];
    for (const el of raw.elements || []) {
      if (el.type === "node") nodes.set(el.id, [el.lat, el.lon]);
      else if (el.type === "way" && el.nodes && el.nodes.length >= 2) {
        ways.push(el);
        el.nodes.forEach((nid, i) => {
          nodeArms.set(nid, (nodeArms.get(nid) || 0) + (i === 0 || i === el.nodes.length - 1 ? 1 : 2));
        });
      }
    }

    const corridors = [];
    const bends = [];
    const junctions = [];
    const speeds = { ...state.cfg.assumed_desired_speeds_kmh, unclassified: 40, residential: 30 };

    for (const w of ways) {
      const coords = w.nodes.map((n) => nodes.get(n)).filter(Boolean);
      if (coords.length < 2) continue;
      const cid = `live_w_${w.id}`;
      const hw = w.tags?.highway || "unclassified";
      const cap = speeds[hw] || 50;
      corridors.push({
        corridor_id: cid,
        highway: hw,
        name: w.tags?.name || "",
        ref: w.tags?.ref || "",
        coords,
      });

      const xy = coords.map(([la, lo]) => toXY(la, lo, origin));
      const cum = [0];
      for (let i = 0; i < xy.length - 1; i++) cum.push(cum[i] + Math.hypot(xy[i + 1].x - xy[i].x, xy[i + 1].y - xy[i].y));

      w.nodes.forEach((nid, i) => {
        if ((nodeArms.get(nid) || 0) >= 3 && nodes.has(nid)) {
          const [la, lo] = nodes.get(nid);
          junctions.push({ corridor_id: cid, node_id: nid, dist_m: cum[i], arms: nodeArms.get(nid), lat: la, lon: lo, on_bend: false });
        }
      });

      // Resample at 10 m and detect bends
      const total = cum[cum.length - 1];
      if (total < 80) continue;
      const samples = [];
      let sIdx = 0;
      for (let s = 0; s <= total; s += 10) {
        while (sIdx < cum.length - 2 && cum[sIdx + 1] < s) sIdx++;
        const len = Math.max(1e-6, cum[sIdx + 1] - cum[sIdx]);
        const f = Math.max(0, Math.min(1, (s - cum[sIdx]) / len));
        samples.push({ x: xy[sIdx].x + f * (xy[sIdx + 1].x - xy[sIdx].x), y: xy[sIdx].y + f * (xy[sIdx + 1].y - xy[sIdx].y), d: s });
      }
      const off = state.cfg.circle_point_offset || 3;
      const isBend = new Array(samples.length).fill(false);
      for (let i = off; i < samples.length - off; i++) {
        if (threePointRadius(samples[i - off], samples[i], samples[i + off]) < state.cfg.bend_max_radius_m) isBend[i] = true;
      }
      let inSpan = false, st = 0;
      for (let i = 0; i <= samples.length; i++) {
        if (i < samples.length && isBend[i] && !inSpan) { inSpan = true; st = i; }
        else if ((i === samples.length || !isBend[i]) && inSpan) {
          inSpan = false;
          const en = i - 1;
          let signedSum = 0;
          for (let k = Math.max(1, st); k < Math.min(samples.length - 1, en + 1); k++) {
            const b1 = Math.atan2(samples[k].y - samples[k - 1].y, samples[k].x - samples[k - 1].x);
            const b2 = Math.atan2(samples[k + 1].y - samples[k].y, samples[k + 1].x - samples[k].x);
            let diff = ((b2 - b1) * 180) / Math.PI;
            while (diff > 180) diff -= 360;
            while (diff <= -180) diff += 360;
            signedSum += diff;
          }
          if (Math.abs(signedSum) >= state.cfg.bend_min_deflection_deg) {
            const r = fitCircleLS(samples.slice(st, en + 1));
            if (Number.isFinite(r) && r < state.cfg.bend_max_radius_m) {
              const mid = samples[Math.floor((st + en) / 2)];
              const [aLat, aLon] = xyToLatLon(mid.x, mid.y, origin);
              bends.push({
                bend_id: `${cid}_b${bends.length + 1}`,
                corridor_id: cid,
                highway: hw,
                direction: signedSum > 0 ? "left" : "right",
                radius_m: Math.round(r * 10) / 10,
                start_dist_m: samples[st].d,
                end_dist_m: samples[en].d,
                apex_lat: aLat,
                apex_lon: aLon,
                road_speed_cap_kmh: cap,
                confidence: "normal",
              });
            }
          }
        }
      }
    }

    const reg = buildRegionContext("2 km Live Radius", origin, corridors, bends, junctions);
    state.regions.push(reg);
    state.outsideCovered = true;
    state.localLayer.clearLayers();
    L.circle([lat, lon], { radius: 2000, color: "#1a73e8", weight: 1, fillOpacity: 0.04, dashArray: "6 6" }).addTo(state.localLayer);
    for (const c of corridors) L.polyline(c.coords, { color: "#5f6368", weight: 2, opacity: 0.55 }).addTo(state.localLayer);
    for (const b of bends) L.circleMarker([b.apex_lat, b.apex_lon], { radius: 4, color: "#b06000", fillOpacity: 0.8 }).addTo(state.localLayer);
    setMapNotice(
      "2 km live OSM active",
      "ok",
      `Outside pre-loaded area · Loaded ${corridors.length} roads and ${bends.length} bends around you.`
    );
    document.getElementById("roadInfo").textContent =
      `Outside covered area · Loaded 2 km radius (${corridors.length} roads, ${bends.length} bends)`;
    if (state.lastGpsPos) onGpsFix(state.lastGpsPos);
  } catch (_) {
    setMapNotice(
      "2 km OSM fetch failed",
      "danger",
      "Outside covered area · Overpass API busy or offline."
    );
    document.getElementById("roadInfo").textContent = "Outside covered area — 2 km Overpass fetch failed";
  } finally {
    state.overpassBusy = false;
  }
}

// --- Live GPS Handler ---
function onGpsFix(pos) {
  state.lastGpsPos = pos;
  const { latitude: lat, longitude: lon, accuracy, speed, heading } = pos.coords;
  const tsMs = pos.timestamp || Date.now();

  document.getElementById("liveBadge").textContent = `GPS: ±${Math.round(accuracy)} m`;
  document.getElementById("gpsStatus").textContent = `Live fix ${lat.toFixed(5)}, ${lon.toFixed(5)} (±${Math.round(accuracy)} m)`;

  state.vehicleMarker.setLatLng([lat, lon]);
  state.trailLine.addLatLng([lat, lon]);
  if (state.recordedPoints.length === 0) state.map.setView([lat, lon], 16);

  updateLiveWeather(lat, lon);

  // Derive speed/heading if device GPS omits them
  let speedKmh = speed !== null && Number.isFinite(speed) ? speed * 3.6 : null;
  let headingDeg = heading !== null && Number.isFinite(heading) ? heading : null;
  if (state.prevFix) {
    const dt = (tsMs - state.prevFix.tsMs) / 1000;
    if (dt > 0.2 && dt <= 10) {
      const p1 = toXY(state.prevFix.lat, state.prevFix.lon, { lat0: lat, lon0: lon });
      const d = Math.hypot(p1.x, p1.y);
      if (speedKmh === null) speedKmh = Math.min(130, (d / dt) * 3.6);
      if (headingDeg === null && d > 1.5) headingDeg = bearingDeg(p1, { x: 0, y: 0 });
    }
  }
  speedKmh = speedKmh !== null ? Math.max(0, speedKmh) : 0;
  state.prevFix = { lat, lon, tsMs };

  if (accuracy <= 25) {
    state.recordedPoints.push({
      timestamp: new Date(tsMs).toISOString(),
      lat: Number(lat.toFixed(6)),
      lon: Number(lon.toFixed(6)),
      speed_kmh: Number(speedKmh.toFixed(1)),
      accuracy_m: Math.round(accuracy),
    });
    document.getElementById("recordCount").textContent = `${state.recordedPoints.length} GPS points recorded`;
    document.getElementById("btnDownloadCsv").disabled = false;
  }

  document.getElementById("valSpeed").textContent = `${speedKmh.toFixed(0)} km/h`;
  const badgesEl = document.getElementById("alertBadges");
  badgesEl.innerHTML = "";

  if (accuracy > 25) {
    setStatus("amber", "Poor GPS accuracy", `Accuracy ±${Math.round(accuracy)} m (> 25 m). Waiting for clearer signal.`);
    if (!state.outsideCovered && !matchAcrossRegions(lat, lon, null)) {
      fetchLocalOverpassRoads(lat, lon);
    }
    return;
  }

  const match = matchAcrossRegions(lat, lon, headingDeg);
  if (!match) {
    setStatus("amber", "Outside covered area", "Off mapped road (> 60 m). Processing 2 km radius around you...");
    document.getElementById("valSafeSpeed").textContent = "-- km/h";
    document.getElementById("valDist").textContent = "-- m";
    document.getElementById("valRadius").textContent = "-- m";
    fetchLocalOverpassRoads(lat, lon);
    return;
  }

  const { region, corridor, alongM, forward } = match;
  if (region.name === "2 km Live Radius") {
    const p = document.createElement("span");
    p.className = "pill warn";
    p.textContent = "Outside pre-loaded area · 2 km live OSM";
    badgesEl.appendChild(p);
  }
  document.getElementById("roadInfo").textContent = `Road: ${corridor.ref || corridor.name || corridor.highway} (${region.name})`;

  const vMs = speedKmh / 3.6;
  const leadS = state.cfg.voice_lead_time_s || 8.0;
  const ssd = stoppingDistanceM(vMs);
  const voiceDistM = Math.max(vMs * leadS, ssd + 20);

  const cbends = region.bendsByCorridor.get(corridor.corridor_id) || [];
  let inBend = null, nextBend = null, distToBend = Infinity;
  for (const b of cbends) {
    if (alongM >= b.start_dist_m && alongM <= b.end_dist_m) inBend = b;
    const d = forward ? b.start_dist_m - alongM : alongM - b.end_dist_m;
    if (d > -15 && d < distToBend) { distToBend = d; nextBend = b; }
  }
  distToBend = Math.max(0, distToBend);

  if (inBend && speedKmh > safeSpeedKmh(inBend)) {
    const p = document.createElement("span");
    p.className = "pill danger";
    p.textContent = "Over safe speed";
    badgesEl.appendChild(p);
  }

  // Crossroads (>= 4 arms) check
  const juncs = region.junctionsByCorridor.get(corridor.corridor_id) || [];
  let nextCross = null, distToCross = Infinity;
  for (const j of juncs) {
    if (j.arms < 4) continue;
    const d = forward ? j.dist_m - alongM : alongM - j.dist_m;
    if (d > 0 && d < distToCross) { distToCross = d; nextCross = j; }
  }
  if (nextCross && distToCross <= voiceDistM) {
    const p = document.createElement("span");
    p.className = "pill warn";
    p.textContent = `Crossroads ahead (${Math.round(distToCross)} m)`;
    badgesEl.appendChild(p);
    const jKey = `cross_${nextCross.node_id}`;
    if (!state.warnedHazards.has(jKey)) {
      speakText("Crossroads ahead.");
      state.warnedHazards.add(jKey);
    }
  }

  if (!nextBend || distToBend > 800) {
    setStatus("green", "Clear ahead", "No bend within 800 m.");
    document.getElementById("valSafeSpeed").textContent = "-- km/h";
    document.getElementById("valDist").textContent = "-- m";
    document.getElementById("valRadius").textContent = "-- m";
    return;
  }

  const Vkmh = safeSpeedKmh(nextBend);
  const Vms = Vkmh / 3.6;
  const dir = bendDirForTrip(nextBend, forward);
  const dirCap = dir[0].toUpperCase() + dir.slice(1);
  document.getElementById("valDist").textContent = `${Math.round(distToBend)} m`;
  document.getElementById("valSafeSpeed").textContent =
    nextBend.confidence === "low" ? `approx. ${floorTo5(Vkmh)} km/h` : `${Vkmh.toFixed(0)} km/h`;
  document.getElementById("valRadius").textContent =
    nextBend.confidence === "low" ? `approx. ${floorTo5(nextBend.radius_m)} m` : `${nextBend.radius_m} m`;

  if (Vkmh < nextBend.road_speed_cap_kmh && distToBend <= voiceDistM && !state.warnedHazards.has(nextBend.bend_id)) {
    speakText(`${dirCap} bend ahead. Safe speed about ${floorTo5(Vkmh)}.`);
    state.warnedHazards.add(nextBend.bend_id);
  }

  const M = state.cfg.blind_bend_clearance_m;
  if (ssd > Math.sqrt(8 * nextBend.radius_m * M) && distToBend <= 400) {
    const p = document.createElement("span");
    p.className = "pill warn";
    p.textContent = "Possible blind bend";
    badgesEl.appendChild(p);
  }

  const spdLabel = nextBend.confidence === "low" ? `approx. ${floorTo5(Vkmh)}` : `${Vkmh.toFixed(0)}`;
  const t = state.cfg.reaction_time_s;
  if (vMs <= Vms) {
    setStatus("green", `${dirCap} bend — ${spdLabel} km/h`, "Current speed is within safe bend speed.");
  } else {
    const denom = 2 * (distToBend - vMs * t);
    const a = denom > 0 ? (vMs * vMs - Vms * Vms) / denom : 9.9;
    if (denom <= 0 || a >= state.cfg.warning_decel_thresholds_ms2.red) {
      setStatus("red", `BRAKE NOW — ${dirCap} bend (${spdLabel} km/h)`, `Required decel ${a.toFixed(1)} m/s²`);
    } else if (a >= state.cfg.warning_decel_thresholds_ms2.amber || distToBend <= voiceDistM) {
      setStatus("amber", `${dirCap} bend ahead — ${spdLabel} km/h`, `Required decel ${a.toFixed(1)} m/s²`);
    } else {
      setStatus("green", `${dirCap} bend ahead — ${spdLabel} km/h`, `Advice only (decel ${a.toFixed(1)} m/s²)`);
    }
  }
}

async function toggleVoice() {
  const btn = document.getElementById("btnVoice");
  if (!state.voiceActive) {
    state.voiceActive = true;
    btn.textContent = "Voice: Active";
    btn.classList.add("toggle-active");
    if ("speechSynthesis" in window) {
      window.speechSynthesis.speak(new SpeechSynthesisUtterance("Voice warnings active."));
    }
    if ("wakeLock" in navigator) {
      try { state.wakeLock = await navigator.wakeLock.request("screen"); } catch (_) {}
    }
  } else {
    state.voiceActive = false;
    btn.textContent = "Enable voice & keep awake";
    btn.classList.remove("toggle-active");
    if (state.wakeLock) {
      try { await state.wakeLock.release(); } catch (_) {}
      state.wakeLock = null;
    }
    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
  }
}

function startLiveGps() {
  if (!("geolocation" in navigator)) {
    setStatus("red", "GPS Unavailable", "This browser does not support Geolocation.");
    return;
  }
  state.watchId = navigator.geolocation.watchPosition(
    onGpsFix,
    (err) => {
      setStatus("red", "GPS Error", err.message || "Location permission denied or unavailable.");
      document.getElementById("liveBadge").textContent = "GPS: Error";
    },
    { enableHighAccuracy: true, maximumAge: 1000, timeout: 10000 }
  );
}

function downloadRecordedCsv() {
  if (!state.recordedPoints.length) return;
  const rows = ["trip_id,vehicle_id,timestamp,lat,lon,speed,accuracy_m"];
  for (const p of state.recordedPoints) {
    rows.push(`live_drive,LIVE-USER,${p.timestamp},${p.lat},${p.lon},${p.speed_kmh},${p.accuracy_m}`);
  }
  const blob = new Blob([rows.join("\n")], { type: "text/csv" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `kurvesense_live_${Date.now()}.csv`;
  a.click();
}

async function init() {
  const [cfg, roads, bends, junctions, realOsm] = await Promise.all([
    fetch("data/config.json").then((r) => r.json()),
    fetch("data/roads.json").then((r) => r.json()),
    fetch("data/bends.json").then((r) => r.json()),
    fetch("data/junctions.json").then((r) => r.json()),
    fetch("data/real_osm.json").then((r) => (r.ok ? r.json() : null)).catch(() => null),
  ]);

  state.cfg = cfg;
  state.regions.push(buildRegionContext("Ambedkar Nagar", roads.origin, roads.corridors, bends.bends, junctions.junctions));
  if (realOsm) {
    state.regions.push(buildRegionContext("Brazil PVS", realOsm.origin, realOsm.corridors, realOsm.bends, realOsm.junctions));
  }

  state.map = L.map("map").setView([roads.origin.lat0, roads.origin.lon0], 13);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: "&copy; OpenStreetMap contributors",
    maxZoom: 19,
  }).addTo(state.map);

  for (const c of roads.corridors) L.polyline(c.coords, { color: "#5f6368", weight: 2, opacity: 0.45 }).addTo(state.map);
  state.localLayer = L.layerGroup().addTo(state.map);
  state.trailLine = L.polyline([], { color: "#1a73e8", weight: 4, opacity: 0.85 }).addTo(state.map);
  state.vehicleMarker = L.circleMarker([roads.origin.lat0, roads.origin.lon0], {
    radius: 8,
    color: "#ffffff",
    fillColor: "#1a73e8",
    fillOpacity: 1,
    weight: 2.5,
  }).addTo(state.map);

  document.getElementById("btnVoice").addEventListener("click", toggleVoice);
  document.getElementById("btnRecenter").addEventListener("click", () => {
    const ll = state.vehicleMarker.getLatLng();
    state.map.setView(ll, 16);
  });
  document.getElementById("btnDownloadCsv").addEventListener("click", downloadRecordedCsv);

  startLiveGps();
}

init().catch((err) => {
  console.error(err);
  setStatus("red", "Load Error", err.message);
});
