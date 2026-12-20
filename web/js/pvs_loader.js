/* In-memory loader for unmodified PVS Brazil dataset_gps.csv files */

async function discoverPvsFolders() {
  const fallback = ["psv3", "psv5", "psv6", "psv9"];
  try {
    const resp = await fetch("data/pvs_original/");
    if (!resp.ok) return fallback;
    const ctype = (resp.headers.get("content-type") || "").toLowerCase();
    if (!ctype.includes("text/html")) return fallback;
    const html = await resp.text();
    const doc = new DOMParser().parseFromString(html, "text/html");
    const found = [];
    for (const a of doc.querySelectorAll("a[href]")) {
      const href = a.getAttribute("href") || "";
      if (!href.endsWith("/") || href.startsWith("..") || href.startsWith("/")) continue;
      const name = decodeURIComponent(href.slice(0, -1));
      if (name && !found.includes(name)) found.push(name);
    }
    return found.length ? found : fallback;
  } catch (_) {
    return fallback;
  }
}

function parseOriginalPvsCsv(text, folderName) {
  const lines = text.trim().split(/\r?\n/);
  if (lines.length < 2) return null;
  const headers = lines[0].split(",").map((h) => h.trim());
  const tsI = headers.indexOf("timestamp");
  const latI = headers.indexOf("latitude");
  const lonI = headers.indexOf("longitude");
  const accI = headers.indexOf("accuracy");
  const spdI = headers.indexOf("speed_meters_per_second");
  if (tsI < 0 || latI < 0 || lonI < 0 || spdI < 0) return null;

  const points = [];
  for (let i = 1; i < lines.length; i++) {
    const cols = lines[i].split(",");
    if (cols.length < 4) continue;
    const tsRaw = parseFloat(cols[tsI]);
    const lat = parseFloat(cols[latI]);
    const lon = parseFloat(cols[lonI]);
    const acc = accI >= 0 ? parseFloat(cols[accI]) : 0;
    const spdMs = parseFloat(cols[spdI]);
    if (!Number.isFinite(tsRaw) || !Number.isFinite(lat) || !Number.isFinite(lon) || !Number.isFinite(spdMs)) {
      continue;
    }
    points.push({
      timestamp: new Date(tsRaw * 1000).toISOString(),
      lat: Number(lat.toFixed(6)),
      lon: Number(lon.toFixed(6)),
      accuracy_m: Number.isFinite(acc) ? Number(acc.toFixed(1)) : 0,
      speed_kmh: Number(Math.max(0, spdMs * 3.6).toFixed(1)),
    });
  }

  return {
    trip_id: `real_${folderName}`,
    vehicle_id: `PVS-BR-${folderName.toUpperCase()}`,
    label: `Real Brazil PVS: ${folderName} (${points.length} pts)`,
    source: "PVS Brazil (1 Hz GPS)",
    simulated: false,
    points,
  };
}

async function loadOriginalPvsTrips() {
  const folders = await discoverPvsFolders();
  const results = await Promise.all(
    folders.map(async (folder) => {
      try {
        const resp = await fetch(`data/pvs_original/${encodeURIComponent(folder)}/dataset_gps.csv`);
        if (!resp.ok) return null;
        const txt = await resp.text();
        return parseOriginalPvsCsv(txt, folder);
      } catch (_) {
        return null;
      }
    })
  );
  const trips = results.filter((t) => t && t.points.length > 0);
  return { missing: trips.length === 0, trips };
}
