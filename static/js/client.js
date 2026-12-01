/* White Lion Client Portal Logic */

const state = {
  services: window.WL_INITIAL_SERVICES || [],
  products: window.WL_INITIAL_PRODUCTS || [],
  selectedServiceId: null,
  selectedTime: null,
  activeCategory: 'Todos',
  cart: loadCartFromStorage(),
};

function loadCartFromStorage() {
  try {
    const raw = localStorage.getItem('wl_cart_v1');
    return raw ? JSON.parse(raw) : [];
  } catch {
    return [];
  }
}

function saveCartToStorage() {
  try {
    localStorage.setItem('wl_cart_v1', JSON.stringify(state.cart));
  } catch {
    // ignore storage errors
  }
}

document.addEventListener('DOMContentLoaded', () => {
  if (state.services.length > 0) {
    selectService(state.services[0].id, false);
  }
  renderCart();
});

/* -------------------------------------------------------------------------- */
/* Interactive Visual Catalog Filtering & Direct Actions                      */
/* -------------------------------------------------------------------------- */

window.setCatalogCategory = function (category) {
  state.activeCategory = category;
  document.querySelectorAll('.catalog-tab').forEach((tab) => {
    const isActive = tab.dataset.cat === category;
    tab.classList.toggle('bg-bone', isActive);
    tab.classList.toggle('text-obsidian', isActive);
    tab.classList.toggle('font-semibold', isActive);
    tab.classList.toggle('bg-slatecard', !isActive);
    tab.classList.toggle('text-silver', !isActive);
    tab.classList.toggle('border', !isActive);
    tab.classList.toggle('border-hairline', !isActive);
  });
  filterVisualCatalog();
};

window.filterVisualCatalog = function () {
  const query = (document.getElementById('catalog-search')?.value || '').trim().toLowerCase();
  let visibleCount = 0;

  document.querySelectorAll('.catalog-item').forEach((card) => {
    const matchesCat =
      state.activeCategory === 'Todos' || card.dataset.category === state.activeCategory;
    const matchesQuery = !query || (card.dataset.search || '').includes(query);
    const show = matchesCat && matchesQuery;
    card.classList.toggle('hidden', !show);
    if (show) visibleCount += 1;
  });

  document.getElementById('catalog-empty')?.classList.toggle('hidden', visibleCount > 0);
};

window.reserveStyleFromCatalog = function (serviceId) {
  selectService(serviceId, true);
  const svc = getSelectedService();
  if (svc) {
    window.showToast(`Estilo "${svc.name}" listo. Elige fecha y hora.`, 'info');
  }
};

/* -------------------------------------------------------------------------- */
/* Service Selection & Smart Slot Availability                                */
/* -------------------------------------------------------------------------- */

function getSelectedService() {
  return state.services.find((s) => Number(s.id) === Number(state.selectedServiceId)) || null;
}

window.selectService = function (serviceId, shouldScroll = false) {
  state.selectedServiceId = Number(serviceId);
  state.selectedTime = null;

  document.querySelectorAll('.service-card').forEach((card) => {
    const isMatch = Number(card.dataset.serviceId) === state.selectedServiceId;
    card.classList.toggle('wl-card-selected', isMatch);
    const label = card.querySelector('.service-select-label');
    if (label) {
      label.textContent = isMatch ? '✓ Seleccionado' : 'Seleccionar →';
      label.classList.toggle('text-white', isMatch);
    }
  });

  const svc = getSelectedService();
  if (svc) {
    document.getElementById('selected-service-summary').textContent = svc.name;
    document.getElementById('selected-service-price').textContent = window.formatCOP(svc.price_cop);
    document.getElementById('selected-service-duration').textContent = `${svc.duration_min} min`;
  }

  updateBookingTotalPreview();
  loadAvailableSlots();

  if (shouldScroll) {
    document.getElementById('reservar')?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }
};

window.loadAvailableSlots = async function () {
  const svc = getSelectedService();
  const dateInput = document.getElementById('booking-date');
  const grid = document.getElementById('slots-grid');
  const countLabel = document.getElementById('slots-count-label');
  const suggestionBox = document.getElementById('next-day-suggestion');

  if (!svc || !dateInput || !grid) return;

  const dateVal = dateInput.value;
  state.selectedTime = null;
  suggestionBox.classList.add('hidden');
  grid.innerHTML = `<div class="col-span-3 py-6 text-center text-xs text-steel">Calculando disponibilidad...</div>`;

  try {
    const res = await fetch(`/api/availability?date=${encodeURIComponent(dateVal)}&service_id=${svc.id}`);
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || 'Error al consultar horarios');
    }

    const slots = data.slots || [];
    countLabel.textContent = slots.length > 0 ? `${slots.length} disponibles` : 'Sin cupos';

    if (slots.length === 0) {
      grid.innerHTML = `
        <div class="col-span-3 py-4 px-3 rounded-xl bg-obsidian border border-hairline text-center text-xs text-steel">
          No hay horarios disponibles para esta fecha.
        </div>
      `;

      if (data.next_available && data.next_available.date) {
        const nextDate = data.next_available.date;
        const firstSlot = data.next_available.slots[0]?.label || '';
        document.getElementById('next-day-text').textContent =
          `Agenda llena para ${dateVal}. Próximo día disponible: ${nextDate} (desde ${firstSlot}).`;
        const btn = document.getElementById('next-day-btn');
        btn.onclick = () => {
          dateInput.value = nextDate;
          loadAvailableSlots();
        };
        suggestionBox.classList.remove('hidden');
      }
      return;
    }

    grid.innerHTML = '';
    slots.forEach((slot) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.dataset.start = slot.start;
      btn.className =
        'slot-btn min-h-[48px] py-2.5 px-2 rounded-xl border border-hairline bg-obsidian text-xs font-medium text-silver hover:border-bone hover:text-white transition-all';
      btn.textContent = slot.label;
      btn.onclick = () => selectSlot(slot.start, btn);
      grid.appendChild(btn);
    });
  } catch (err) {
    grid.innerHTML = `<div class="col-span-3 py-4 text-center text-xs text-red-400">${err.message}</div>`;
  }
};

function selectSlot(startHHMM, btnEl) {
  state.selectedTime = startHHMM;
  document.querySelectorAll('.slot-btn').forEach((el) => {
    el.classList.remove('bg-bone', 'text-obsidian', 'border-bone', 'font-bold');
    el.classList.add('bg-obsidian', 'text-silver', 'border-hairline');
  });
  btnEl.classList.remove('bg-obsidian', 'text-silver', 'border-hairline');
  btnEl.classList.add('bg-bone', 'text-obsidian', 'border-bone', 'font-bold');
}

function getCartSubtotal() {
  return state.cart.reduce((sum, item) => sum + item.price_cop * item.quantity, 0);
}

window.updateBookingTotalPreview = function () {
  const svc = getSelectedService();
  const attachBox = document.getElementById('booking-cart-attach');
  const includeCheckbox = document.getElementById('include-cart-checkbox');
  const cartSummary = document.getElementById('booking-cart-summary');
  const totalEl = document.getElementById('booking-total-preview');

  const cartUnits = state.cart.reduce((s, i) => s + i.quantity, 0);
  const cartTotal = getCartSubtotal();

  if (cartUnits > 0) {
    attachBox.classList.remove('hidden');
    cartSummary.textContent = `${cartUnits} producto(s) · ${window.formatCOP(cartTotal)}`;
  } else {
    attachBox.classList.add('hidden');
  }

  let total = svc ? Number(svc.price_cop) : 0;
  if (cartUnits > 0 && includeCheckbox && includeCheckbox.checked) {
    total += cartTotal;
  }
  totalEl.textContent = svc ? window.formatCOP(total) : '--';
};

/* -------------------------------------------------------------------------- */
/* Submit Appointment Booking                                                 */
/* -------------------------------------------------------------------------- */

window.submitBooking = async function (event) {
  event.preventDefault();
  const svc = getSelectedService();
  if (!svc) {
    window.showToast('Selecciona un servicio primero.', 'error');
    return;
  }
  if (!state.selectedTime) {
    window.showToast('Elige un horario disponible para tu cita.', 'error');
    return;
  }

  const name = document.getElementById('booking-name').value.trim();
  const phone = document.getElementById('booking-phone').value.trim();
  const notes = document.getElementById('booking-notes').value.trim();
  const dateVal = document.getElementById('booking-date').value;
  const includeCart =
    state.cart.length > 0 && document.getElementById('include-cart-checkbox')?.checked;

  const payload = {
    customer_name: name,
    customer_phone: phone,
    service_id: svc.id,
    date: dateVal,
    start_time: state.selectedTime,
    notes,
    cart_items: includeCart
      ? state.cart.map((item) => ({ product_id: item.id, quantity: item.quantity }))
      : [],
  };

  const submitBtn = document.getElementById('booking-submit-btn');
  submitBtn.disabled = true;
  submitBtn.textContent = 'Generando turno...';

  try {
    const res = await fetch('/api/appointments', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || 'No pudimos completar tu reserva.');
    }

    if (includeCart) {
      state.cart = [];
      saveCartToStorage();
      renderCart();
      await refreshCatalogStock();
    }

    document.getElementById('booking-notes').value = '';
    loadAvailableSlots();
    showReceiptModal(data);
    window.showToast(`Turno ${data.appointment.code} agendado con éxito.`, 'success');
  } catch (err) {
    window.showToast(err.message, 'error');
  } finally {
    submitBtn.disabled = false;
    submitBtn.textContent = 'Confirmar Reserva y Generar Código';
  }
};

/* -------------------------------------------------------------------------- */
/* Shopping Cart                                                              */
/* -------------------------------------------------------------------------- */

window.addToCart = function (productId, openDrawerAfter = false) {
  const product = state.products.find((p) => Number(p.id) === Number(productId));
  if (!product || product.stock <= 0) {
    window.showToast('Producto agotado en este momento.', 'error');
    return;
  }

  const existing = state.cart.find((item) => Number(item.id) === Number(productId));
  if (existing) {
    if (existing.quantity >= product.stock) {
      window.showToast(`Stock máximo disponible: ${product.stock} unidades.`, 'error');
      return;
    }
    existing.quantity += 1;
  } else {
    state.cart.push({
      id: product.id,
      name: product.name,
      price_cop: Number(product.price_cop),
      quantity: 1,
      image_url: product.image_url,
    });
  }

  saveCartToStorage();
  renderCart();
  window.showToast(`${product.name} agregado al pedido.`, 'success');
  if (openDrawerAfter) {
    toggleCartDrawer(true);
  }
};

window.updateCartQty = function (productId, delta) {
  const idx = state.cart.findIndex((i) => Number(i.id) === Number(productId));
  if (idx === -1) return;

  const product = state.products.find((p) => Number(p.id) === Number(productId));
  const maxStock = product ? Number(product.stock) : 50;
  const nextQty = state.cart[idx].quantity + delta;

  if (nextQty <= 0) {
    state.cart.splice(idx, 1);
  } else if (nextQty > maxStock) {
    window.showToast(`Solo hay ${maxStock} unidades disponibles.`, 'error');
    return;
  } else {
    state.cart[idx].quantity = nextQty;
  }

  saveCartToStorage();
  renderCart();
};

function renderCart() {
  const totalUnits = state.cart.reduce((sum, i) => sum + i.quantity, 0);
  const totalCop = getCartSubtotal();

  const headerBadge = document.getElementById('cart-badge-header');
  const mobileBadge = document.getElementById('cart-badge-mobile');
  if (headerBadge) headerBadge.textContent = totalUnits;
  if (mobileBadge) mobileBadge.textContent = totalUnits;

  const list = document.getElementById('cart-items-list');
  const footer = document.getElementById('cart-footer');
  const totalDisplay = document.getElementById('cart-total-display');

  if (list && footer) {
    if (state.cart.length === 0) {
      list.innerHTML = `
        <div class="text-center py-14 space-y-2">
          <p class="text-silver text-sm font-medium">Tu pedido está vacío</p>
          <p class="text-xs text-steel">Explora geles, ceras, pomadas y gorras White Lion.</p>
        </div>
      `;
      footer.classList.add('hidden');
    } else {
      footer.classList.remove('hidden');
      list.innerHTML = state.cart
        .map(
          (item) => `
          <div class="p-3.5 rounded-xl bg-slatecard border border-hairline flex items-center justify-between gap-3">
            <div class="min-w-0">
              <p class="text-sm font-semibold text-white truncate">${item.name}</p>
              <p class="text-xs text-steel mt-0.5">${window.formatCOP(item.price_cop)} c/u</p>
            </div>
            <div class="flex items-center gap-2 shrink-0">
              <button type="button" onclick="updateCartQty(${item.id}, -1)" class="w-7 h-7 rounded-lg bg-obsidian border border-hairline text-bone hover:border-white">-</button>
              <span class="w-6 text-center text-xs font-bold text-white">${item.quantity}</span>
              <button type="button" onclick="updateCartQty(${item.id}, 1)" class="w-7 h-7 rounded-lg bg-obsidian border border-hairline text-bone hover:border-white">+</button>
            </div>
          </div>
        `
        )
        .join('');
    }
  }

  if (totalDisplay) {
    totalDisplay.textContent = window.formatCOP(totalCop);
  }
  updateBookingTotalPreview();
}

window.toggleCartDrawer = function (show) {
  const drawer = document.getElementById('cart-drawer');
  if (!drawer) return;
  drawer.classList.toggle('hidden', !show);
};

window.attachCartToBooking = function () {
  toggleCartDrawer(false);
  const checkbox = document.getElementById('include-cart-checkbox');
  if (checkbox) checkbox.checked = true;
  updateBookingTotalPreview();
  document.getElementById('reservar')?.scrollIntoView({ behavior: 'smooth' });
  window.showToast('Tu pedido se incluirá en la reserva.', 'info');
};

window.submitProductOrder = async function (event) {
  event.preventDefault();
  if (state.cart.length === 0) return;

  const payload = {
    customer_name: document.getElementById('order-name').value.trim(),
    customer_phone: document.getElementById('order-phone').value.trim(),
    delivery_type: document.getElementById('order-delivery').value,
    notes: document.getElementById('order-notes').value.trim(),
    cart_items: state.cart.map((item) => ({ product_id: item.id, quantity: item.quantity })),
  };

  const btn = document.getElementById('order-submit-btn');
  btn.disabled = true;
  btn.textContent = 'Procesando pedido...';

  try {
    const res = await fetch('/api/orders', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || 'Error al crear el pedido.');
    }

    state.cart = [];
    saveCartToStorage();
    renderCart();
    toggleCartDrawer(false);
    await refreshCatalogStock();
    showReceiptModal(data);
    window.showToast(`Pedido ${data.order.code} registrado.`, 'success');
  } catch (err) {
    window.showToast(err.message, 'error');
  } finally {
    btn.disabled = false;
    btn.textContent = 'Finalizar Pedido y Enviar por WhatsApp';
  }
};

async function refreshCatalogStock() {
  try {
    const res = await fetch('/api/catalog');
    if (!res.ok) return;
    const data = await res.json();
    state.products = data.products || state.products;
    state.products.forEach((p) => {
      const card = document.querySelector(`.product-card[data-product-id="${p.id}"]`);
      if (!card) return;
      const badge = card.querySelector('.top-3.right-3 span');
      const btn = card.querySelector('button[onclick*="addToCart"]');
      if (badge) {
        if (p.stock > 5) {
          badge.className = 'px-2.5 py-1 rounded-full text-[10px] font-medium bg-emerald-950/95 border border-emerald-700/50 text-emerald-300';
          badge.textContent = `Stock: ${p.stock}`;
        } else if (p.stock > 0) {
          badge.className = 'px-2.5 py-1 rounded-full text-[10px] font-medium bg-amber-950/95 border border-amber-700/50 text-amber-300';
          badge.textContent = `Últimas ${p.stock}`;
        } else {
          badge.className = 'px-2.5 py-1 rounded-full text-[10px] font-medium bg-red-950/95 border border-red-700/50 text-red-300';
          badge.textContent = 'Agotado';
        }
      }
      if (btn) {
        btn.disabled = p.stock <= 0;
      }
    });
  } catch {
    // non-fatal
  }
}

/* -------------------------------------------------------------------------- */
/* Visual Receipt Modal & Code Lookup                                         */
/* -------------------------------------------------------------------------- */

function showReceiptModal(data) {
  const modal = document.getElementById('receipt-modal');
  const codeEl = document.getElementById('receipt-code');
  const bodyEl = document.getElementById('receipt-body');
  const waBtn = document.getElementById('receipt-whatsapp-btn');

  waBtn.href = data.whatsapp_url || '#';

  if (data.type === 'appointment') {
    const appt = data.appointment;
    const order = data.order;
    codeEl.textContent = appt.code;

    let orderHtml = '';
    if (order && order.items?.length) {
      orderHtml = `
        <div class="wl-ticket-divider pt-3 space-y-1.5">
          <p class="text-[11px] uppercase tracking-wider text-steel">Productos incluidos (${order.code})</p>
          ${order.items
            .map(
              (i) =>
                `<div class="flex justify-between text-xs text-silver"><span>${i.name} × ${i.quantity}</span><span class="text-bone">${window.formatCOP(i.subtotal_cop)}</span></div>`
            )
            .join('')}
        </div>
      `;
    }

    bodyEl.innerHTML = `
      <div class="space-y-2.5">
        <div class="flex justify-between"><span class="text-steel">Cliente</span><span class="font-semibold text-white">${appt.customer_name}</span></div>
        <div class="flex justify-between"><span class="text-steel">Servicio</span><span class="font-semibold text-white text-right">${appt.service_name}</span></div>
        <div class="flex justify-between"><span class="text-steel">Fecha</span><span class="text-bone">${appt.date}</span></div>
        <div class="flex justify-between"><span class="text-steel">Hora</span><span class="text-bone font-semibold">${appt.start_time_label || appt.start_time} (${appt.duration_min} min)</span></div>
        <div class="flex justify-between"><span class="text-steel">Estado</span><span class="px-2 py-0.5 rounded bg-obsidian border border-hairline text-xs text-bone">${appt.status}</span></div>
      </div>
      ${orderHtml}
      <div class="wl-ticket-divider pt-3 flex items-center justify-between">
        <span class="text-silver font-medium">Total a Pagar</span>
        <span class="font-display text-xl font-bold text-white">${data.total_formatted}</span>
      </div>
      <p class="text-[11px] text-center text-steel pt-1">
        Presiona el botón verde para confirmar tu turno por WhatsApp sin costo.
      </p>
    `;
  } else {
    const order = data.order;
    codeEl.textContent = order.code;
    bodyEl.innerHTML = `
      <div class="space-y-2.5">
        <div class="flex justify-between"><span class="text-steel">Cliente</span><span class="font-semibold text-white">${order.customer_name}</span></div>
        <div class="flex justify-between"><span class="text-steel">Entrega</span><span class="text-bone">${order.delivery_type}</span></div>
        <div class="flex justify-between"><span class="text-steel">Estado</span><span class="px-2 py-0.5 rounded bg-obsidian border border-hairline text-xs text-bone">${order.status}</span></div>
      </div>
      <div class="wl-ticket-divider pt-3 space-y-1.5">
        <p class="text-[11px] uppercase tracking-wider text-steel">Detalle de Productos</p>
        ${order.items
          .map(
            (i) =>
              `<div class="flex justify-between text-xs text-silver"><span>${i.name} × ${i.quantity}</span><span class="text-bone">${window.formatCOP(i.subtotal_cop)}</span></div>`
          )
          .join('')}
      </div>
      <div class="wl-ticket-divider pt-3 flex items-center justify-between">
        <span class="text-silver font-medium">Total a Pagar</span>
        <span class="font-display text-xl font-bold text-white">${data.total_formatted}</span>
      </div>
      <p class="text-[11px] text-center text-steel pt-1">
        Confirma tu pedido por WhatsApp para coordinar entrega o retiro.
      </p>
    `;
  }

  modal.classList.remove('hidden');
  modal.classList.add('flex');
}

window.closeReceiptModal = function () {
  const modal = document.getElementById('receipt-modal');
  modal.classList.add('hidden');
  modal.classList.remove('flex');
};

window.openLookupModal = function () {
  const modal = document.getElementById('lookup-modal');
  modal.classList.remove('hidden');
  modal.classList.add('flex');
  document.getElementById('lookup-code-input')?.focus();
};

window.closeLookupModal = function () {
  const modal = document.getElementById('lookup-modal');
  modal.classList.add('hidden');
  modal.classList.remove('flex');
};

window.submitCodeLookup = async function (event) {
  event.preventDefault();
  const code = document.getElementById('lookup-code-input').value.trim();
  if (!code) return;

  try {
    const res = await fetch(`/api/lookup/${encodeURIComponent(code)}`);
    const data = await res.json();
    if (!res.ok) {
      throw new Error(data.detail || 'Código no encontrado.');
    }
    closeLookupModal();
    showReceiptModal(data);
  } catch (err) {
    window.showToast(err.message, 'error');
  }
};
