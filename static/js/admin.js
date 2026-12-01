/* White Lion Admin / Barber Panel Logic (Kanban + Media Manager) */

const adminState = {
  overview: null,
  activeTab: 'agenda',
  mobileKanbanCol: 'all',
};

window.setMobileKanbanCol = function (col) {
  adminState.mobileKanbanCol = col;
  document.querySelectorAll('.kanban-mobile-tab').forEach((btn) => {
    const isActive = btn.dataset.kcol === col;
    btn.classList.toggle('bg-bone', isActive);
    btn.classList.toggle('text-obsidian', isActive);
    btn.classList.toggle('font-bold', isActive);
    btn.classList.toggle('bg-slatecard', !isActive);
    btn.classList.toggle('border', !isActive);
    btn.classList.toggle('border-hairline', !isActive);
  });

  ['pending', 'chair', 'done'].forEach((key) => {
    const wrap = document.getElementById(`kanban-wrap-${key}`);
    if (!wrap) return;
    if (col === 'all' || col === key) {
      wrap.classList.remove('hidden', 'md:block');
    } else {
      wrap.classList.add('hidden', 'md:block');
    }
  });
};

function escapeHtml(str) {
  return String(str ?? '')
    .replace(/&/g, '&amp;')
    .replace(/</g, '&lt;')
    .replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;')
    .replace(/'/g, '&#39;');
}

document.addEventListener('DOMContentLoaded', () => {
  loadAdminOverview();
});

window.switchAdminTab = function (tabName) {
  adminState.activeTab = tabName;
  document.querySelectorAll('.admin-tab-panel').forEach((panel) => {
    panel.classList.toggle('hidden', panel.id !== `tab-${tabName}`);
  });
  document.querySelectorAll('.admin-nav-btn').forEach((btn) => {
    const isActive = btn.dataset.tab === tabName;
    btn.classList.toggle('bg-bone', isActive);
    btn.classList.toggle('text-obsidian', isActive);
    btn.classList.toggle('font-semibold', isActive);
    btn.classList.toggle('text-silver', !isActive);
  });
};

window.loadAdminOverview = async function () {
  const dateVal = document.getElementById('admin-date-filter')?.value || '';
  try {
    const res = await fetch(`/api/admin/overview?date=${encodeURIComponent(dateVal)}`);
    if (res.status === 401) {
      window.location.href = '/admin/login';
      return;
    }
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Error al cargar datos');

    adminState.overview = data;
    renderSummary(data);
    renderKanbanBoard(data.appointments, data.date);
    renderBlockedSlots(data.blocked_slots);
    renderOrders(data.orders);
    renderServices(data.services);
    renderProducts(data.products);
    renderMediaGallery(data);
    populateSettingsForm(data.settings);
    updateLogoPreviews(data.settings.logo_image);
  } catch (err) {
    window.showToast(err.message, 'error');
  }
};

function updateLogoPreviews(logoUrl) {
  if (!logoUrl) return;
  const s = document.getElementById('sidebar-logo-preview');
  const m = document.getElementById('mobile-logo-preview');
  if (s) s.src = logoUrl;
  if (m) m.src = logoUrl;
}

function renderSummary(data) {
  const s = data.summary;
  document.getElementById('kpi-total-revenue').textContent = window.formatCOP(s.total_revenue_cop);
  document.getElementById('kpi-revenue-split').textContent =
    `Serv: ${window.formatCOP(s.services_revenue_cop)} · Prod: ${window.formatCOP(s.products_revenue_cop)}`;
  document.getElementById('kpi-completed-appts').textContent = s.completed_appointments;
  document.getElementById('kpi-pending-appts').textContent = `${s.pending_appointments} por atender`;
  document.getElementById('kpi-products-sold').textContent = `${s.products_sold_units} und`;
  document.getElementById('kpi-products-revenue').textContent = window.formatCOP(s.products_revenue_cop);
  document.getElementById('kpi-whatsapp').textContent = `+${data.settings.whatsapp_number}`;
}

function getStatusBadgeClass(status) {
  switch (status) {
    case 'Completado':
      return 'bg-emerald-500/15 text-emerald-300 border-emerald-500/40';
    case 'En atención':
      return 'bg-amber-500/15 text-amber-300 border-amber-500/40';
    case 'Cancelado':
      return 'bg-red-500/15 text-red-300 border-red-500/40';
    default:
      return 'bg-zinc-800 text-bone border-zinc-600';
  }
}

/* -------------------------------------------------------------------------- */
/* Live Kanban Attention Board                                                */
/* -------------------------------------------------------------------------- */

function renderKanbanCard(a) {
  let primaryAction = '';
  if (a.status === 'Pendiente') {
    primaryAction = `
      <button
        type="button"
        onclick="updateAppointmentStatus(${a.id}, 'En atención')"
        class="w-full min-h-[48px] py-2.5 px-3 rounded-xl bg-bone text-obsidian font-bold text-xs uppercase tracking-wider hover:bg-white transition-colors"
      >
        Pasar a Silla →
      </button>
    `;
  } else if (a.status === 'En atención') {
    primaryAction = `
      <button
        type="button"
        onclick="updateAppointmentStatus(${a.id}, 'Completado')"
        class="w-full min-h-[48px] py-2.5 px-3 rounded-xl bg-emerald-500 text-obsidian font-bold text-xs uppercase tracking-wider hover:bg-emerald-400 transition-colors"
      >
        Finalizar y Cobrar ✓
      </button>
    `;
  } else if (a.status === 'Completado') {
    primaryAction = `
      <div class="min-h-[44px] flex items-center justify-center py-1.5 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-[11px] font-semibold text-emerald-300">
        ✓ Cobrado (${window.formatCOP(a.service_price_cop)})
      </div>
    `;
  }

  return `
    <div class="wl-card rounded-2xl p-4 space-y-3">
      <div class="flex items-start justify-between gap-2">
        <div>
          <span class="font-display text-xl font-bold tracking-wider text-white block leading-none">${escapeHtml(a.code)}</span>
          <span class="text-xs text-silver font-medium mt-1 block">${escapeHtml(a.start_time_label)} · ${a.duration_min} min</span>
        </div>
        <span class="text-xs font-bold text-bone">${window.formatCOP(a.service_price_cop)}</span>
      </div>

      <div class="space-y-0.5">
        <h4 class="text-sm font-bold text-white">${escapeHtml(a.customer_name)}</h4>
        <p class="text-xs text-silver">${escapeHtml(a.service_name)}</p>
        ${a.notes ? `<p class="text-[11px] text-steel italic pt-0.5">Nota: ${escapeHtml(a.notes)}</p>` : ''}
        ${a.linked_order_code ? `<p class="text-[11px] text-amber-300">Incluye pedido ${escapeHtml(a.linked_order_code)}</p>` : ''}
      </div>

      <div class="space-y-2.5 pt-1">
        ${primaryAction}
        <div class="flex items-center gap-2.5">
          <a
            href="${a.whatsapp_call_url}"
            target="_blank"
            rel="noopener noreferrer"
            class="flex-1 min-h-[48px] inline-flex items-center justify-center gap-1.5 py-2 px-3 rounded-xl bg-emerald-500/15 border border-emerald-500/40 text-emerald-300 hover:bg-emerald-500/25 text-xs font-semibold text-center"
          >
            Llamar / Avisar que ya sigue ↗
          </a>
          ${
            a.status !== 'Cancelado' && a.status !== 'Completado'
              ? `<button type="button" onclick="updateAppointmentStatus(${a.id}, 'Cancelado')" title="Cancelar turno" class="min-w-[48px] min-h-[48px] px-2.5 py-2 rounded-xl border border-hairline text-xs text-red-300 hover:border-red-500/60">✕</button>`
              : ''
          }
        </div>
      </div>
    </div>
  `;
}

function renderKanbanBoard(appointments, dateStr) {
  const label = document.getElementById('agenda-date-label');
  if (label) label.textContent = `${dateStr} · ${appointments.length} turno(s) programados`;

  const pending = appointments.filter((a) => a.status === 'Pendiente');
  const inChair = appointments.filter((a) => a.status === 'En atención');
  const done = appointments.filter((a) => a.status === 'Completado');
  const cancelled = appointments.filter((a) => a.status === 'Cancelado');

  document.getElementById('kanban-count-pending').textContent = pending.length;
  document.getElementById('kanban-count-chair').textContent = inChair.length;
  document.getElementById('kanban-count-done').textContent = done.length;
  const kmtP = document.getElementById('kmt-pending');
  const kmtC = document.getElementById('kmt-chair');
  const kmtD = document.getElementById('kmt-done');
  if (kmtP) kmtP.textContent = pending.length;
  if (kmtC) kmtC.textContent = inChair.length;
  if (kmtD) kmtD.textContent = done.length;

  const emptyCol = (msg) =>
    `<div class="p-6 rounded-xl border border-dashed border-hairline text-center text-xs text-steel">${msg}</div>`;

  document.getElementById('kanban-col-pending').innerHTML = pending.length
    ? pending.map(renderKanbanCard).join('')
    : emptyCol('No hay clientes en espera.');

  document.getElementById('kanban-col-chair').innerHTML = inChair.length
    ? inChair.map(renderKanbanCard).join('')
    : emptyCol('Silla libre en este momento.');

  document.getElementById('kanban-col-done').innerHTML = done.length
    ? done.map(renderKanbanCard).join('')
    : emptyCol('Aún no hay turnos finalizados hoy.');

  const cancelledEl = document.getElementById('kanban-col-cancelled');
  if (!cancelled.length) {
    cancelledEl.innerHTML = `<p class="text-steel">Sin cancelaciones en esta fecha.</p>`;
  } else {
    cancelledEl.innerHTML = cancelled
      .map(
        (a) => `
        <div class="p-3 rounded-xl bg-obsidian border border-hairline flex items-center justify-between gap-2">
          <div>
            <span class="font-display font-bold text-silver">${escapeHtml(a.code)}</span> ·
            <span class="text-white">${escapeHtml(a.customer_name)}</span>
            <span class="text-steel">(${escapeHtml(a.start_time_label)} · ${escapeHtml(a.service_name)})</span>
          </div>
          <button type="button" onclick="updateAppointmentStatus(${a.id}, 'Pendiente')" class="px-2.5 py-1 rounded-lg border border-hairline text-silver hover:text-white">
            Reactivar
          </button>
        </div>
      `
      )
      .join('');
  }
}

window.updateAppointmentStatus = async function (id, status) {
  try {
    const res = await fetch(`/api/admin/appointments/${id}/status`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ status }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Error al actualizar estado');
    window.showToast(`Turno actualizado a "${status}".`, 'success');
    loadAdminOverview();
  } catch (err) {
    window.showToast(err.message, 'error');
  }
};

function renderBlockedSlots(blocks) {
  const container = document.getElementById('blocked-slots-list');
  if (!blocks.length) {
    container.innerHTML = `<p class="text-steel">Sin bloqueos para esta fecha.</p>`;
    return;
  }
  container.innerHTML = blocks
    .map(
      (b) => `
      <div class="p-2.5 rounded-xl bg-obsidian border border-hairline flex items-center justify-between gap-2">
        <div>
          <p class="font-semibold text-bone">${escapeHtml(b.start_time)} – ${escapeHtml(b.end_time)}</p>
          <p class="text-steel">${escapeHtml(b.reason)}</p>
        </div>
        <button type="button" onclick="deleteBlockedSlot(${b.id})" class="text-red-400 hover:text-red-300 px-2 py-1">✕</button>
      </div>
    `
    )
    .join('');
}

window.createBlockedSlot = async function (event) {
  event.preventDefault();
  const dateVal = document.getElementById('admin-date-filter').value;
  const payload = {
    date: dateVal,
    start_time: document.getElementById('block-start').value,
    end_time: document.getElementById('block-end').value,
    reason: document.getElementById('block-reason').value.trim(),
  };

  try {
    const res = await fetch('/api/admin/blocked-slots', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Error al bloquear');
    window.showToast('Horario bloqueado correctamente.', 'success');
    loadAdminOverview();
  } catch (err) {
    window.showToast(err.message, 'error');
  }
};

window.deleteBlockedSlot = async function (blockId) {
  try {
    await fetch(`/api/admin/blocked-slots/${blockId}`, { method: 'DELETE' });
    window.showToast('Bloqueo eliminado.', 'info');
    loadAdminOverview();
  } catch (err) {
    window.showToast(err.message, 'error');
  }
};

/* -------------------------------------------------------------------------- */
/* Product Orders                                                             */
/* -------------------------------------------------------------------------- */

function renderOrders(orders) {
  const list = document.getElementById('orders-list');
  if (!orders.length) {
    list.innerHTML = `<div class="col-span-full wl-card rounded-2xl p-8 text-center text-sm text-steel">No hay pedidos registrados aún.</div>`;
    return;
  }
  list.innerHTML = orders
    .map(
      (o) => `
      <div class="wl-card rounded-2xl p-5 space-y-3">
        <div class="flex items-start justify-between gap-3">
          <div>
            <div class="flex items-center gap-2">
              <span class="font-display text-sm font-bold px-2.5 py-0.5 rounded-lg bg-obsidian border border-zinc-700 text-white">${escapeHtml(o.code)}</span>
              <span class="text-[11px] px-2.5 py-0.5 rounded-full border ${getStatusBadgeClass(o.status)}">${escapeHtml(o.status)}</span>
            </div>
            <h3 class="font-bold text-white mt-1.5">${escapeHtml(o.customer_name)} · <span class="text-silver font-normal text-xs">${escapeHtml(o.customer_phone)}</span></h3>
            <p class="text-xs text-steel">${escapeHtml(o.delivery_type)} ${o.appointment_code ? `· Cita ${escapeHtml(o.appointment_code)}` : ''}</p>
          </div>
          <span class="font-bold text-bone text-base">${window.formatCOP(o.total_cop)}</span>
        </div>

        <div class="p-3 rounded-xl bg-obsidian border border-hairline space-y-1 text-xs text-silver">
          ${o.items.map((i) => `<div class="flex justify-between"><span>${escapeHtml(i.name)} × ${i.quantity}</span><span>${window.formatCOP(i.subtotal_cop)}</span></div>`).join('')}
        </div>

        <div class="flex items-center gap-2 pt-1">
          ${['Pendiente', 'Completado', 'Cancelado']
            .map(
              (st) => `
            <button
              type="button"
              onclick="updateOrderStatus(${o.id}, '${st}')"
              class="px-3 py-1.5 rounded-lg text-[11px] border ${
                o.status === st
                  ? 'bg-bone text-obsidian border-bone font-bold'
                  : 'bg-obsidian text-silver border-hairline hover:border-zinc-500'
              }"
            >${st}</button>
          `
            )
            .join('')}
        </div>
      </div>
    `
    )
    .join('');
}

window.updateOrderStatus = async function (orderId, status) {
  try {
    const res = await fetch(`/api/admin/orders/${orderId}/status`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ status }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Error al actualizar pedido');
    window.showToast(`Pedido actualizado a "${status}".`, 'success');
    loadAdminOverview();
  } catch (err) {
    window.showToast(err.message, 'error');
  }
};

/* -------------------------------------------------------------------------- */
/* Services CRUD                                                              */
/* -------------------------------------------------------------------------- */

function populateImageSelectOptions(selectId, currentVal) {
  const select = document.getElementById(selectId);
  if (!select) return;
  const media = adminState.overview?.media_files || [];
  select.innerHTML = media
    .map(
      (m) =>
        `<option value="${escapeHtml(m.url)}" ${m.url === currentVal ? 'selected' : ''}>${escapeHtml(m.filename)}</option>`
    )
    .join('');
  if (currentVal && !media.some((m) => m.url === currentVal)) {
    select.innerHTML += `<option value="${escapeHtml(currentVal)}" selected>${escapeHtml(currentVal)}</option>`;
  }
}

function renderServices(services) {
  const list = document.getElementById('admin-services-list');
  list.innerHTML = services
    .map(
      (s) => `
      <div class="wl-card rounded-2xl overflow-hidden flex flex-col justify-between ${s.active ? '' : 'opacity-55'}">
        <div class="aspect-[16/9] bg-charcoal border-b border-hairline overflow-hidden">
          <img src="${escapeHtml(s.image_url || '/static/images/navaja.jpeg')}" alt="${escapeHtml(s.name)}" class="w-full h-full object-cover object-center wl-media-sharp" />
        </div>
        <div class="p-5 flex-1 flex flex-col justify-between gap-4">
          <div class="space-y-1.5">
            <div class="flex items-center justify-between gap-2">
              <span class="text-[10px] uppercase tracking-wider px-2 py-0.5 rounded-full bg-obsidian border border-hairline text-silver">${escapeHtml(s.category)}</span>
              <span class="text-[11px] ${s.active ? 'text-emerald-400' : 'text-red-400'}">${s.active ? 'Activo' : 'Oculto'}</span>
            </div>
            <h3 class="font-display text-base font-bold text-white">${escapeHtml(s.name)}</h3>
            <p class="text-xs text-steel">${escapeHtml(s.description)}</p>
          </div>
          <div class="pt-3 border-t border-hairline flex items-center justify-between">
            <div>
              <p class="font-bold text-bone">${window.formatCOP(s.price_cop)}</p>
              <p class="text-[11px] text-steel">${s.duration_min} min</p>
            </div>
            <button type="button" onclick="openServiceModalById(${s.id})" class="px-3.5 py-2 rounded-xl border border-hairline bg-obsidian text-xs text-bone hover:border-white">
              Editar
            </button>
          </div>
        </div>
      </div>
    `
    )
    .join('');
}

window.openServiceModalById = function (id) {
  const svc = adminState.overview?.services?.find((item) => Number(item.id) === Number(id)) || null;
  openServiceModal(svc);
};

window.openServiceModal = function (svc = null) {
  const imgVal = svc?.image_url || '/static/images/navaja.jpeg';
  document.getElementById('service-modal-title').textContent = svc ? 'Editar Servicio' : 'Nuevo Servicio';
  document.getElementById('svc-id').value = svc ? svc.id : '';
  document.getElementById('svc-name').value = svc ? svc.name : '';
  document.getElementById('svc-price').value = svc ? svc.price_cop : 45000;
  document.getElementById('svc-duration').value = svc ? svc.duration_min : 45;
  document.getElementById('svc-category').value = svc ? svc.category : 'Cortes y Estilos';
  document.getElementById('svc-desc').value = svc ? svc.description : '';
  document.getElementById('svc-active').checked = svc ? Boolean(svc.active) : true;
  populateImageSelectOptions('svc-image', imgVal);

  const modal = document.getElementById('service-modal');
  modal.classList.remove('hidden');
  modal.classList.add('flex');
};

window.closeServiceModal = function () {
  const modal = document.getElementById('service-modal');
  modal.classList.add('hidden');
  modal.classList.remove('flex');
};

window.saveService = async function (event) {
  event.preventDefault();
  const id = document.getElementById('svc-id').value;
  const priceCop = parseInt(String(document.getElementById('svc-price').value).replace(/\D/g, ''), 10);
  const durationMin = parseInt(String(document.getElementById('svc-duration').value).replace(/\D/g, ''), 10);
  if (!priceCop || priceCop < 1000 || !durationMin || durationMin < 10) {
    window.showToast('Verifica el precio (mín. 1000) y duración (mín. 10 min).', 'error');
    return;
  }
  const payload = {
    name: document.getElementById('svc-name').value.trim(),
    price_cop: priceCop,
    duration_min: durationMin,
    category: document.getElementById('svc-category').value,
    image_url: document.getElementById('svc-image').value,
    description: document.getElementById('svc-desc').value.trim(),
    active: document.getElementById('svc-active').checked,
  };

  try {
    const res = await fetch(id ? `/api/admin/services/${id}` : '/api/admin/services', {
      method: id ? 'PUT' : 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Error al guardar servicio');
    closeServiceModal();
    window.showToast('Servicio guardado.', 'success');
    loadAdminOverview();
  } catch (err) {
    window.showToast(err.message, 'error');
  }
};

/* -------------------------------------------------------------------------- */
/* Products CRUD & Inventory                                                  */
/* -------------------------------------------------------------------------- */

function renderProducts(products) {
  const list = document.getElementById('admin-products-list');
  list.innerHTML = products
    .map(
      (p) => `
      <div class="wl-card rounded-2xl overflow-hidden flex flex-col justify-between ${p.active ? '' : 'opacity-55'}">
        <div class="aspect-[16/9] bg-charcoal border-b border-hairline overflow-hidden">
          <img src="${escapeHtml(p.image_url)}" alt="${escapeHtml(p.name)}" class="w-full h-full object-cover object-center wl-media-sharp" />
        </div>
        <div class="p-5 flex-1 flex flex-col justify-between gap-4">
          <div class="space-y-1.5">
            <div class="flex items-center justify-between gap-2">
              <span class="text-[10px] uppercase tracking-wider px-2 py-0.5 rounded-full bg-obsidian border border-hairline text-silver">${escapeHtml(p.category)}</span>
              <span class="text-xs font-bold ${p.stock > 3 ? 'text-emerald-400' : 'text-amber-300'}">Stock: ${p.stock}</span>
            </div>
            <h3 class="font-display text-base font-bold text-white">${escapeHtml(p.name)}</h3>
            <p class="text-[11px] text-silver">${escapeHtml(p.subtitle)}</p>
          </div>
          <div class="pt-3 border-t border-hairline flex items-center justify-between">
            <span class="font-bold text-bone">${window.formatCOP(p.price_cop)}</span>
            <button type="button" onclick="openProductModalById(${p.id})" class="px-3.5 py-2 rounded-xl border border-hairline bg-obsidian text-xs text-bone hover:border-white">
              Editar / Stock
            </button>
          </div>
        </div>
      </div>
    `
    )
    .join('');
}

window.openProductModalById = function (id) {
  const prod = adminState.overview?.products?.find((item) => Number(item.id) === Number(id)) || null;
  openProductModal(prod);
};

window.openProductModal = function (prod = null) {
  const imgVal = prod?.image_url || '/static/images/productos.jpeg';
  document.getElementById('product-modal-title').textContent = prod ? 'Editar Producto' : 'Nuevo Producto';
  document.getElementById('prod-id').value = prod ? prod.id : '';
  document.getElementById('prod-name').value = prod ? prod.name : '';
  document.getElementById('prod-subtitle').value = prod ? prod.subtitle : '';
  document.getElementById('prod-price').value = prod ? prod.price_cop : 40000;
  document.getElementById('prod-stock').value = prod ? prod.stock : 10;
  document.getElementById('prod-category').value = prod ? prod.category : 'Productos Capilares';
  document.getElementById('prod-desc').value = prod ? prod.description : '';
  document.getElementById('prod-active').checked = prod ? Boolean(prod.active) : true;
  populateImageSelectOptions('prod-image', imgVal);

  const modal = document.getElementById('product-modal');
  modal.classList.remove('hidden');
  modal.classList.add('flex');
};

window.closeProductModal = function () {
  const modal = document.getElementById('product-modal');
  modal.classList.add('hidden');
  modal.classList.remove('flex');
};

window.saveProduct = async function (event) {
  event.preventDefault();
  const id = document.getElementById('prod-id').value;
  const priceCop = parseInt(String(document.getElementById('prod-price').value).replace(/\D/g, ''), 10);
  const stockRaw = String(document.getElementById('prod-stock').value).replace(/\D/g, '');
  const stockQty = stockRaw === '' ? NaN : parseInt(stockRaw, 10);
  if (!priceCop || priceCop < 1000 || Number.isNaN(stockQty)) {
    window.showToast('Verifica el precio y stock del producto.', 'error');
    return;
  }
  const payload = {
    name: document.getElementById('prod-name').value.trim(),
    subtitle: document.getElementById('prod-subtitle').value.trim(),
    price_cop: priceCop,
    stock: stockQty,
    category: document.getElementById('prod-category').value,
    image_url: document.getElementById('prod-image').value,
    image_position: '50% 50%',
    description: document.getElementById('prod-desc').value.trim(),
    active: document.getElementById('prod-active').checked,
  };

  try {
    const res = await fetch(id ? `/api/admin/products/${id}` : '/api/admin/products', {
      method: id ? 'PUT' : 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Error al guardar producto');
    closeProductModal();
    window.showToast('Producto actualizado.', 'success');
    loadAdminOverview();
  } catch (err) {
    window.showToast(err.message, 'error');
  }
};

/* -------------------------------------------------------------------------- */
/* Media & Gallery Manager                                                    */
/* -------------------------------------------------------------------------- */

function renderMediaGallery(data) {
  const settings = data.settings || {};
  const media = data.media_files || [];
  const services = data.services || [];
  const products = data.products || [];

  const slots = [
    { key: 'logo_image', label: 'Logo Principal' },
    { key: 'hero_image', label: 'Banner Hero' },
    { key: 'services_banner_image', label: 'Banner Servicios' },
    { key: 'products_banner_image', label: 'Banner Productos' },
    { key: 'accessories_banner_image', label: 'Banner Gorras' },
  ];

  const slotsContainer = document.getElementById('media-slots-summary');
  slotsContainer.innerHTML = slots
    .map((slot) => {
      const url = settings[slot.key] || '/static/images/logo-whitelion.png';
      return `
        <div class="p-2.5 rounded-xl bg-obsidian border border-hairline space-y-2">
          <div class="aspect-square rounded-lg bg-charcoal overflow-hidden flex items-center justify-center">
            <img src="${escapeHtml(url)}" alt="${slot.label}" class="w-full h-full object-contain wl-media-sharp" />
          </div>
          <p class="text-[11px] font-medium text-bone text-center truncate">${slot.label}</p>
        </div>
      `;
    })
    .join('');

  const targetOptionsHtml = `
    <optgroup label="Espacios de Portada">
      <option value="setting:logo_image">Logo Principal</option>
      <option value="setting:hero_image">Banner Hero</option>
      <option value="setting:services_banner_image">Banner Servicios</option>
      <option value="setting:products_banner_image">Banner Productos</option>
      <option value="setting:accessories_banner_image">Banner Gorras</option>
    </optgroup>
    <optgroup label="Servicios del Catálogo">
      ${services.map((s) => `<option value="service:${s.id}">Servicio: ${escapeHtml(s.name)}</option>`).join('')}
    </optgroup>
    <optgroup label="Productos del Catálogo">
      ${products.map((p) => `<option value="product:${p.id}">Producto: ${escapeHtml(p.name)}</option>`).join('')}
    </optgroup>
  `;

  const grid = document.getElementById('media-gallery-grid');
  grid.innerHTML = media
    .map(
      (m, idx) => `
      <div class="wl-card rounded-2xl overflow-hidden flex flex-col">
        <div class="aspect-square bg-charcoal border-b border-hairline overflow-hidden relative flex items-center justify-center p-2">
          <img src="${escapeHtml(m.url)}" alt="${escapeHtml(m.filename)}" class="w-full h-full object-contain wl-media-sharp" />
          <span class="absolute top-2 left-2 px-2 py-0.5 rounded-full text-[10px] bg-obsidian/90 border border-hairline text-silver">
            ${m.is_upload ? 'Subida' : 'Original'}
          </span>
          ${
            m.is_upload
              ? `<button type="button" onclick="deleteUploadedMedia('${escapeHtml(m.filename)}')" class="absolute top-2 right-2 w-6 h-6 rounded-full bg-red-950/90 border border-red-500/40 text-red-200 text-xs hover:bg-red-800">✕</button>`
              : ''
          }
        </div>
        <div class="p-3.5 space-y-2.5">
          <p class="text-xs font-medium text-white truncate" title="${escapeHtml(m.filename)}">${escapeHtml(m.filename)}</p>
          <select id="assign-target-${idx}" class="w-full px-2.5 py-2 rounded-xl bg-obsidian border border-hairline text-xs text-bone">
            ${targetOptionsHtml}
          </select>
          <button
            type="button"
            onclick="assignMedia('${escapeHtml(m.url)}', 'assign-target-${idx}')"
            class="w-full py-2 rounded-xl bg-bone text-obsidian font-bold text-xs uppercase tracking-wider hover:bg-white"
          >
            Asignar Imagen
          </button>
        </div>
      </div>
    `
    )
    .join('');
}

window.uploadMediaImage = async function (event) {
  event.preventDefault();
  const input = document.getElementById('media-upload-input');
  const btn = document.getElementById('media-upload-btn');
  if (!input.files || !input.files[0]) return;

  const formData = new FormData();
  formData.append('file', input.files[0]);

  btn.disabled = true;
  btn.textContent = 'Subiendo...';

  try {
    const res = await fetch('/api/admin/media/upload', {
      method: 'POST',
      body: formData,
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Error al subir la imagen');
    input.value = '';
    window.showToast('Imagen subida a la galería.', 'success');
    loadAdminOverview();
  } catch (err) {
    window.showToast(err.message, 'error');
  } finally {
    btn.disabled = false;
    btn.textContent = 'Subir Imagen';
  }
};

window.assignMedia = async function (imageUrl, selectId) {
  const select = document.getElementById(selectId);
  if (!select || !select.value) return;
  const [targetType, targetKey] = select.value.split(':');

  try {
    const res = await fetch('/api/admin/media/assign', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        image_url: imageUrl,
        target_type: targetType,
        target_key: targetKey,
      }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'No se pudo asignar la imagen');
    window.showToast('Imagen asignada correctamente.', 'success');
    loadAdminOverview();
  } catch (err) {
    window.showToast(err.message, 'error');
  }
};

window.deleteUploadedMedia = async function (filename) {
  try {
    const res = await fetch(`/api/admin/media/uploads/${encodeURIComponent(filename)}`, {
      method: 'DELETE',
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Error al eliminar');
    window.showToast('Imagen eliminada.', 'info');
    loadAdminOverview();
  } catch (err) {
    window.showToast(err.message, 'error');
  }
};

/* -------------------------------------------------------------------------- */
/* Settings & Auth                                                            */
/* -------------------------------------------------------------------------- */

function populateSettingsForm(settings) {
  document.getElementById('set-whatsapp').value = settings.whatsapp_number || '573000000000';
  document.getElementById('set-shop-name').value = settings.shop_name || 'White Lion Barbería & Care';
  document.getElementById('set-shop-address').value = settings.shop_address || '';
  document.getElementById('set-open-hour').value = settings.open_hour || '09:00';
  document.getElementById('set-close-hour').value = settings.close_hour || '20:00';
  document.getElementById('set-step').value = settings.slot_step_minutes || '30';
}

window.saveSettings = async function (event) {
  event.preventDefault();
  const newPin = document.getElementById('set-new-pin').value.trim();
  const payload = {
    whatsapp_number: document.getElementById('set-whatsapp').value.trim(),
    shop_name: document.getElementById('set-shop-name').value.trim(),
    shop_address: document.getElementById('set-shop-address').value.trim(),
    open_hour: document.getElementById('set-open-hour').value,
    close_hour: document.getElementById('set-close-hour').value,
    slot_step_minutes: Number(document.getElementById('set-step').value),
    new_admin_pin: newPin || null,
  };

  try {
    const res = await fetch('/api/admin/settings', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || 'Error al guardar configuración');
    document.getElementById('set-new-pin').value = '';
    window.showToast('Configuración guardada correctamente.', 'success');
    loadAdminOverview();
  } catch (err) {
    window.showToast(err.message, 'error');
  }
};

window.logoutAdmin = async function () {
  await fetch('/api/admin/logout', { method: 'POST' });
  window.location.href = '/admin/login';
};
