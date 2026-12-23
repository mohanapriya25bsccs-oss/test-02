/* BirdBuddy map.js - Leaflet + OpenStreetMap hotspot map with privacy-safe geolocation */
(function () {
  "use strict";

  const mapEl = document.getElementById("hotspot-map");
  const dataEl = document.getElementById("hotspotsData");
  const geoStatus = document.getElementById("geoStatus");
  const locateBtn = document.getElementById("locateBtn");

  if (!mapEl || typeof L === "undefined") {
    if (mapEl) {
      mapEl.innerHTML = '<div class="empty-state"><p class="text-muted mb-0">Map library could not be loaded (offline?). Hotspot details are listed below.</p></div>';
    }
    return;
  }

  let hotspots = [];
  try {
    hotspots = JSON.parse(dataEl ? dataEl.textContent : "[]");
  } catch (_err) {
    hotspots = [];
  }

  const map = L.map(mapEl, { scrollWheelZoom: false, zoomControl: true }).setView([22, 78], 4);

  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors',
    maxZoom: 18,
  }).addTo(map);

  const markers = [];
  const customIcon = L.divIcon({
    className: "birdbuddy-map-pin",
    html: '<span style="display:grid;place-items:center;width:32px;height:32px;border-radius:50% 50% 50% 0;transform:rotate(-45deg);background:#1b4332;color:#fff;border:2px solid #fcfaf6;box-shadow:0 3px 10px rgba(15,41,30,.32);"><i class="fa-solid fa-dove" style="transform:rotate(45deg);font-size:13px;"></i></span>',
    iconSize: [32, 32],
    iconAnchor: [16, 32],
    popupAnchor: [0, -28],
  });

  const bounds = [];
  hotspots.forEach((spot) => {
    const lat = Number(spot.lat);
    const lng = Number(spot.lng);
    if (!Number.isFinite(lat) || !Number.isFinite(lng)) return;
    const marker = L.marker([lat, lng], { icon: customIcon, title: spot.name }).addTo(map);
    marker.bindPopup(
      '<div style="min-width:210px;">' +
        '<strong style="color:#0f291e;font-size:0.96rem;">' + escapeHtml(spot.name) + "</strong>" +
        '<div style="font-size:0.8rem;color:#526158;margin-bottom:0.35rem;">' + escapeHtml(spot.region) + ", " + escapeHtml(spot.country) + "</div>" +
        '<div style="font-size:0.8rem;color:#1b4332;"><strong>' + escapeHtml(spot.habitat_type) + "</strong> &middot; Best: " + escapeHtml(spot.best_seasons) + "</div>" +
        '<div style="font-size:0.8rem;color:#526158;margin-top:0.25rem;">Notable: ' + escapeHtml(spot.notable_species) + "</div>" +
        '<div style="font-size:0.75rem;color:#6f7e75;margin-top:0.3rem;">Approx. ' + lat.toFixed(2) + ", " + lng.toFixed(2) + " (public reserve)</div>" +
        '<a href="' + escapeHtml(spot.log_url) + '" class="btn btn-sm btn-primary" style="margin-top:0.6rem;">Log Sighting</a>' +
      "</div>"
    );
    marker.on("click", () => highlightListItem(spot.id));
    markers.push(marker);
    bounds.push([lat, lng]);
  });

  if (bounds.length) map.fitBounds(bounds, { padding: [36, 36], maxZoom: 6 });

  function highlightListItem(id) {
    document.querySelectorAll(".hotspot-item").forEach((el) => {
      el.style.outline = el.dataset.hotspotId === String(id) ? "2px solid #2d6a4f" : "";
    });
  }

  document.querySelectorAll(".hotspot-item").forEach((el) => {
    const focusMarker = () => {
      const lat = Number(el.dataset.lat);
      const lng = Number(el.dataset.lng);
      if (Number.isFinite(lat) && Number.isFinite(lng)) {
        map.setView([lat, lng], 8, { animate: true });
        highlightListItem(el.dataset.hotspotId);
      }
    };
    el.addEventListener("click", (e) => {
      if (e.target.closest("a")) return;
      focusMarker();
    });
    el.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); focusMarker(); }
    });
  });

  function escapeHtml(value) {
    return String(value ?? "").replace(/[&<>"']/g, (c) => ({
      "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
    })[c]);
  }

  function showGeo(msg, isError) {
    if (!geoStatus) return;
    geoStatus.style.display = "flex";
    geoStatus.className = "alert " + (isError ? "alert-error" : "alert-info") + " mb-2";
    geoStatus.innerHTML = '<i class="fa-solid ' + (isError ? "fa-triangle-exclamation" : "fa-shield-halved") + '" aria-hidden="true"></i><span>' + escapeHtml(msg) + "</span>";
  }

  locateBtn?.addEventListener("click", () => {
    if (!navigator.geolocation) {
      showGeo("Your browser does not support device location. You can still browse all public reserves on this map.", true);
      return;
    }
    showGeo("BirdBuddy needs your permission to use an approximate device location. Nothing is sent or stored; coordinates are rounded to ~1 km.", false);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        // Round to ~1 km precision and never persist, transmit, or display exact coordinates.
        const approxLat = Math.round(pos.coords.latitude * 100) / 100;
        const approxLng = Math.round(pos.coords.longitude * 100) / 100;
        L.circle([approxLat, approxLng], {
          radius: 1000,
          color: "#2d6a4f",
          weight: 1,
          fillColor: "#74c69d",
          fillOpacity: 0.25,
        }).addTo(map).bindPopup("Approximate area only (~1 km radius). Your exact location is never stored.");
        map.setView([approxLat, approxLng], 7);
        showGeo("Map centered near your approximate area (~1 km precision). Your exact location was not sent or saved.", false);
      },
      (err) => {
        const reason = err && err.code === 1 ? "Location permission was declined." : "Device location could not be determined.";
        showGeo(reason + " The public birdwatching reserves remain fully available.", true);
      },
      { enableHighAccuracy: false, timeout: 10000, maximumAge: 600000 }
    );
  });
})();
