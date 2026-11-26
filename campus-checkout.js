// campus-checkout.js — Shared CampusBite checkout, Leaflet pindrop map & live API integration
// Zero build chain (vanilla JS + Leaflet CDN + campus-map.js). Consumed by vendor-*.html pages.

(function () {
  const scriptTag = document.currentScript;
  const VENDOR_ID = parseInt(scriptTag?.dataset.vendorId || "1", 10);
  const VENDOR_NAME = scriptTag?.dataset.vendorName || "Vendor";

  const EMOJI_MAP = {
    wraps: "🌯",
    mains: "🍲",
    snacks: "🥟",
    drinks: "🧃",
    burgers: "🍔",
    salads: "🥗",
    vegan: "🌿",
    vegetarian: "🥗",
    grills: "🍖",
  };

  let MENU = [];
  let SLOTS = [];
  let ALL_ZONES = [];
  let cart = {};
  let fulfillment = "pickup";
  let selectedSlotId = null;
  let selectedSlotLabel = null;
  let selectedZoneId = null;
  let deliveryFee = 0;
  let activeCat = "all";
  let currentStep = 1;
  let mapController = null;

  function getAuthHeaders(extra = {}) {
    const headers = { ...extra };
    try {
      const u = JSON.parse(sessionStorage.getItem("campusbiteUser") || "null");
      if (u && u.user_id) headers["X-User-Id"] = String(u.user_id);
    } catch (_) {}
    return headers;
  }

  function ensureMapHost() {
    const zoneSec = document.querySelector("#step2-delivery .zone-sec");
    if (!zoneSec) return null;
    let host = document.getElementById("checkout-campus-map");
    if (!host) {
      host = document.createElement("div");
      host.id = "checkout-campus-map";
      host.style.cssText = "margin-bottom:12px;";
      zoneSec.insertBefore(host, zoneSec.firstChild);
    }
    return host;
  }

  function initDeliveryMap() {
    const host = ensureMapHost();
    if (!host) return;

    if (!mapController && window.CampusBiteMap) {
      mapController = window.CampusBiteMap.mount({
        containerId: "checkout-campus-map",
        bannerId: "zone-alert",
        zones: ALL_ZONES,
        getAuthHeaders,
        height: "220px",
        onValid(data) {
          selectedZoneId = data.zone_id;
          deliveryFee = data.delivery_fee;
          const sel = document.getElementById("zone-sel");
          const feeNote = document.getElementById("fee-note");
          const nextBtn = document.getElementById("s2d-next");
          if (sel) sel.value = String(data.zone_id);
          if (feeNote) feeNote.textContent = `${data.name} selected · KES ${deliveryFee} delivery fee`;
          if (nextBtn) nextBtn.disabled = false;
        },
        onInvalid() {
          selectedZoneId = null;
          deliveryFee = 0;
          const sel = document.getElementById("zone-sel");
          const feeNote = document.getElementById("fee-note");
          const nextBtn = document.getElementById("s2d-next");
          if (sel) sel.value = "";
          if (feeNote) feeNote.textContent = "";
          if (nextBtn) nextBtn.disabled = true;
        },
      });
    } else if (mapController) {
      if (ALL_ZONES.length) mapController.setZones(ALL_ZONES);
      mapController.refresh();
    }
  }

  async function loadBackendData() {
    try {
      const [menuRes, slotsRes, zonesRes] = await Promise.all([
        fetch(`/api/v1/vendors/${VENDOR_ID}/menu`),
        fetch(`/api/v1/slots?vendor_id=${VENDOR_ID}`),
        fetch("/api/v1/zones"),
      ]);

      if (menuRes.ok) {
        const dbMenu = await menuRes.json();
        if (Array.isArray(dbMenu) && dbMenu.length) {
          MENU = dbMenu.map((m) => {
            const catLow = (m.category || "mains").toLowerCase();
            return {
              id: m.id,
              name: m.name,
              desc: m.description || "",
              price: m.price,
              cat: catLow,
              emoji: EMOJI_MAP[catLow] || "🍽️",
              stock: m.is_available ? 10 : 0,
              vegan: catLow === "vegan",
              veg: catLow === "vegetarian" || catLow === "vegan",
              lf: catLow === "vegan",
            };
          });
          rebuildCategoryChips();
        }
      }

      if (slotsRes.ok) {
        const dbSlots = await slotsRes.json();
        if (Array.isArray(dbSlots)) SLOTS = dbSlots;
      }

      if (zonesRes.ok) {
        ALL_ZONES = await zonesRes.json();
        populateZoneDropdown();
        if (mapController) mapController.setZones(ALL_ZONES);
      }
    } catch (err) {
      console.warn("Failed loading live backend data:", err);
    }
    renderMenu();
    updateCart();
  }

  function rebuildCategoryChips() {
    const catsEl = document.getElementById("cats");
    if (!catsEl) return;
    const uniqueCats = [...new Set(MENU.map((m) => m.cat))];
    catsEl.innerHTML =
      `<button class="cat active" data-cat="all">All</button>` +
      uniqueCats
        .map((c) => {
          const title = c.charAt(0).toUpperCase() + c.slice(1);
          return `<button class="cat" data-cat="${c}">${EMOJI_MAP[c] || ""} ${title}</button>`;
        })
        .join("");
  }

  function populateZoneDropdown() {
    const sel = document.getElementById("zone-sel");
    if (!sel || !ALL_ZONES.length) return;
    const internalHubs = ALL_ZONES.filter((z) => !z.is_reading_hub && z.delivery_fee < 100);
    const hostelHubs = ALL_ZONES.filter((z) => !z.is_reading_hub && z.delivery_fee >= 100);

    sel.innerHTML =
      `<option value="">— Select drop-off hub (or drop pin on map above) —</option>` +
      `<optgroup label="Campus Hubs (KES 50)">` +
      internalHubs
        .map((z) => `<option value="${z.zone_id}" data-fee="${z.delivery_fee}">${z.name} (KES ${z.delivery_fee})</option>`)
        .join("") +
      `</optgroup>` +
      `<optgroup label="Hostels (KES 100+)">` +
      hostelHubs
        .map((z) => `<option value="${z.zone_id}" data-fee="${z.delivery_fee}">${z.name} (KES ${z.delivery_fee})</option>`)
        .join("") +
      `</optgroup>`;
  }

  function renderMenu() {
    const items = MENU.filter((i) => activeCat === "all" || i.cat === activeCat);
    const labelEl = document.getElementById("sec-label");
    if (labelEl) {
      const activeBtn = document.querySelector(`.cat[data-cat="${activeCat}"]`);
      labelEl.textContent = activeCat === "all" ? "Full Menu" : activeBtn ? activeBtn.textContent.trim() : "Menu";
    }
    const grid = document.getElementById("menu-grid");
    if (!grid) return;
    if (!items.length) {
      grid.innerHTML = `<p style="color:#4A5A51;font-size:14px">No items available in this category.</p>`;
      return;
    }
    grid.innerHTML = items
      .map((i) => {
        const inCart = cart[i.id];
        return `<div class="item${i.stock === 0 ? " out" : ""}">
          <div class="item-emoji" style="background:#E9EFEA">${i.emoji}</div>
          <div class="item-body"><h3>${i.name}</h3><p>${i.desc}</p>
            <div class="item-tags">
              ${i.vegan ? '<span class="tag vegan">Vegan</span>' : i.veg ? '<span class="tag veg">Veg</span>' : ""}
              ${i.stock === 0 ? '<span class="tag out">Sold out</span>' : ""}
            </div>
          </div>
          <div class="item-right"><span class="price">KES ${i.price}</span>
            ${
              inCart
                ? `<div class="qty-ctrl"><button onclick="chg(${i.id},-1)">−</button><span>${inCart.qty}</span><button onclick="chg(${i.id},1)">+</button></div>`
                : `<button class="add-btn" onclick="add(${i.id})" ${i.stock === 0 ? "disabled" : ""}>Add</button>`
            }
          </div>
        </div>`;
      })
      .join("");
  }

  function renderSlots() {
    const grid = document.getElementById("slot-grid");
    if (!grid) return;
    if (!SLOTS.length) {
      grid.innerHTML = `<p style="font-size:13px;color:#4A5A51">No pickup slots available.</p>`;
      return;
    }
    grid.innerHTML = SLOTS.slice(0, 12)
      .map((s) => {
        const t = (s.slot_time || "").slice(11, 16) || `Slot #${s.slot_id}`;
        const active = selectedSlotId === s.slot_id ? " active" : "";
        return `<button class="slot${active}" onclick="pickSlot(${s.slot_id}, '${t}')" ${
          s.is_full ? "disabled title='Slot full (HTTP 409)'" : ""
        }>${t}${s.is_full ? " ✕ Full" : ""}</button>`;
      })
      .join("");
  }

  function renderReview() {
    const items = Object.values(cart);
    const sub = items.reduce((s, i) => s + i.price * i.qty, 0);
    const total = sub + (fulfillment === "delivery" ? deliveryFee : 0);
    document.getElementById("modal-items").innerHTML = items
      .map(
        (i) =>
          `<div class="modal-item"><span class="mi-name">${i.name}</span><div class="mi-qty"><button onclick="chg(${i.id},-1)">−</button><span>${i.qty}</span><button onclick="chg(${i.id},1)">+</button></div><span class="mi-price">KES ${
            i.price * i.qty
          }</span></div>`
      )
      .join("");
    document.getElementById("subtotal").textContent = `KES ${sub.toLocaleString()}`;
    const delRow = document.getElementById("del-row");
    if (delRow) delRow.style.display = fulfillment === "delivery" ? "" : "none";
    const delFeeEl = document.getElementById("del-fee");
    if (delFeeEl) delFeeEl.textContent = `KES ${deliveryFee}`;
    document.getElementById("total").textContent = `KES ${total.toLocaleString()}`;
  }

  function updateCart() {
    const items = Object.values(cart);
    const count = items.reduce((s, i) => s + i.qty, 0);
    const sub = items.reduce((s, i) => s + i.price * i.qty, 0);
    const summary = `${count} item${count !== 1 ? "s" : ""} · KES ${sub.toLocaleString()}`;
    const obSum = document.getElementById("ob-summary");
    const mobSum = document.getElementById("mob-summary");
    if (obSum) obSum.textContent = summary;
    if (mobSum) mobSum.textContent = summary;
    const badge = document.getElementById("cart-badge");
    if (badge) {
      badge.textContent = count;
      badge.style.display = count ? "grid" : "none";
    }
    const obBtn = document.getElementById("ob-btn");
    if (obBtn) obBtn.disabled = !count;
    const mobBar = document.getElementById("mob-bar");
    if (mobBar) mobBar.classList.toggle("visible", count > 0);
    renderMenu();
  }

  window.goStep = function (n) {
    currentStep = n;
    document.querySelectorAll(".step").forEach((s) => s.classList.remove("active"));
    if (n === 1) document.getElementById("step1").classList.add("active");
    else if (n === 2) {
      document.getElementById(fulfillment === "pickup" ? "step2-pickup" : "step2-delivery").classList.add("active");
      if (fulfillment === "pickup") renderSlots();
      else initDeliveryMap();
    } else if (n === 3) {
      document.getElementById("step3").classList.add("active");
      renderReview();
    }
    ["d1", "d2", "d3"].forEach((id, i) => {
      const el = document.getElementById(id);
      if (el) el.className = i + 1 < n ? "done" : i + 1 === n ? "active" : "";
    });
  };

  window.add = function (id) {
    const i = MENU.find((x) => x.id === id);
    if (!i || i.stock === 0) return;
    cart[id] ? cart[id].qty++ : (cart[id] = { ...i, qty: 1 });
    updateCart();
  };

  window.chg = function (id, d) {
    if (!cart[id]) return;
    cart[id].qty += d;
    if (cart[id].qty <= 0) delete cart[id];
    updateCart();
    if (currentStep === 3) renderReview();
  };

  window.setF = function (t) {
    fulfillment = t;
    document.getElementById("btn-pickup").classList.toggle("active", t === "pickup");
    document.getElementById("btn-delivery").classList.toggle("active", t === "delivery");
    if (t === "pickup") {
      selectedZoneId = null;
      deliveryFee = 0;
    }
  };

  window.pickSlot = function (slotId, label) {
    selectedSlotId = slotId;
    selectedSlotLabel = label;
    renderSlots();
    const btn = document.getElementById("s2p-next");
    if (btn) btn.disabled = false;
  };

  window.pickLoc = function () {};

  window.updateFee = function () {
    const sel = document.getElementById("zone-sel");
    const val = parseInt(sel.value, 10);
    if (!val) {
      selectedZoneId = null;
      deliveryFee = 0;
      document.getElementById("fee-note").textContent = "";
      document.getElementById("s2d-next").disabled = true;
      if (mapController) mapController.clearBanner();
      return;
    }
    if (mapController) mapController.selectZone(val);
  };

  window.openModal = function () {
    document.getElementById("overlay").classList.add("open");
    window.goStep(1);
  };

  window.closeOutside = function (e) {
    if (e.target === document.getElementById("overlay")) {
      document.getElementById("overlay").classList.remove("open");
    }
  };

  window.checkout = async function () {
    const items = Object.values(cart).map((i) => ({ item_id: i.id, quantity: i.qty }));
    if (!items.length) return;

    const payload = {
      vendor_id: VENDOR_ID,
      items,
      slot_id: fulfillment === "pickup" ? selectedSlotId : null,
      drop_zone_id: fulfillment === "delivery" ? selectedZoneId : null,
    };

    try {
      const res = await fetch("/api/v1/orders", {
        method: "POST",
        credentials: "same-origin",
        headers: getAuthHeaders({ "Content-Type": "application/json" }),
        body: JSON.stringify(payload),
      });
      const data = await res.json();
      if (!res.ok) {
        alert(`❌ HTTP ${res.status}: ${data.error || "Order failed"}`);
        return;
      }

      sessionStorage.setItem(
        "lastOrder",
        JSON.stringify({
          order_id: data.order_id,
          vendor: VENDOR_NAME,
          total: data.total_amount_kes,
          fulfillment,
          slot: selectedSlotLabel,
          handoverCode: data.handover_code,
          status: "Confirmed",
        })
      );

      alert(
        `✅ Order #${data.order_id} placed!\nTotal: KES ${data.total_amount_kes}\nHandover PIN: ${data.handover_code}\n\nRedirecting to live tracking...`
      );
      cart = {};
      selectedSlotId = null;
      selectedZoneId = null;
      deliveryFee = 0;
      document.getElementById("overlay").classList.remove("open");
      updateCart();
      window.location.href = "orders.html";
    } catch (_) {
      alert("Network error connecting to backend API.");
    }
  };

  const catsEl = document.getElementById("cats");
  if (catsEl) {
    catsEl.addEventListener("click", (e) => {
      const c = e.target.closest(".cat");
      if (!c) return;
      activeCat = c.dataset.cat;
      document.querySelectorAll(".cat").forEach((x) => x.classList.remove("active"));
      c.classList.add("active");
      renderMenu();
    });
  }

  loadBackendData();
})();
