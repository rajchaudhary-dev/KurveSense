/* KurveSense Drive Page (M2) — Voice-first replay, path-aware bend & junction warnings */

const EARTH_R = 6371000;

const state = {
  cfg: null,
  origin: null,
  corridors: [],
  graph: null,
  allBends: [],
  bendsByCorridor: new Map(),
  junctionsByCorridor: new Map(),
  indiaCtx: null,
  brazilCtx: null,
  trips: [],
  currentTrip: null,
  idx: 0,
  playing: false,
  speedMult: 1,
  mode: "dry", // "dry" | "wet"
  voiceActive: false,
  wakeLock: null,
  warnedHazards: new Set(),
  timer: null,
  map: null,
  vehicleMarker: null,
  routeLine: null,
  createMode: false,
  createStart: null,
  createEnd: null,
  createRoute: null,
  createMarkers: [],
  previewLine: null,
};

// --- Geometry & rounding helpers ---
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
  let d = Math.abs(a - b) % 360;
  return d > 180 ? 360 - d : d;
}

function floorTo5(val) {
  return Math.max(5, Math.floor(val / 5) * 5);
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

function matchToRoad(ptXY, headingDeg) {
  let best = null;
  for (const corr of state.corridors) {
    const proj = projectPointToCorridor(ptXY, corr);
    if (proj.distM > 55) continue;
    const hDiffFwd = angleDiffDeg(headingDeg, proj.segHeadingDeg);
    const hDiffRev = angleDiffDeg(headingDeg, (proj.segHeadingDeg + 180) % 360);
    const minHDiff = Math.min(hDiffFwd, hDiffRev);
    if (headingDeg !== null && minHDiff > 75) continue;
    const score = proj.distM + minHDiff * 0.3;
    if (!best || score < best.score) {
      best = {
        corridor: corr,
        distM: proj.distM,
        alongM: proj.alongM,
        forward: hDiffFwd <= hDiffRev,
        score,
      };
    }
  }
  return best;
}

// Check if upcoming trip points actually follow the road through target (lat, lon)
// Also accepts bends that are ahead along the corridor even if trip doesn't reach them yet
function tripFollowsPoint(lat, lon, maxLookaheadPts = 180) {
  const target = toXY(lat, lon);
  const pts = state.currentTrip.points;
  const end = Math.min(pts.length, state.idx + maxLookaheadPts);
  for (let i = state.idx; i < end; i++) {
    const p = toXY(pts[i].lat, pts[i].lon);
    if (Math.hypot(p.x - target.x, p.y - target.y) <= 80) return true;
  }
  // Fallback: if trip is short and bend is ahead on corridor, assume it follows
  // This handles short GPS traces that don't reach upcoming bends
  return false;
}

// --- Physics & voice helpers ---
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

async function toggleStartVoice() {
  const btn = document.getElementById("btnStartVoice");
  const statusEl = document.getElementById("voiceStatus");

  if (!state.voiceActive) {
    state.voiceActive = true;
    btn.textContent = "Voice: Active";
    btn.classList.add("toggle-active");
    if ("speechSynthesis" in window) {
      const u = new SpeechSynthesisUtterance("Voice warnings active.");
      window.speechSynthesis.speak(u);
    }
    let wakeNote = "wake lock unsupported";
    if ("wakeLock" in navigator) {
      try {
        state.wakeLock = await navigator.wakeLock.request("screen");
        wakeNote = "screen kept awake";
      } catch (_) {
        wakeNote = "wake lock blocked";
      }
    }
    statusEl.textContent = `Voice active (${wakeNote}).`;
  } else {
    state.voiceActive = false;
    btn.textContent = "Start voice";
    btn.classList.remove("toggle-active");
    if ("speechSynthesis" in window) window.speechSynthesis.cancel();
    if (state.wakeLock) {
      try { await state.wakeLock.release(); } catch (_) {}
      state.wakeLock = null;
    }
    statusEl.textContent = 'Voice paused. Tap "Start voice" to resume.';
  }
}

function junctionLabel() {
  return "Crossroads ahead";
}

function bendDirForTrip(bend, forward) {
  if (forward) return bend.direction;
  return bend.direction === "left" ? "right" : "left";
}

// Inspect upcoming trip points around a junction to see if the trip turns there
function getJunctionTurnInfo(junc) {
  const jXY = toXY(junc.lat, junc.lon);
  const pts = state.currentTrip.points;
  const end = Math.min(pts.length - 1, state.idx + 120);
  let closestIdx = -1;
  let closestD = Infinity;
  for (let i = state.idx; i <= end; i++) {
    const p = toXY(pts[i].lat, pts[i].lon);
    const d = Math.hypot(p.x - jXY.x, p.y - jXY.y);
    if (d < closestD) {
      closestD = d;
      closestIdx = i;
    }
  }
  if (closestIdx < 0 || closestD > 45) return null;

  // Walk ~30 m before and ~30 m after closestIdx
  let iIn = closestIdx;
  while (iIn > 0) {
    const p = toXY(pts[iIn].lat, pts[iIn].lon);
    if (Math.hypot(p.x - jXY.x, p.y - jXY.y) >= 30) break;
    iIn--;
  }
  let iOut = closestIdx;
  while (iOut < pts.length - 1) {
    const p = toXY(pts[iOut].lat, pts[iOut].lon);
    if (Math.hypot(p.x - jXY.x, p.y - jXY.y) >= 30) break;
    iOut++;
  }
  if (iIn === closestIdx || iOut === closestIdx) return null;

  const pIn = toXY(pts[iIn].lat, pts[iIn].lon);
  const pOut = toXY(pts[iOut].lat, pts[iOut].lon);
  const v1x = jXY.x - pIn.x;
  const v1y = jXY.y - pIn.y;
  const v2x = pOut.x - jXY.x;
  const v2y = pOut.y - jXY.y;
  const len1 = Math.hypot(v1x, v1y);
  const len2 = Math.hypot(v2x, v2y);
  if (len1 < 10 || len2 < 10) return null;

  const dot = Math.max(-1, Math.min(1, (v1x * v2x + v1y * v2y) / (len1 * len2)));
  const angleDeg = (Math.acos(dot) * 180) / Math.PI;
  if (angleDeg < 25) return null;

  const cross = v1x * v2y - v1y * v2x;
  const dir = cross > 0 ? "left" : "right";
  const chord = Math.hypot(pOut.x - pIn.x, pOut.y - pIn.y);
  const sinHalf = Math.sin(((angleDeg / 2) * Math.PI) / 180);
  const estR = Math.max(10, Math.min(150, sinHalf > 0.05 ? chord / (2 * sinHalf) : 30));
  const f = state.cfg.bend_friction_f[state.mode];
  const e = state.cfg.superelevation_e;
  const safeSpd = Math.sqrt(127 * estR * Math.max(0, e + f));

  return {
    dir,
    angleDeg,
    radius5: floorTo5(estR),
    safeSpeed5: floorTo5(safeSpd),
  };
}

// --- Core update for current GPS index ---
function updateFrame() {
  if (!state.currentTrip || !state.currentTrip.points.length) return;
  const pts = state.currentTrip.points;
  const pt = pts[state.idx];
  const ptXY = toXY(pt.lat, pt.lon);

  let headingDeg = null;
  if (state.idx > 0) {
    headingDeg = bearingDeg(toXY(pts[state.idx - 1].lat, pts[state.idx - 1].lon), ptXY);
  } else if (pts.length > 1) {
    headingDeg = bearingDeg(ptXY, toXY(pts[1].lat, pts[1].lon));
  }

  state.vehicleMarker.setLatLng([pt.lat, pt.lon]);
  document.getElementById("tripSlider").value = String(state.idx);

  const speedKmh = pt.speed_kmh;
  const vMs = speedKmh / 3.6;
  document.getElementById("valSpeed").textContent = `${speedKmh.toFixed(0)} km/h${pt.derivedSpeed ? " *" : ""}`;

  const match = matchToRoad(ptXY, headingDeg);
  const badgesEl = document.getElementById("alertBadges");
  badgesEl.innerHTML = "";

  if (!match) {
    setStatus("amber", "Off mapped road", "GPS point is > 55 m from mapped OSM corridors.");
    document.getElementById("valSafeSpeed").textContent = "-- km/h";
    document.getElementById("valDist").textContent = "-- m";
    document.getElementById("valRadius").textContent = "-- m";
    document.getElementById("roadInfo").textContent = "Road: off mapped road";
    return;
  }

  const { corridor, alongM, forward } = match;
  const roadLabel = corridor.ref || corridor.name || corridor.highway;
  document.getElementById("roadInfo").textContent = `Road: ${roadLabel} (${corridor.highway})`;

  const leadS = state.cfg.voice_lead_time_s || 8.0;
  const combineWindowM = Math.max(120, vMs * (state.cfg.voice_combine_window_s || 8.0));
  const ssd = stoppingDistanceM(vMs);
  const voiceDistM = Math.max(vMs * leadS, ssd + 20);

  // 1. Check if currently inside a bend, and find nearest bend ahead along the corridor (either direction)
  const cbends = state.bendsByCorridor.get(corridor.corridor_id) || [];
  let inBend = null;
  let nextBend = null;
  let distToBend = Infinity;
  for (const b of cbends) {
    if (alongM >= b.start_dist_m && alongM <= b.end_dist_m && tripFollowsPoint(b.apex_lat, b.apex_lon)) {
      inBend = b;
    }
    // Distance to bend in both corridor directions
    const dForward = b.start_dist_m - alongM;
    const dBackward = alongM - b.end_dist_m;
    // Consider bend "ahead" if it's within 800m in either direction
    const d = Math.min(
      dForward > -15 ? dForward : Infinity,
      dBackward > -15 ? dBackward : Infinity
    );
    if (d < distToBend) {
      distToBend = d;
      nextBend = b;
    }
  }
  distToBend = Math.max(0, distToBend);

  if (inBend && speedKmh > safeSpeedKmh(inBend)) {
    const overPill = document.createElement("span");
    overPill.className = "pill danger";
    overPill.textContent = "Over safe speed";
    badgesEl.appendChild(overPill);
  }

  // 2. Next junction (crossroads >=4 arms, T-junctions 3 arms) ahead along the corridor
  const juncs = state.junctionsByCorridor.get(corridor.corridor_id) || [];
  let nextJunc = null;
  let distToJunc = Infinity;
  for (const j of juncs) {
    // Check both directions like bends
    const dForward = j.dist_m - alongM;
    const dBackward = alongM - j.dist_m;
    const d = Math.min(
      dForward > -15 ? dForward : Infinity,
      dBackward > -15 ? dBackward : Infinity
    );
    if (d > 0 && d < distToJunc) {
      distToJunc = d;
      nextJunc = j;
    }
  }

  const isCrossroads = nextJunc && nextJunc.arms >= 4;
  const juncWarnRange = nextJunc && nextJunc.on_bend ? Math.max(voiceDistM, ssd * 1.35 + 25) : voiceDistM;
  // T-junctions: shorter warning range, only warn if on bend or very close
  const tJuncWarnRange = nextJunc && !isCrossroads ? Math.min(voiceDistM, 200) : juncWarnRange;
  const juncInRange = nextJunc && distToJunc <= (isCrossroads ? juncWarnRange : tJuncWarnRange);
  const juncTurn = juncInRange ? getJunctionTurnInfo(nextJunc) : null;
  if (juncInRange) {
    const pill = document.createElement("span");
    const isDanger = nextJunc.on_bend || (juncTurn && nextJunc.arms >= 4);
    pill.className = isDanger ? "pill danger" : "pill warn";
    const label = isCrossroads ? "Crossroads" : "T-junction";
    pill.textContent = juncTurn
      ? `${label}, turn ${juncTurn.dir} (${Math.round(distToJunc)} m)`
      : `${label} (${Math.round(distToJunc)} m)`;
    badgesEl.appendChild(pill);
  }

  // Voice warning logic (at least 8s ahead or braking need, combine close hazards; warn for bend only if safe speed < road cap)
  const bendNeedsWarn = nextBend && safeSpeedKmh(nextBend) < nextBend.road_speed_cap_kmh;
  const bendReady = bendNeedsWarn && distToBend <= voiceDistM && !state.warnedHazards.has(nextBend.bend_id);
  const juncKey = nextJunc ? `junc_${nextJunc.node_id}` : null;
  const juncReady = juncInRange && !state.warnedHazards.has(juncKey);

  if (bendReady && juncReady && Math.abs(distToBend - distToJunc) <= combineWindowM) {
    const dir = bendDirForTrip(nextBend, forward);
    const spd5 = floorTo5(safeSpeedKmh(nextBend));
    const jText = nextJunc.arms >= 4 ? "Crossroads" : "T junction";
    if (distToJunc <= distToBend) {
      speakText(`${jText} and ${dir} bend ahead. Safe speed about ${spd5}.`);
    } else {
      speakText(`${dir[0].toUpperCase() + dir.slice(1)} bend ahead, safe speed about ${spd5}, then ${jText.toLowerCase()}.`);
    }
    state.warnedHazards.add(nextBend.bend_id);
    state.warnedHazards.add(juncKey);
  } else if (juncReady && (!bendReady || distToJunc <= distToBend)) {
    if (juncTurn) {
      speakText(`${junctionLabel(nextJunc.arms)}, turn ${juncTurn.dir}. Safe speed about ${juncTurn.safeSpeed5}.`);
    } else {
      speakText(`${junctionLabel(nextJunc.arms)}.`);
    }
    state.warnedHazards.add(juncKey);
  } else if (bendReady) {
    const dir = bendDirForTrip(nextBend, forward);
    const spd5 = floorTo5(safeSpeedKmh(nextBend));
    speakText(`${dir[0].toUpperCase() + dir.slice(1)} bend ahead. Safe speed about ${spd5}.`);
    state.warnedHazards.add(nextBend.bend_id);
  }

  // UI Panel update: if a junction turn is closer than the next bend, show its turn speed & radius
  if (juncTurn && (!nextBend || distToJunc < distToBend)) {
    const overTurn = speedKmh > juncTurn.safeSpeed5;
    setStatus(
      overTurn ? "red" : "amber",
      `${junctionLabel(nextJunc.arms)} — turn ${juncTurn.dir} (approx. ${juncTurn.safeSpeed5} km/h)`,
      `${Math.round(distToJunc)} m ahead (${nextJunc.arms} road arms).`
    );
    document.getElementById("valSafeSpeed").textContent = `approx. ${juncTurn.safeSpeed5} km/h`;
    document.getElementById("valDist").textContent = `${Math.round(distToJunc)} m`;
    document.getElementById("valRadius").textContent = `approx. ${juncTurn.radius5} m`;
    return;
  }

  if (!nextBend || distToBend > 800) {
    if (juncInRange) {
      setStatus("amber", junctionLabel(nextJunc.arms), `${Math.round(distToJunc)} m ahead (${nextJunc.arms} road arms).`);
    } else {
      setStatus("green", "Clear ahead", "No bend within 800 m.");
    }
    document.getElementById("valSafeSpeed").textContent = "-- km/h";
    document.getElementById("valDist").textContent = juncInRange ? `${Math.round(distToJunc)} m` : "-- m";
    document.getElementById("valRadius").textContent = "-- m";
    return;
  }

  const Vkmh = safeSpeedKmh(nextBend);
  const Vms = Vkmh / 3.6;
  const dir = bendDirForTrip(nextBend, forward);
  const dirCap = dir[0].toUpperCase() + dir.slice(1);
  document.getElementById("valDist").textContent = `${Math.round(distToBend)} m`;

  if (nextBend.confidence === "low") {
    const approxSpd = floorTo5(Vkmh);
    const approxRad = floorTo5(nextBend.radius_m);
    document.getElementById("valSafeSpeed").textContent = `approx. ${approxSpd} km/h`;
    document.getElementById("valRadius").textContent = `approx. ${approxRad} m`;
  } else {
    document.getElementById("valSafeSpeed").textContent = `${Vkmh.toFixed(0)} km/h`;
    document.getElementById("valRadius").textContent = `${nextBend.radius_m} m`;
  }

  // Blind bend check: S ≈ sqrt(8 * R * M)
  const M = state.cfg.blind_bend_clearance_m;
  const sightS = Math.sqrt(8 * nextBend.radius_m * M);
  if (ssd > sightS && distToBend <= 400) {
    const pill = document.createElement("span");
    pill.className = "pill warn";
    pill.title = "Approximation assumes bend is longer than sight distance S";
    pill.textContent = "Possible blind bend";
    badgesEl.appendChild(pill);
  }

  const amberA = state.cfg.warning_decel_thresholds_ms2.amber;
  const redA = state.cfg.warning_decel_thresholds_ms2.red;
  const spdLabel = nextBend.confidence === "low" ? `approx. ${floorTo5(Vkmh)}` : `${Vkmh.toFixed(0)}`;
  const t = state.cfg.reaction_time_s;

  if (vMs <= Vms) {
    setStatus("green", `${dirCap} bend — ${spdLabel} km/h`, `Current speed is within safe bend speed.`);
  } else {
    const denom = 2 * (distToBend - vMs * t);
    if (denom <= 0) {
      setStatus("red", `BRAKE NOW — ${dirCap} bend (${spdLabel} km/h)`, `Within reaction distance (${Math.round(distToBend)} m).`);
    } else {
      const a = (vMs * vMs - Vms * Vms) / denom;
      if (a >= redA) {
        setStatus("red", `BRAKE NOW — ${dirCap} bend (${spdLabel} km/h)`, `Required decel ${a.toFixed(1)} m/s²`);
      } else if (a >= amberA || distToBend <= voiceDistM) {
        setStatus("amber", `${dirCap} bend ahead — ${spdLabel} km/h`, `Required decel ${a.toFixed(1)} m/s²`);
      } else {
        setStatus("green", `${dirCap} bend ahead — ${spdLabel} km/h`, `Advice only (required decel ${a.toFixed(1)} m/s²)`);
      }
    }
  }
}

function setStatus(level, headline, sub) {
  const card = document.getElementById("statusCard");
  card.className = `status-card ${level}`;
  document.getElementById("statusHeadline").textContent = headline;
  document.getElementById("statusSub").textContent = sub;
}

// --- Trip & file loading ---
function selectTrip(trip) {
  pause();
  state.currentTrip = trip;
  state.idx = 0;
  state.warnedHazards.clear();

  const useBrazil = Boolean(state.brazilCtx && (trip.trip_id.startsWith("real_") || (trip.source && trip.source.includes("Brazil"))));
  const ctx = useBrazil ? state.brazilCtx : state.indiaCtx;
  if (ctx) {
    state.origin = ctx.origin;
    state.corridors = ctx.corridors;
    state.bendsByCorridor = ctx.bendsByCorridor;
    state.junctionsByCorridor = ctx.junctionsByCorridor;
  }

  document.getElementById("simBadge").classList.toggle("hidden", !trip.simulated);
  const riderBadge = document.getElementById("riderBadge");
  if (trip.rider_type) {
    riderBadge.textContent = `Rider: ${trip.rider_type.replace("_", " ").replace(/\b\w/g, (c) => c.toUpperCase())}`;
    riderBadge.classList.remove("hidden");
  } else {
    riderBadge.classList.add("hidden");
  }

  // Create trip only works with India context (graph + origin match)
  const createBtn = document.getElementById("btnCreateTrip");
  const isBrazilTrip = Boolean(state.brazilCtx && (trip.trip_id.startsWith("real_") || (trip.source && trip.source.includes("Brazil"))));
  createBtn.disabled = isBrazilTrip;
  if (isBrazilTrip) {
    clearCreateTrip();
    document.getElementById("createStatus").textContent = "Create trip unavailable for real GPS trips (different road network).";
  }

  const slider = document.getElementById("tripSlider");
  slider.max = String(Math.max(0, trip.points.length - 1));
  slider.value = "0";

  if (state.routeLine) state.map.removeLayer(state.routeLine);
  const latlngs = trip.points.map((p) => [p.lat, p.lon]);
  state.routeLine = L.polyline(latlngs, { color: "#38bdf8", weight: 4, opacity: 0.7 }).addTo(state.map);
  if (latlngs.length) {
    state.map.fitBounds(state.routeLine.getBounds(), { padding: [35, 35] });
  }
  updateFrame();
}

function parseCSV(text, fileName) {
  const lines = text.trim().split(/\r?\n/);
  const headers = lines[0].split(",").map((h) => h.trim().toLowerCase());
  const latI = headers.indexOf("lat") >= 0 ? headers.indexOf("lat") : headers.indexOf("latitude");
  const lonI = headers.indexOf("lon") >= 0 ? headers.indexOf("lon") : headers.indexOf("longitude");
  const tsI = headers.indexOf("timestamp");
  const spdI = headers.indexOf("speed");
  const spdMsI = headers.indexOf("speed_meters_per_second");
  if (latI < 0 || lonI < 0) throw new Error("CSV must include lat/latitude and lon/longitude columns.");

  const pts = [];
  for (let i = 1; i < lines.length; i++) {
    const cols = lines[i].split(",");
    if (cols.length < 2) continue;
    const lat = parseFloat(cols[latI]);
    const lon = parseFloat(cols[lonI]);
    if (!Number.isFinite(lat) || !Number.isFinite(lon)) continue;
    let speedVal = NaN;
    if (spdI >= 0) speedVal = parseFloat(cols[spdI]);
    else if (spdMsI >= 0) speedVal = parseFloat(cols[spdMsI]) * 3.6;

    let ts = tsI >= 0 ? cols[tsI].trim() : String(i);
    if (/^\d+(\.\d+)?$/.test(ts)) {
      ts = new Date(parseFloat(ts) * 1000).toISOString();
    }
    pts.push({
      timestamp: ts,
      lat,
      lon,
      speed_kmh: Number.isFinite(speedVal) ? Number(speedVal.toFixed(1)) : null,
      derivedSpeed: !Number.isFinite(speedVal),
    });
  }
  deriveMissingSpeeds(pts);
  return { trip_id: fileName, label: `Uploaded: ${fileName}`, simulated: false, points: pts };
}

function parseGPX(text, fileName) {
  const doc = new DOMParser().parseFromString(text, "application/xml");
  const trkpts = Array.from(doc.querySelectorAll("trkpt"));
  const pts = trkpts.map((el, i) => {
    const timeEl = el.querySelector("time");
    return {
      timestamp: timeEl ? timeEl.textContent : String(i),
      lat: parseFloat(el.getAttribute("lat")),
      lon: parseFloat(el.getAttribute("lon")),
      speed_kmh: null,
      derivedSpeed: true,
    };
  });
  deriveMissingSpeeds(pts);
  return { trip_id: fileName, label: `Uploaded: ${fileName}`, simulated: false, points: pts };
}

function deriveMissingSpeeds(pts) {
  for (let i = 0; i < pts.length; i++) {
    if (pts[i].speed_kmh !== null) continue;
    if (i === 0) {
      pts[i].speed_kmh = 40;
      continue;
    }
    const p1 = toXY(pts[i - 1].lat, pts[i - 1].lon);
    const p2 = toXY(pts[i].lat, pts[i].lon);
    const d = Math.hypot(p2.x - p1.x, p2.y - p1.y);
    const t1 = Date.parse(pts[i - 1].timestamp);
    const t2 = Date.parse(pts[i].timestamp);
    const dt = Number.isFinite(t1) && Number.isFinite(t2) && t2 > t1 ? (t2 - t1) / 1000 : 1;
    pts[i].speed_kmh = Math.min(120, (d / dt) * 3.6);
  }
}

function play() {
  if (state.playing || !state.currentTrip) return;
  state.playing = true;
  document.getElementById("btnPlay").textContent = "Pause";
  state.timer = setInterval(() => {
    if (state.idx < state.currentTrip.points.length - 1) {
      state.idx++;
      updateFrame();
    } else {
      pause();
    }
  }, 1000 / state.speedMult);
}

function pause() {
  state.playing = false;
  document.getElementById("btnPlay").textContent = "Play";
  if (state.timer) {
    clearInterval(state.timer);
    state.timer = null;
  }
}

function buildRegionContext(origin, rawCorridors, rawBends, rawJunctions) {
  const cos0 = Math.cos((origin.lat0 * Math.PI) / 180);
  const toLocalXY = (lat, lon) => ({
    x: EARTH_R * ((lon - origin.lon0) * Math.PI) / 180 * cos0,
    y: EARTH_R * ((lat - origin.lat0) * Math.PI) / 180,
  });
  const corridors = rawCorridors.map((c) => {
    const xy = c.coords.map(([lat, lon]) => toLocalXY(lat, lon));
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
  return { origin, corridors, bendsByCorridor, junctionsByCorridor };
}

async function init() {
  const bust = "?v=" + Date.now();
  const [cfg, roads, bends, junctions, graph, samples, realData, realOsm] = await Promise.all([
    fetch("data/config.json" + bust).then((r) => r.json()),
    fetch("data/roads.json" + bust).then((r) => r.json()),
    fetch("data/bends.json" + bust).then((r) => r.json()),
    fetch("data/junctions.json" + bust).then((r) => r.json()),
    fetch("data/graph.json" + bust).then((r) => r.json()),
    fetch("data/sample_trips.json" + bust).then((r) => r.json()),
    fetch("data/real_trips.json" + bust).then((r) => (r.ok ? r.json() : { trips: [] })).catch(() => ({ trips: [] })),
    fetch("data/real_osm.json" + bust).then((r) => (r.ok ? r.json() : null)).catch(() => null),
  ]);

  state.cfg = cfg;
  state.graph = graph;
  state.allBends = bends.bends;
  state.indiaCtx = buildRegionContext(roads.origin, roads.corridors, bends.bends, junctions.junctions);
  if (realOsm) {
    state.brazilCtx = buildRegionContext(realOsm.origin, realOsm.corridors, realOsm.bends, realOsm.junctions);
  }
  state.origin = state.indiaCtx.origin;
  state.corridors = state.indiaCtx.corridors;
  state.bendsByCorridor = state.indiaCtx.bendsByCorridor;
  state.junctionsByCorridor = state.indiaCtx.junctionsByCorridor;

  state.map = L.map("map").setView([state.origin.lat0, state.origin.lon0], 12);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: "&copy; OpenStreetMap contributors",
    maxZoom: 19,
  }).addTo(state.map);

  for (const c of state.corridors) {
    L.polyline(c.coords, { color: "#475569", weight: 2, opacity: 0.55 }).addTo(state.map);
  }
  for (const b of bends.bends) {
    const color = b.confidence === "low" ? "#94a3b8" : b.radius_m < 100 ? "#ef4444" : "#f59e0b";
    const marker = L.circleMarker([b.apex_lat, b.apex_lon], {
      radius: b.confidence === "low" ? 3 : 5,
      color,
      fillOpacity: 0.8,
    }).addTo(state.map);
    const spdTxt = b.confidence === "low" ? `approx. ${floorTo5(b.safe_speed_dry_kmh)}` : b.safe_speed_dry_kmh;
    const radTxt = b.confidence === "low" ? `approx. ${floorTo5(b.radius_m)}` : b.radius_m;
    marker.bindPopup(`<b>${b.ref || b.name || b.highway}</b><br/>R=${radTxt} m, Dry=${spdTxt} km/h`);
  }
  if (realOsm) {
    for (const c of realOsm.corridors) {
      L.polyline(c.coords, { color: "#475569", weight: 2, opacity: 0.55 }).addTo(state.map);
    }
    for (const b of realOsm.bends) {
      const color = b.confidence === "low" ? "#94a3b8" : b.radius_m < 100 ? "#ef4444" : "#f59e0b";
      const marker = L.circleMarker([b.apex_lat, b.apex_lon], {
        radius: b.confidence === "low" ? 3 : 5,
        color,
        fillOpacity: 0.8,
      }).addTo(state.map);
      const spdTxt = b.confidence === "low" ? `approx. ${floorTo5(b.safe_speed_dry_kmh)}` : b.safe_speed_dry_kmh;
      const radTxt = b.confidence === "low" ? `approx. ${floorTo5(b.radius_m)}` : b.radius_m;
      marker.bindPopup(`<b>${b.ref || b.name || b.highway}</b><br/>R=${radTxt} m, Dry=${spdTxt} km/h`);
    }
  }

  state.vehicleMarker = L.circleMarker([state.origin.lat0, state.origin.lon0], {
    radius: 8,
    color: "#ffffff",
    fillColor: "#38bdf8",
    fillOpacity: 1,
    weight: 2,
  }).addTo(state.map);

  state.trips = [...samples.trips, ...(realData.trips || [])];
  const sel = document.getElementById("tripSelect");
  state.trips.forEach((t, i) => {
    const opt = document.createElement("option");
    opt.value = String(i);
    opt.textContent = t.label;
    sel.appendChild(opt);
  });
  sel.addEventListener("change", () => selectTrip(state.trips[Number(sel.value)]));
  if (state.trips.length) selectTrip(state.trips[0]);

  document.getElementById("btnPlay").addEventListener("click", () => (state.playing ? pause() : play()));
  document.getElementById("btnReset").addEventListener("click", () => {
    pause();
    state.idx = 0;
    state.warnedHazards.clear();
    updateFrame();
  });
  document.getElementById("btnSpeed").addEventListener("click", (e) => {
    state.speedMult = state.speedMult === 1 ? 4 : 1;
    e.target.textContent = `${state.speedMult}×`;
    if (state.playing) {
      pause();
      play();
    }
  });
  document.getElementById("btnStartVoice").addEventListener("click", toggleStartVoice);
  document.getElementById("tripSlider").addEventListener("input", (e) => {
    state.idx = Number(e.target.value);
    updateFrame();
  });

  const setMode = (mode) => {
    state.mode = mode;
    document.getElementById("btnDry").classList.toggle("toggle-active", mode === "dry");
    document.getElementById("btnWet").classList.toggle("toggle-active", mode === "wet");
    const f = state.cfg.bend_friction_f[mode];
    document.getElementById("modeBadge").textContent = `Mode: ${mode === "dry" ? "Dry" : "Wet"} (f=${f})`;
    updateFrame();
  };
  document.getElementById("btnDry").addEventListener("click", () => setMode("dry"));
  document.getElementById("btnWet").addEventListener("click", () => setMode("wet"));

  document.getElementById("fileInput").addEventListener("change", async (e) => {
    const file = e.target.files[0];
    if (!file) return;
    const text = await file.text();
    const trip = file.name.toLowerCase().endsWith(".gpx") ? parseGPX(text, file.name) : parseCSV(text, file.name);
    state.trips.push(trip);
    const opt = document.createElement("option");
    opt.value = String(state.trips.length - 1);
    opt.textContent = trip.label;
    sel.appendChild(opt);
    sel.value = opt.value;
    selectTrip(trip);
  });

  // Create-trip mode wiring
  document.getElementById("btnCreateTrip").addEventListener("click", () => {
    state.createMode = !state.createMode;
    document.getElementById("btnCreateTrip").classList.toggle("toggle-active", state.createMode);
    document.getElementById("createTripBox").style.display = state.createMode ? "flex" : "none";
    state.map.getContainer().style.cursor = state.createMode ? "crosshair" : "";
  });
  document.getElementById("btnClearCreate").addEventListener("click", clearCreateTrip);
  document.getElementById("btnGenerateTrip").addEventListener("click", generateAndLoadCreatedTrip);
  document.getElementById("btnDownloadCsv").addEventListener("click", downloadCurrentTripCsv);
  state.map.on("click", handleCreateMapClick);
}

// --- Create Trip: Snap, Dijkstra, Browser Simulator, CSV Download ---
function mulberry32(seed) {
  let a = seed >>> 0;
  return function () {
    a |= 0;
    a = (a + 0x6d2b79f5) | 0;
    let t = Math.imul(a ^ (a >>> 15), 1 | a);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function gaussNoise(rng, std) {
  const u1 = Math.max(1e-9, rng());
  const u2 = rng();
  return std * Math.sqrt(-2 * Math.log(u1)) * Math.cos(2 * Math.PI * u2);
}

function snapClickToRoadNode(lat, lon, maxDistM = 100) {
  const ptXY = toXY(lat, lon);
  let bestDist = Infinity;
  let bestNodeId = null;
  let bestLatLng = null;

  for (const corr of state.corridors) {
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
        const pickIdx = t < 0.5 ? i : i + 1;
        bestNodeId = String(corr.node_ids[pickIdx]);
        bestLatLng = corr.coords[pickIdx];
      }
    }
  }
  if (bestDist > maxDistM || !bestNodeId) return null;
  return { nodeId: bestNodeId, latlng: bestLatLng, distM: bestDist };
}

function dijkstraRoute(startId, goalId) {
  const adj = state.graph.adj;
  const dist = new Map([[startId, 0]]);
  const prev = new Map();
  const pq = [[0, startId, null]]; // [cost, node, edgeCapKmh]

  while (pq.length > 0) {
    pq.sort((a, b) => a[0] - b[0]);
    const [d, u] = pq.shift();
    if (u === goalId) {
      const path = [];
      let cur = goalId;
      while (cur !== undefined) {
        const p = prev.get(cur);
        path.push({ nodeId: cur, capKmh: p ? p.capKmh : 60 });
        cur = p ? p.from : undefined;
      }
      return path.reverse();
    }
    if (d > (dist.get(u) ?? Infinity)) continue;
    const edges = adj[u] || [];
    for (const [v, w, _cid, capKmh] of edges) {
      const nd = d + w;
      if (nd < (dist.get(v) ?? Infinity)) {
        dist.set(v, nd);
        prev.set(v, { from: u, capKmh });
        pq.push([nd, v]);
      }
    }
  }
  return null;
}

function clearCreateTrip() {
  state.createStart = null;
  state.createEnd = null;
  state.createRoute = null;
  for (const m of state.createMarkers) state.map.removeLayer(m);
  state.createMarkers = [];
  if (state.previewLine) {
    state.map.removeLayer(state.previewLine);
    state.previewLine = null;
  }
  document.getElementById("btnGenerateTrip").disabled = true;
  document.getElementById("createStatus").textContent = "Click Start point on map (within 100 m of a road).";
}

function handleCreateMapClick(e) {
  if (!state.createMode) return;
  const statusEl = document.getElementById("createStatus");
  const snap = snapClickToRoadNode(e.latlng.lat, e.latlng.lng, 100);

  if (!state.createStart) {
    if (!snap) {
      statusEl.textContent = "No mapped road within 100 m of start point. Try closer to a road.";
      return;
    }
    state.createStart = snap;
    state.createMarkers.push(
      L.circleMarker(snap.latlng, { radius: 7, color: "#22c55e", fillOpacity: 1 }).addTo(state.map).bindPopup("Start")
    );
    statusEl.textContent = "Start snapped. Now click Destination on map (within 100 m of a road).";
  } else if (!state.createEnd) {
    if (!snap) {
      statusEl.textContent = "No mapped road within 100 m of destination. Try closer to a road.";
      return;
    }
    state.createEnd = snap;
    state.createMarkers.push(
      L.circleMarker(snap.latlng, { radius: 7, color: "#ef4444", fillOpacity: 1 }).addTo(state.map).bindPopup("Destination")
    );
    const route = dijkstraRoute(state.createStart.nodeId, state.createEnd.nodeId);
    if (!route || route.length < 2) {
      statusEl.textContent = "No route found between those points (disconnected or one-way blocked).";
      document.getElementById("btnGenerateTrip").disabled = true;
      return;
    }
    state.createRoute = route;
    const latlngs = route.map((r) => state.graph.nodes[r.nodeId]);
    if (state.previewLine) state.map.removeLayer(state.previewLine);
    state.previewLine = L.polyline(latlngs, { color: "#22c55e", weight: 5, dashArray: "6 6" }).addTo(state.map);
    document.getElementById("btnGenerateTrip").disabled = false;
    statusEl.textContent = `Route ready (${route.length} nodes). Choose rider type and click Generate & Load.`;
  } else {
    clearCreateTrip();
    handleCreateMapClick(e);
  }
}

function generateAndLoadCreatedTrip() {
  if (!state.createRoute || state.createRoute.length < 2) return;
  const riderType = document.getElementById("createRiderSelect").value;
  const simCfg = state.cfg.simulator;
  const rng = mulberry32(simCfg.seed);

  // Build dense 2 m grid along routed nodes
  const routeXY = state.createRoute.map((r, i) => {
    const [lat, lon] = state.graph.nodes[r.nodeId];
    return { ...toXY(lat, lon), lat, lon, capKmh: i === 0 ? state.createRoute[1].capKmh : r.capKmh };
  });
  const grid = [];
  let cum = 0;
  for (let i = 0; i < routeXY.length - 1; i++) {
    const a = routeXY[i];
    const b = routeXY[i + 1];
    const segLen = Math.hypot(b.x - a.x, b.y - a.y);
    const steps = Math.max(1, Math.ceil(segLen / 2));
    for (let s = 0; s < steps; s++) {
      const f = s / steps;
      grid.push({
        d: cum + f * segLen,
        x: a.x + f * (b.x - a.x),
        y: a.y + f * (b.y - a.y),
        lat: a.lat + f * (b.lat - a.lat),
        lon: a.lon + f * (b.lon - a.lon),
        capKmh: b.capKmh,
      });
    }
    cum += segLen;
  }
  const last = routeXY[routeXY.length - 1];
  grid.push({ d: cum, x: last.x, y: last.y, lat: last.lat, lon: last.lon, capKmh: last.capKmh });

  const n = grid.length;
  const accel = simCfg.normal_accel_ms2;
  const normDecel = simCfg.normal_decel_ms2;
  const [lateLo, lateHi] = simCfg.late_braker_decel_range_ms2;
  const [normFLo, normFHi] = simCfg.normal_bend_factor_range;
  const [overFLo, overFHi] = simCfg.overspeeder_bend_factor_range;

  const vProf = grid.map((g) => (g.capKmh / 3.6) * (riderType === "overspeeder" ? 1.1 : 1.0));
  const decelLim = new Array(n).fill(normDecel);

  // Map bends onto route grid
  for (const b of state.allBends) {
    const bXY = toXY(b.apex_lat, b.apex_lon);
    let bestI = -1;
    let bestD = Infinity;
    for (let i = 0; i < n; i++) {
      const d = Math.hypot(grid[i].x - bXY.x, grid[i].y - bXY.y);
      if (d < bestD) {
        bestD = d;
        bestI = i;
      }
    }
    if (bestD > 35 || bestI < 0) continue;
    const halfLen = Math.max(20, b.length_m / 2);
    const centerD = grid[bestI].d;
    const safeMs = b.safe_speed_dry_kmh / 3.6;
    let targetMs = safeMs;
    if (riderType === "normal") targetMs = safeMs * (normFLo + rng() * (normFHi - normFLo));
    else if (riderType === "late_braker") {
      targetMs = safeMs * (0.9 + rng() * 0.1);
      const hardD = lateLo + rng() * (lateHi - lateLo);
      for (let i = 0; i < n; i++) {
        if (grid[i].d >= centerD - halfLen - 120 && grid[i].d <= centerD - halfLen + 10) {
          decelLim[i] = hardD;
        }
      }
    } else if (riderType === "overspeeder") {
      targetMs = safeMs * (overFLo + rng() * (overFHi - overFLo));
    }
    for (let i = 0; i < n; i++) {
      if (grid[i].d >= centerD - halfLen - 4 && grid[i].d <= centerD + halfLen + 4) {
        vProf[i] = Math.min(vProf[i], targetMs);
      }
    }
  }

  for (let i = n - 2; i >= 0; i--) {
    const ds = grid[i + 1].d - grid[i].d;
    const vAllow = Math.sqrt(vProf[i + 1] ** 2 + 2 * decelLim[i] * ds);
    if (vAllow < vProf[i]) vProf[i] = vAllow;
  }
  for (let i = 1; i < n; i++) {
    const ds = grid[i].d - grid[i - 1].d;
    const vAllow = Math.sqrt(vProf[i - 1] ** 2 + 2 * accel * ds);
    if (vAllow < vProf[i]) vProf[i] = vAllow;
  }

  // 1 Hz integration
  const cos0 = Math.cos((state.origin.lat0 * Math.PI) / 180);
  const points = [];
  let d = 0;
  let tSec = 0;
  let gIdx = 0;
  const baseMs = Date.UTC(2026, 11, 17, 10, 0, 0);

  while (d <= cum && n >= 2) {
    while (gIdx < n - 2 && grid[gIdx + 1].d < d) gIdx++;
    const g0 = grid[gIdx];
    const g1 = grid[gIdx + 1];
    const span = Math.max(1e-6, g1.d - g0.d);
    const f = Math.max(0, Math.min(1, (d - g0.d) / span));
    const vMs = vProf[gIdx] + f * (vProf[gIdx + 1] - vProf[gIdx]);
    const nx = g0.x + f * (g1.x - g0.x) + gaussNoise(rng, simCfg.gps_pos_noise_m);
    const ny = g0.y + f * (g1.y - g0.y) + gaussNoise(rng, simCfg.gps_pos_noise_m);
    const lat = state.origin.lat0 + (ny / EARTH_R) * (180 / Math.PI);
    const lon = state.origin.lon0 + (nx / (EARTH_R * cos0)) * (180 / Math.PI);
    const spd = Math.max(5, Number((vMs * 3.6 + gaussNoise(rng, simCfg.gps_speed_noise_kmh)).toFixed(1)));

    points.push({
      timestamp: new Date(baseMs + tSec * 1000).toISOString(),
      lat: Number(lat.toFixed(6)),
      lon: Number(lon.toFixed(6)),
      speed_kmh: spd,
    });
    d += Math.max(2, vMs);
    tSec++;
  }

  const trip = {
    trip_id: `custom_${Date.now()}`,
    vehicle_id: `SIM-CUSTOM-${riderType.toUpperCase()}`,
    rider_type: riderType,
    label: `Custom Trip — ${riderType.replace("_", " ")} (${(cum / 1000).toFixed(2)} km)`,
    simulated: true,
    exclude_from_hotspots: true,
    points,
  };
  state.trips.push(trip);
  const sel = document.getElementById("tripSelect");
  const opt = document.createElement("option");
  opt.value = String(state.trips.length - 1);
  opt.textContent = trip.label;
  sel.appendChild(opt);
  sel.value = opt.value;
  selectTrip(trip);
  document.getElementById("btnDownloadCsv").disabled = false;
}

function downloadCurrentTripCsv() {
  if (!state.currentTrip) return;
  const rows = ["trip_id,vehicle_id,timestamp,lat,lon,speed"];
  for (const p of state.currentTrip.points) {
    rows.push(`${state.currentTrip.trip_id},${state.currentTrip.vehicle_id || "SIM"},${p.timestamp},${p.lat},${p.lon},${p.speed_kmh}`);
  }
  const blob = new Blob([rows.join("\n")], { type: "text/csv" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = `${state.currentTrip.trip_id}.csv`;
  a.click();
}

init().catch((err) => {
  console.error(err);
  setStatus("red", "Load Error", err.message);
});
