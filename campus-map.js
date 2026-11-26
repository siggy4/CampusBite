// campus-map.js — Shared Interactive Strathmore Campus Pindrop Map (Leaflet.js)
// Supports:
//   - Visible map exploration on vendors.html AND inside Checkout Step 2 (campus-checkout.js)
//   - Real SVG pindrop markers for all 19 seeded zones + shaded Quiet Zone geofences
//   - Click-anywhere / draggable pindrop calling POST /api/v1/zones/validate ({lat, lng})
//   - Clear HTTP 422 Silent Reading Zone error display + offline vector fallback

(function (global) {
  function makePinSvg(fillHex, glyph = "") {
    return `
      <svg xmlns="http://www.w3.org/2000/svg" width="28" height="36" viewBox="0 0 28 36" aria-hidden="true">
        <path d="M14 1C6.82 1 1 6.82 1 14c0 9.75 13 21 13 21s13-11.25 13-21C27 6.82 21.18 1 14 1z"
              fill="${fillHex}" stroke="#ffffff" stroke-width="2"/>
        <circle cx="14" cy="13.5" r="5" fill="#ffffff"/>
        ${glyph ? `<text x="14" y="16" text-anchor="middle" font-size="8" font-weight="800" fill="${fillHex}">${glyph}</text>` : ""}
      </svg>`;
  }

  function makePinIcon(L, fillHex, glyph = "", size = [28, 36]) {
    return L.divIcon({
      className: "cb-pin-icon",
      html: makePinSvg(fillHex, glyph),
      iconSize: size,
      iconAnchor: [size[0] / 2, size[1]],
      popupAnchor: [0, -size[1] + 4],
    });
  }

  function mount(opts) {
    const {
      containerId,
      bannerId = "zone-alert",
      zones = [],
      onValid = () => {},
      onInvalid = () => {},
      getAuthHeaders = (h = {}) => h,
      height = "240px",
    } = opts;

    const host = document.getElementById(containerId);
    if (!host) return null;

    host.innerHTML = `
      <div style="display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;gap:8px;flex-wrap:wrap">
        <span style="font-size:12px;font-weight:700;color:#12295A">
          📍 Tap anywhere to drop a pin &nbsp;|&nbsp; 🟢 Hubs (Allowed) &nbsp; 🔴 Quiet Zones (Blocked · 422)
        </span>
        <div style="display:flex;gap:6px;flex-wrap:wrap">
          <button type="button" data-quick-zone="1" style="padding:4px 10px;border:1.5px solid #E5A099;border-radius:10px;background:#FDECEA;color:#9E1F14;font:inherit;font-size:11px;font-weight:700;cursor:pointer">Test Quiet Zone (STMB)</button>
          <button type="button" data-quick-zone="6" style="padding:4px 10px;border:1.5px solid #9ECAB3;border-radius:10px;background:#E3EEE8;color:#0A5A35;font:inherit;font-size:11px;font-weight:700;cursor:pointer">Test Hub (Gazebo 1)</button>
        </div>
      </div>
      <div id="${containerId}-canvas" style="height:${height};min-height:200px;width:100%;border-radius:14px;border:1.5px solid #D5DBD6;background:#E9EFEA;position:relative;z-index:1;overflow:hidden"></div>
      <div id="${bannerId}" role="alert" aria-live="polite" style="margin-top:10px;padding:10px 14px;border-radius:12px;font-size:13px;font-weight:600;line-height:1.4;display:none"></div>
    `;

    const mapCanvas = document.getElementById(`${containerId}-canvas`);
    const banner = document.getElementById(bannerId);

    function showBanner(type, text) {
      if (!banner) return;
      if (!text) {
        banner.style.display = "none";
        banner.textContent = "";
        return;
      }
      if (type === "error") {
        banner.style.background = "#FDECEA";
        banner.style.border = "1.5px solid #E5A099";
        banner.style.color = "#9E1F14";
      } else {
        banner.style.background = "#E3EEE8";
        banner.style.border = "1.5px solid #9ECAB3";
        banner.style.color = "#0A5A35";
      }
      banner.textContent = text;
      banner.style.display = "block";
    }

    let state = {
      zones: Array.isArray(zones) ? zones : [],
      map: null,
      layerGroup: null,
      dropPin: null,
    };

    async function validatePinPayload(payload, lat, lng) {
      try {
        const res = await fetch("/api/v1/zones/validate", {
          method: "POST",
          headers: getAuthHeaders({ "Content-Type": "application/json" }),
          body: JSON.stringify(payload),
        });
        const data = await res.json();

        if (state.map && typeof window.L !== "undefined" && lat != null && lng != null) {
          const L = window.L;
          const pinIcon = makePinIcon(L, res.ok && data.valid ? "#137A4B" : "#C0392B", "📍", [32, 42]);
          if (!state.dropPin) {
            state.dropPin = L.marker([lat, lng], { icon: pinIcon, draggable: true }).addTo(state.map);
            state.dropPin.on("dragend", (ev) => {
              const p = ev.target.getLatLng();
              validatePinPayload({ lat: p.lat, lng: p.lng }, p.lat, p.lng);
            });
          } else {
            state.dropPin.setLatLng([lat, lng]);
            state.dropPin.setIcon(pinIcon);
          }
          const popMsg =
            res.ok && data.valid
              ? `<strong>✅ ${data.name}</strong><br>Delivery fee: KES ${data.delivery_fee}`
              : `<strong>🚫 Delivery Blocked (HTTP ${res.status})</strong><br>${data.error || "Quiet zone"}`;
          state.dropPin.bindPopup(popMsg).openPopup();
        }

        if (res.status === 422 || !res.ok || !data.valid) {
          showBanner("error", `HTTP ${res.status}: ${data.error || "Delivery not permitted here."}`);
          onInvalid(data, res.status);
          return;
        }

        showBanner("ok", `✓ Pin approved at ${data.name} (KES ${data.delivery_fee} delivery fee).`);
        onValid(data);
      } catch (_) {
        showBanner("error", "Unable to reach backend server to validate dropped pin.");
      }
    }

    function renderZones() {
      if (!state.map || typeof window.L === "undefined") return;
      const L = window.L;
      if (!state.layerGroup) {
        state.layerGroup = L.layerGroup().addTo(state.map);
      }
      state.layerGroup.clearLayers();

      // Subtle campus bounds reference polygon (ensures visible campus geometry even if tiles lag)
      L.rectangle(
        [
          [-1.3148, 36.8112],
          [-1.3072, 36.8190],
        ],
        { color: "#12295A", weight: 1.5, dashArray: "6 6", fillColor: "#DCE4F5", fillOpacity: 0.14, interactive: false }
      ).addTo(state.layerGroup);

      state.zones.forEach((z) => {
        if (z.latitude == null || z.longitude == null) return;
        const isQuiet = z.zone_type === "reading_hub";
        const color = isQuiet ? "#C0392B" : "#137A4B";
        const radius = z.geofence_radius_m || (isQuiet ? 40 : 50);

        // Shaded geofence boundary
        const circle = L.circle([z.latitude, z.longitude], {
          radius,
          color,
          weight: 1.5,
          fillColor: color,
          fillOpacity: isQuiet ? 0.28 : 0.18,
        }).addTo(state.layerGroup);

        // Real SVG pindrop marker
        const pin = L.marker([z.latitude, z.longitude], {
          icon: makePinIcon(L, color, isQuiet ? "✕" : "✓"),
        }).addTo(state.layerGroup);

        const tip = isQuiet
          ? `🔴 ${z.name} — Silent Reading Zone (Blocked)`
          : `🟢 ${z.name} — KES ${z.delivery_fee}`;
        pin.bindTooltip(tip, { direction: "top" });
        circle.bindTooltip(tip, { sticky: true });

        const pickZone = (ev) => {
          if (ev && window.L && window.L.DomEvent) window.L.DomEvent.stopPropagation(ev);
          validatePinPayload({ zone_id: z.zone_id }, z.latitude, z.longitude);
        };
        pin.on("click", pickZone);
        circle.on("click", pickZone);
      });
    }

    function initMap() {
      if (typeof window.L === "undefined") {
        // Offline / CDN blocked fallback: clickable zone chips
        const quiet = state.zones.filter((z) => z.zone_type === "reading_hub");
        const hubs = state.zones.filter((z) => z.zone_type !== "reading_hub");
        mapCanvas.style.height = "auto";
        mapCanvas.style.padding = "12px";
        mapCanvas.innerHTML = `
          <div style="font-size:12px;font-weight:700;color:#4A5A51;margin-bottom:8px">
            Interactive Campus Grid (Leaflet CDN unavailable offline — tap any zone pin below):
          </div>
          <div style="display:flex;flex-wrap:wrap;gap:6px">
            ${quiet.map((z) => `<button type="button" data-fb-zone="${z.zone_id}" style="padding:6px 10px;border-radius:10px;border:1.5px solid #E5A099;background:#FDECEA;color:#9E1F14;font-size:12px;font-weight:700;cursor:pointer">🔴 ${z.name}</button>`).join("")}
            ${hubs.map((z) => `<button type="button" data-fb-zone="${z.zone_id}" style="padding:6px 10px;border-radius:10px;border:1.5px solid #9ECAB3;background:#E3EEE8;color:#0A5A35;font-size:12px;font-weight:700;cursor:pointer">🟢 ${z.name} (${z.delivery_fee})</button>`).join("")}
          </div>
        `;
        mapCanvas.querySelectorAll("[data-fb-zone]").forEach((btn) => {
          btn.addEventListener("click", () => {
            const zid = parseInt(btn.getAttribute("data-fb-zone"), 10);
            const z = state.zones.find((item) => item.zone_id === zid);
            if (z) validatePinPayload({ zone_id: z.zone_id }, z.latitude, z.longitude);
          });
        });
        return;
      }

      if (!state.map) {
        const L = window.L;
        state.map = L.map(mapCanvas, { zoomControl: true }).setView([-1.3102, 36.8138], 16);

        const osm = L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png", {
          maxZoom: 19,
          attribution: "&copy; OpenStreetMap",
        });
        osm.addTo(state.map);

        // Allow dropping a pin ANYWHERE on the campus map!
        state.map.on("click", (e) => {
          validatePinPayload({ lat: e.latlng.lat, lng: e.latlng.lng }, e.latlng.lat, e.latlng.lng);
        });

        if (typeof ResizeObserver !== "undefined") {
          new ResizeObserver(() => {
            if (state.map) state.map.invalidateSize();
          }).observe(mapCanvas);
        }
      }

      renderZones();
      [50, 200, 500].forEach((ms) => setTimeout(() => state.map && state.map.invalidateSize(), ms));
    }

    host.querySelectorAll("[data-quick-zone]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const zid = parseInt(btn.getAttribute("data-quick-zone"), 10);
        const z = state.zones.find((item) => item.zone_id === zid);
        const lat = z ? z.latitude : zid === 1 ? -1.3094 : -1.3092;
        const lng = z ? z.longitude : zid === 1 ? 36.8118 : 36.8136;
        if (state.map) state.map.panTo([lat, lng]);
        validatePinPayload({ zone_id: zid }, lat, lng);
      });
    });

    async function ensureZonesAndRender() {
      if (!state.zones.length) {
        try {
          const res = await fetch("/api/v1/zones");
          if (res.ok) state.zones = await res.json();
        } catch (_) {}
      }
      initMap();
    }

    ensureZonesAndRender();

    return {
      setZones(newZones) {
        state.zones = Array.isArray(newZones) ? newZones : [];
        if (state.map) renderZones();
        else initMap();
      },
      selectZone(zoneId) {
        const z = state.zones.find((item) => item.zone_id === zoneId);
        validatePinPayload({ zone_id: zoneId }, z?.latitude, z?.longitude);
      },
      refresh() {
        if (state.map) [50, 200].forEach((ms) => setTimeout(() => state.map.invalidateSize(), ms));
        else ensureZonesAndRender();
      },
      clearBanner() {
        showBanner(null, "");
      },
    };
  }

  global.CampusBiteMap = { mount };
})(window);
