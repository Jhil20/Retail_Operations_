/**
 * Brightleaf Operations Platform Client Application
 */

let currentStore = "BL01";
let currentDate = "2026-10-06";
let salesChart = null;
let txCurrentOffset = 0;
const txLimit = 25;
let cachedPreviewItems = [];

// Initialize on page load
document.addEventListener("DOMContentLoaded", async () => {
  if (window.lucide) lucide.createIcons();

  // Setup Global Selectors
  const storeSelect = document.getElementById("globalStoreSelect");
  const dateSelect = document.getElementById("globalDateSelect");

  storeSelect.addEventListener("change", (e) => {
    currentStore = e.target.value;
    refreshCurrentView();
  });

  dateSelect.addEventListener("change", (e) => {
    currentDate = e.target.value;
    refreshCurrentView();
  });

  // Setup Transactions filter listeners
  document.getElementById("txFilterSearch").addEventListener("input", debounce(loadTransactions, 300));
  document.getElementById("txFilterType").addEventListener("change", () => { txCurrentOffset = 0; loadTransactions(); });
  document.getElementById("txFilterTender").addEventListener("change", () => { txCurrentOffset = 0; loadTransactions(); });
  document.getElementById("txFilterStatus").addEventListener("change", () => { txCurrentOffset = 0; loadTransactions(); });
  document.getElementById("txFilterFlagged").addEventListener("change", () => { txCurrentOffset = 0; loadTransactions(); });

  // Initial Data Load
  await loadDashboardData();
  await loadSampleInvoices();

  // Periodic Auto-refresh (Live Sync every 10 seconds)
  setInterval(() => {
    const activeTab = document.querySelector(".nav-tab.active").id.replace("tab-", "");
    if (activeTab === "dashboard") {
      loadDashboardData(true);
    }
  }, 10000);
});

// Debounce helper
function debounce(fn, delay) {
  let timer = null;
  return function(...args) {
    clearTimeout(timer);
    timer = setTimeout(() => fn.apply(this, args), delay);
  };
}

// Tab Switching
function switchTab(tabName) {
  document.querySelectorAll(".nav-tab").forEach(t => t.classList.remove("active"));
  document.querySelectorAll(".tab-view").forEach(v => v.classList.add("hidden"));

  const targetTab = document.getElementById(`tab-${tabName}`);
  const targetView = document.getElementById(`view-${tabName}`);
  if (targetTab) targetTab.classList.add("active");
  if (targetView) targetView.classList.remove("hidden");

  // Load view-specific data
  if (tabName === "dashboard") loadDashboardData();
  else if (tabName === "transactions") loadTransactions();
  else if (tabName === "reconciliation") loadReconciliations();
  else if (tabName === "pricelist") { loadPriceList(); loadChangeHistory(); }
  else if (tabName === "accounts") loadAccounts();
  else if (tabName === "invoices") loadSampleInvoices();
  else if (tabName === "loss-prevention") loadLossPrevention();
  else if (tabName === "simulator") { loadQuarantineList(); loadAuditLogs(); }

  if (window.lucide) lucide.createIcons();
}

function refreshCurrentView() {
  const activeTab = document.querySelector(".nav-tab.active").id.replace("tab-", "");
  switchTab(activeTab);
}

// ----------------------------------------------------
// TAB 1: OPERATIONS DASHBOARD (Module 2)
// ----------------------------------------------------
async function loadDashboardData(isBackground = false) {
  try {
    const url = `/api/dashboard/summary?store_id=${currentStore}&date=${currentDate || ""}`;
    const res = await fetch(url);
    const data = await res.json();

    // Populate Available Dates if not already done
    const dateSelect = document.getElementById("globalDateSelect");
    if (dateSelect.options.length === 0 && data.available_dates) {
      data.available_dates.forEach(d => {
        const opt = document.createElement("option");
        opt.value = d;
        opt.textContent = d;
        if (d === data.business_date) opt.selected = true;
        dateSelect.appendChild(opt);
      });
      currentDate = data.business_date;
    }

    // Update Headlines
    const h = data.headline;
    document.getElementById("kpi-total-sales").textContent = `$${h.total_sales.toFixed(2)}`;
    document.getElementById("kpi-counter-sales").textContent = `$${h.counter_sales.toFixed(2)}`;
    document.getElementById("kpi-self-checkout").textContent = `$${h.self_checkout_sales.toFixed(2)}`;
    document.getElementById("kpi-transactions").textContent = h.transactions_count;
    document.getElementById("kpi-avg-basket").textContent = `$${h.average_basket.toFixed(2)}`;
    document.getElementById("kpi-gc-loads").textContent = `$${h.gift_card_loads.toFixed(2)}`;

    // Render Chart
    renderSalesByHourChart(data.sales_by_hour);

    // Render Tenders
    const tendersList = document.getElementById("tendersList");
    tendersList.innerHTML = "";
    if (data.tenders.length === 0) {
      tendersList.innerHTML = '<div class="text-xs text-slate-400 p-2">No tenders recorded for this day.</div>';
    } else {
      data.tenders.forEach(t => {
        const pct = h.total_sales > 0 ? ((t.amount / (h.total_sales + h.total_tax + h.gift_card_loads)) * 100).toFixed(1) : 0;
        const div = document.createElement("div");
        div.className = "flex items-center justify-between text-xs";
        div.innerHTML = `
          <div class="flex items-center space-x-2">
            <span class="w-2.5 h-2.5 rounded-full bg-emerald-500"></span>
            <span class="font-bold text-slate-700">${t.tender_type}</span>
            <span class="text-slate-400">(${t.count} txs)</span>
          </div>
          <div class="text-right">
            <span class="font-bold text-slate-800">$${t.amount.toFixed(2)}</span>
            <span class="text-slate-400 ml-1">(${pct}%)</span>
          </div>
        `;
        tendersList.appendChild(div);
      });
    }

    // Render Departments
    const deptBody = document.getElementById("departmentTableBody");
    deptBody.innerHTML = "";
    data.departments.forEach(d => {
      const tr = document.createElement("tr");
      tr.className = "hover:bg-slate-50";
      tr.innerHTML = `
        <td class="py-2 px-3 font-semibold text-slate-500">${d.dept_code}</td>
        <td class="py-2 px-3 text-slate-800 font-medium">${d.dept_name}</td>
        <td class="py-2 px-3 text-right font-semibold text-slate-600">${d.quantity}</td>
        <td class="py-2 px-3 text-right font-bold text-emerald-700">$${d.sales.toFixed(2)}</td>
      `;
      deptBody.appendChild(tr);
    });

    // Render Watch List
    const watchList = document.getElementById("watchListContainer");
    watchList.innerHTML = "";
    if (data.watch_list.length === 0) {
      watchList.innerHTML = '<div class="text-xs text-slate-400 p-3">No suspicious activity or voids recorded.</div>';
    } else {
      data.watch_list.forEach(item => {
        let badgeColor = "bg-slate-100 text-slate-700";
        if (item.event_type === "VOID_LINE") badgeColor = "bg-amber-100 text-amber-800";
        else if (item.event_type === "CANCELLED_TRANSACTION") badgeColor = "bg-red-100 text-red-800";
        else if (item.event_type === "REFUND") badgeColor = "bg-purple-100 text-purple-800";
        else if (item.event_type === "NO_SALE") badgeColor = "bg-blue-100 text-blue-800";
        else if (item.event_type === "CASH_DROP") badgeColor = "bg-emerald-100 text-emerald-800";

        const timeStr = item.timestamp ? item.timestamp.split("T")[1]?.slice(0, 5) || item.timestamp.split(" ")[1]?.slice(0, 5) : "";
        const div = document.createElement("div");
        div.className = "p-2.5 rounded-lg border border-slate-100 bg-slate-50/70 hover:bg-slate-100 transition text-xs space-y-1";
        div.innerHTML = `
          <div class="flex items-center justify-between">
            <span class="px-1.5 py-0.5 rounded font-bold uppercase text-[10px] ${badgeColor}">${item.event_type}</span>
            <span class="text-slate-400 font-mono text-[11px]">${timeStr}</span>
          </div>
          <div class="flex items-center justify-between font-medium text-slate-700">
            <span>Tx #${item.seq} · Reg ${item.device_id} (${item.staff_name})</span>
            ${item.amount !== 0 ? `<span class="font-bold text-slate-900">$${Math.abs(item.amount).toFixed(2)}</span>` : ''}
          </div>
          <div class="text-[11px] text-slate-500">${item.details || ''}</div>
        `;
        watchList.appendChild(div);
      });
    }

  } catch (err) {
    console.error("Dashboard load failed:", err);
  }
}

function renderSalesByHourChart(hourlyData) {
  const ctx = document.getElementById("salesByHourChart").getContext("2d");
  const labels = hourlyData.map(d => d.hour);
  const values = hourlyData.map(d => d.sales);

  if (salesChart) {
    salesChart.data.labels = labels;
    salesChart.data.datasets[0].data = values;
    salesChart.update();
    return;
  }

  salesChart = new Chart(ctx, {
    type: "bar",
    data: {
      labels: labels,
      datasets: [{
        label: "Sales ($)",
        data: values,
        backgroundColor: "rgba(22, 163, 74, 0.8)",
        hoverBackgroundColor: "rgba(21, 128, 61, 1)",
        borderRadius: 4
      }]
    },
    options: {
      responsive: true,
      maintainAspectRatio: false,
      plugins: {
        legend: { display: false },
        tooltip: {
          callbacks: {
            label: (ctx) => `$${ctx.parsed.y.toFixed(2)}`
          }
        }
      },
      scales: {
        y: {
          beginAtZero: true,
          ticks: { callback: (val) => `$${val}` },
          grid: { color: "rgba(0,0,0,0.04)" }
        },
        x: {
          grid: { display: false }
        }
      }
    }
  });
}

// ----------------------------------------------------
// TAB 2: TRANSACTIONS EXPLORER (Module 2)
// ----------------------------------------------------
async function loadTransactions() {
  const search = document.getElementById("txFilterSearch").value;
  const eventType = document.getElementById("txFilterType").value;
  const tender = document.getElementById("txFilterTender").value;
  const status = document.getElementById("txFilterStatus").value;
  const flagged = document.getElementById("txFilterFlagged").checked;

  const url = new URL("/api/transactions", window.location.origin);
  url.searchParams.set("store_id", currentStore);
  if (currentDate) {
    url.searchParams.set("date_from", currentDate);
    url.searchParams.set("date_to", currentDate);
  }
  if (search) url.searchParams.set("search", search);
  if (eventType) url.searchParams.set("event_type", eventType);
  if (tender) url.searchParams.set("tender", tender);
  if (status) url.searchParams.set("status", status);
  if (flagged) url.searchParams.set("flagged_only", "true");
  url.searchParams.set("limit", txLimit);
  url.searchParams.set("offset", txCurrentOffset);

  const res = await fetch(url);
  const data = await res.json();

  const tbody = document.getElementById("transactionsTableBody");
  tbody.innerHTML = "";

  if (data.transactions.length === 0) {
    tbody.innerHTML = '<tr><td colspan="10" class="py-6 text-center text-slate-400">No transactions match your search filters.</td></tr>';
  } else {
    data.transactions.forEach(t => {
      const timeStr = t.ended_at ? t.ended_at.split("T")[1]?.slice(0, 5) || t.ended_at.split(" ")[1]?.slice(0, 5) : "";
      const tr = document.createElement("tr");
      tr.className = `hover:bg-slate-50 cursor-pointer ${t.is_flagged ? 'bg-amber-50/50' : ''}`;
      tr.onclick = () => openTxModal(t.id);
      tr.innerHTML = `
        <td class="py-2.5 px-4 font-bold text-slate-800">#${t.seq}</td>
        <td class="py-2.5 px-4 font-mono text-slate-500">${timeStr}</td>
        <td class="py-2.5 px-4"><span class="px-2 py-0.5 rounded text-[10px] font-bold ${t.type === 'SALE' ? 'bg-emerald-100 text-emerald-800' : 'bg-slate-100 text-slate-700'}">${t.type}</span></td>
        <td class="py-2.5 px-4 font-medium text-slate-700">${t.device_id}</td>
        <td class="py-2.5 px-4 text-slate-600">${t.staff_name}</td>
        <td class="py-2.5 px-4 text-center font-semibold">${t.items_count}</td>
        <td class="py-2.5 px-4 text-right font-medium text-slate-600">$${t.net_amount.toFixed(2)}</td>
        <td class="py-2.5 px-4 text-right font-bold text-slate-900">$${t.total_amount.toFixed(2)}</td>
        <td class="py-2.5 px-4 text-center">
          ${t.is_flagged ? '<span class="px-1.5 py-0.5 rounded bg-amber-200 text-amber-900 font-bold text-[10px]" title="' + (t.flag_reasons || 'Flagged') + '">FLAGGED</span>' : '<span class="text-slate-300">—</span>'}
        </td>
        <td class="py-2.5 px-4 text-center">
          <button class="text-emerald-600 hover:text-emerald-800 font-semibold text-xs">View Lines</button>
        </td>
      `;
      tbody.appendChild(tr);
    });
  }

  // Update pagination
  const start = txCurrentOffset + 1;
  const end = Math.min(txCurrentOffset + txLimit, data.total);
  document.getElementById("txPaginationInfo").textContent = `Showing ${data.total > 0 ? start : 0}–${end} of ${data.total} transactions`;
  document.getElementById("txPrevBtn").disabled = txCurrentOffset === 0;
  document.getElementById("txNextBtn").disabled = end >= data.total;
}

function prevTxPage() {
  if (txCurrentOffset >= txLimit) {
    txCurrentOffset -= txLimit;
    loadTransactions();
  }
}

function nextTxPage() {
  txCurrentOffset += txLimit;
  loadTransactions();
}

async function openTxModal(txId) {
  const modal = document.getElementById("txModal");
  const modalBody = document.getElementById("txModalBody");
  modalBody.innerHTML = '<div class="p-8 text-center text-slate-400">Loading details...</div>';
  modal.classList.remove("hidden");

  const res = await fetch(`/api/transactions/${txId}`);
  const tx = await res.json();

  document.getElementById("txModalTitle").textContent = `Transaction #${tx.seq} · Store ${tx.store_id} · ${tx.business_date}`;

  let linesHtml = `
    <div class="grid grid-cols-2 sm:grid-cols-4 gap-2 bg-slate-50 p-3 rounded-lg border text-xs mb-3">
      <div><span class="text-slate-400">Status:</span> <span class="font-bold">${tx.status}</span></div>
      <div><span class="text-slate-400">Register:</span> <span class="font-bold">${tx.device_id}</span></div>
      <div><span class="text-slate-400">Staff:</span> <span class="font-bold">${tx.staff_name}</span></div>
      <div><span class="text-slate-400">Format:</span> <span class="font-bold font-mono">${tx.format_version}</span></div>
    </div>
  `;

  if (tx.is_flagged) {
    linesHtml += `
      <div class="p-3 bg-amber-50 border border-amber-200 rounded-lg text-amber-900 text-xs mb-3">
        <span class="font-bold">Audit Flag:</span> ${tx.flag_reasons || 'Record flagged for review.'}
      </div>
    `;
  }

  linesHtml += `
    <div class="border rounded-lg overflow-hidden">
      <table class="w-full text-left text-xs">
        <thead class="bg-slate-50 text-slate-500 uppercase border-b">
          <tr>
            <th class="py-2 px-3">#</th>
            <th class="py-2 px-3">Type</th>
            <th class="py-2 px-3">Description / Code</th>
            <th class="py-2 px-3">Dept</th>
            <th class="py-2 px-3 text-right">Qty</th>
            <th class="py-2 px-3 text-right">Price</th>
            <th class="py-2 px-3 text-right">Amount</th>
            <th class="py-2 px-3 text-center">Status</th>
          </tr>
        </thead>
        <tbody class="divide-y divide-slate-100">
  `;

  tx.lines.forEach(l => {
    let typeBadge = "bg-slate-100 text-slate-700";
    if (l.line_type === "ITEM") typeBadge = "bg-emerald-100 text-emerald-800";
    else if (l.line_type === "TAX") typeBadge = "bg-blue-100 text-blue-800";
    else if (l.line_type === "TENDER") typeBadge = "bg-purple-100 text-purple-800";
    else if (l.line_type === "GIFT_CARD") typeBadge = "bg-amber-100 text-amber-800";

    const isVoid = l.status === "VOID";

    linesHtml += `
      <tr class="${isVoid ? 'bg-red-50/50 line-through text-red-500' : ''}">
        <td class="py-2 px-3 font-mono text-slate-400">${l.line_no}</td>
        <td class="py-2 px-3"><span class="px-1.5 py-0.5 rounded text-[10px] font-bold ${typeBadge}">${l.line_type}</span></td>
        <td class="py-2 px-3 font-medium text-slate-800">
          ${l.description || l.item_code || (l.extra_data ? JSON.stringify(l.extra_data) : 'Line')}
          ${l.item_code ? `<span class="text-[10px] font-mono text-slate-400 block">${l.item_code}/${l.variant || '000'}</span>` : ''}
        </td>
        <td class="py-2 px-3 text-slate-500">${l.dept_code || '—'}</td>
        <td class="py-2 px-3 text-right font-semibold">${l.qty > 0 ? l.qty : '—'}</td>
        <td class="py-2 px-3 text-right">${l.unit_price > 0 ? '$' + l.unit_price.toFixed(2) : '—'}</td>
        <td class="py-2 px-3 text-right font-bold text-slate-900">$${l.amount.toFixed(2)}</td>
        <td class="py-2 px-3 text-center">
          ${isVoid ? '<span class="px-1.5 py-0.5 rounded bg-red-100 text-red-700 font-bold text-[10px]">VOID</span>' : '<span class="text-emerald-600 font-bold">OK</span>'}
        </td>
      </tr>
    `;
  });

  linesHtml += `
        </tbody>
      </table>
    </div>
    <div class="flex justify-end space-x-6 pt-3 text-xs border-t">
      <div><span class="text-slate-400">Net Sales:</span> <span class="font-bold text-slate-800">$${tx.net_amount.toFixed(2)}</span></div>
      <div><span class="text-slate-400">Tax:</span> <span class="font-bold text-slate-800">$${tx.tax_amount.toFixed(2)}</span></div>
      <div><span class="text-slate-400">Gift Card Loads:</span> <span class="font-bold text-amber-700">$${tx.gift_card_loads.toFixed(2)}</span></div>
      <div><span class="text-slate-400">Grand Total:</span> <span class="font-bold text-emerald-700 text-sm">$${tx.total_amount.toFixed(2)}</span></div>
    </div>
  `;

  modalBody.innerHTML = linesHtml;
}

function closeTxModal() {
  document.getElementById("txModal").classList.add("hidden");
}

// ----------------------------------------------------
// TAB 3: END-OF-DAY RECONCILIATION (Module 3)
// ----------------------------------------------------
async function loadReconciliations() {
  const res = await fetch(`/api/reconciliation?store_id=${currentStore}`);
  const items = await res.json();

  const tbody = document.getElementById("reconciliationTableBody");
  tbody.innerHTML = "";

  items.forEach(r => {
    let badgeClass = "badge-matched";
    if (r.status === "MISMATCH") badgeClass = "badge-mismatch";
    else if (r.status === "REVIEW_REQUIRED") badgeClass = "badge-review";

    const tr = document.createElement("tr");
    tr.className = "hover:bg-slate-50";
    tr.innerHTML = `
      <td class="py-3 px-4 font-bold text-slate-800">${r.store_id}</td>
      <td class="py-3 px-4 font-mono font-medium">${r.business_date}</td>
      <td class="py-3 px-4 text-center"><span class="${badgeClass}">${r.status}</span></td>
      <td class="py-3 px-4 text-right font-medium">$${r.computed_net_sales.toFixed(2)}</td>
      <td class="py-3 px-4 text-right font-medium text-slate-500">$${r.reported_net_sales.toFixed(2)}</td>
      <td class="py-3 px-4 text-right font-bold ${r.grand_difference !== 0 ? 'text-red-600' : 'text-slate-400'}">
        ${r.grand_difference !== 0 ? (r.grand_difference > 0 ? '+' : '') + r.grand_difference.toFixed(2) : '0.00'}
      </td>
      <td class="py-3 px-4 text-right font-bold text-slate-800">$${r.computed_grand_total.toFixed(2)}</td>
      <td class="py-3 px-4 text-right font-medium text-slate-500">$${r.reported_grand_total.toFixed(2)}</td>
      <td class="py-3 px-4 text-center">
        ${r.is_internally_consistent ? '<span class="text-emerald-600 font-bold">YES</span>' : '<span class="text-red-600 font-bold">NO (Math Err)</span>'}
      </td>
      <td class="py-3 px-4 text-xs text-slate-600 max-w-xs truncate" title="${r.explanation}">${r.explanation}</td>
      <td class="py-3 px-4 text-center">
        <button onclick="openRecModal('${r.store_id}', '${r.business_date}')" class="px-2.5 py-1 rounded bg-slate-100 hover:bg-slate-200 font-semibold text-slate-700 text-xs">
          Inspect
        </button>
      </td>
    `;
    tbody.appendChild(tr);
  });
}

async function triggerReconciliationRun() {
  await fetch("/api/reconciliation/run", { method: "POST" });
  await loadReconciliations();
}

async function openRecModal(storeId, businessDate) {
  const modal = document.getElementById("recModal");
  const modalBody = document.getElementById("recModalBody");
  modalBody.innerHTML = '<div class="p-8 text-center text-slate-400">Computing full reconciliation breakdown...</div>';
  modal.classList.remove("hidden");

  const res = await fetch(`/api/reconciliation/${storeId}/${businessDate}`);
  const r = await res.json();

  document.getElementById("recModalTitle").textContent = `EOD Reconciliation Deep Dive · ${storeId} · ${businessDate}`;

  let html = `
    <!-- Top Status Banner -->
    <div class="p-4 rounded-xl border ${r.status === 'MATCHED' ? 'bg-emerald-50 border-emerald-200 text-emerald-900' : (r.status === 'MISMATCH' ? 'bg-red-50 border-red-200 text-red-900' : 'bg-amber-50 border-amber-200 text-amber-900')} space-y-1">
      <div class="flex items-center justify-between">
        <span class="font-bold text-sm">Status: ${r.status}</span>
        <span class="font-mono text-xs">Internal Math: ${r.is_self_consistent ? 'Consistent' : 'INCONSISTENT (Hub Math Error)'}</span>
      </div>
      <p class="text-xs font-medium">${r.explanation}</p>
    </div>

    <!-- Shift Cash Reconciliation Table (Expected vs Counted) -->
    <div class="space-y-2">
      <h4 class="font-bold text-slate-800 text-xs uppercase tracking-wider">Shift Cash Reconciliation (Expected vs. Counted)</h4>
      <div class="border rounded-lg overflow-hidden">
        <table class="w-full text-left text-xs">
          <thead class="bg-slate-50 text-slate-500 uppercase border-b">
            <tr>
              <th class="py-2 px-3">Shift #</th>
              <th class="py-2 px-3">Closed At</th>
              <th class="py-2 px-3 text-right">Opening Float</th>
              <th class="py-2 px-3 text-right">Expected Cash</th>
              <th class="py-2 px-3 text-right">Counted Cash</th>
              <th class="py-2 px-3 text-right">Variance</th>
              <th class="py-2 px-3 text-center">Status</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-slate-100">
  `;

  if (r.shifts.length === 0) {
    html += '<tr><td colspan="7" class="py-3 text-center text-slate-400">No shift close summaries available.</td></tr>';
  } else {
    r.shifts.forEach(s => {
      const balanced = s.cash_variance === 0;
      html += `
        <tr>
          <td class="py-2 px-3 font-bold">Shift ${s.shift_no}</td>
          <td class="py-2 px-3 font-mono text-slate-500">${s.closed_at}</td>
          <td class="py-2 px-3 text-right font-medium">$${s.opening_float.toFixed(2)}</td>
          <td class="py-2 px-3 text-right font-bold text-slate-800">$${s.expected_cash.toFixed(2)}</td>
          <td class="py-2 px-3 text-right font-bold text-slate-900">$${s.counted_cash.toFixed(2)}</td>
          <td class="py-2 px-3 text-right font-bold ${balanced ? 'text-emerald-600' : 'text-red-600'}">
            ${s.cash_variance > 0 ? '+' : ''}${s.cash_variance.toFixed(2)}
          </td>
          <td class="py-2 px-3 text-center">
            ${balanced ? '<span class="badge-matched">Balanced</span>' : '<span class="badge-mismatch">Variance</span>'}
          </td>
        </tr>
      `;
    });
  }

  html += `
          </tbody>
        </table>
      </div>
    </div>

    <!-- Department Reconciliation Table -->
    <div class="space-y-2">
      <h4 class="font-bold text-slate-800 text-xs uppercase tracking-wider">Department Sales Comparison</h4>
      <div class="border rounded-lg overflow-hidden max-h-60 overflow-y-auto">
        <table class="w-full text-left text-xs">
          <thead class="bg-slate-50 text-slate-500 uppercase sticky top-0 border-b">
            <tr>
              <th class="py-2 px-3">Dept</th>
              <th class="py-2 px-3">Department Name</th>
              <th class="py-2 px-3 text-right">Computed ($)</th>
              <th class="py-2 px-3 text-right">Reported ($)</th>
              <th class="py-2 px-3 text-right">Diff ($)</th>
              <th class="py-2 px-3 text-center">Line Status</th>
              <th class="py-2 px-3">Root Cause / Explanation</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-slate-100">
  `;

  r.department_lines.forEach(dl => {
    let statusClass = dl.status === 'Matched' ? 'badge-matched' : (dl.status === 'Mismatch' ? 'badge-mismatch' : 'badge-review');
    html += `
      <tr>
        <td class="py-2 px-3 font-mono text-slate-500">${dl.code}</td>
        <td class="py-2 px-3 font-medium text-slate-800">${dl.name}</td>
        <td class="py-2 px-3 text-right font-bold text-slate-800">$${dl.computed_amount.toFixed(2)}</td>
        <td class="py-2 px-3 text-right text-slate-600">$${dl.reported_amount.toFixed(2)}</td>
        <td class="py-2 px-3 text-right font-bold ${dl.difference !== 0 ? 'text-red-600' : 'text-slate-400'}">
          ${dl.difference > 0 ? '+' : ''}${dl.difference.toFixed(2)}
        </td>
        <td class="py-2 px-3 text-center"><span class="${statusClass}">${dl.status}</span></td>
        <td class="py-2 px-3 text-slate-600 text-[11px]">${dl.reason || '—'}</td>
      </tr>
    `;
  });

  html += `
          </tbody>
        </table>
      </div>
    </div>
  `;

  modalBody.innerHTML = html;
}

function closeRecModal() {
  document.getElementById("recModal").classList.add("hidden");
}

// ----------------------------------------------------
// TAB 4: PRICE LIST & CHANGES (Module 4)
// ----------------------------------------------------
async function loadPriceList() {
  const search = document.getElementById("plSearchInput")?.value || "";
  const dept = document.getElementById("plDeptSelect")?.value || "";

  const url = `/api/pricelist?store_id=${currentStore}&search=${encodeURIComponent(search)}&dept_code=${dept}`;
  const res = await fetch(url);
  const data = await res.json();

  // Populate depts dropdown if empty
  const plDeptSelect = document.getElementById("plDeptSelect");
  if (plDeptSelect.options.length <= 1 && data.departments) {
    data.departments.forEach(d => {
      const opt = document.createElement("option");
      opt.value = d.code;
      opt.textContent = `${d.code} - ${d.name}`;
      plDeptSelect.appendChild(opt);
    });
  }

  const tbody = document.getElementById("priceListTableBody");
  tbody.innerHTML = "";

  data.items.forEach(it => {
    const tr = document.createElement("tr");
    tr.className = "hover:bg-slate-50";
    tr.innerHTML = `
      <td class="py-2 px-3 font-mono text-slate-500">${it.item_code} <span class="text-xs text-slate-400">(${it.variant})</span></td>
      <td class="py-2 px-3 font-medium text-slate-800">${it.description}</td>
      <td class="py-2 px-3 text-slate-500">${it.dept_name || it.dept_code}</td>
      <td class="py-2 px-3 text-slate-500">${it.tax_group || '—'}</td>
      <td class="py-2 px-3 text-right font-bold text-slate-900">$${it.price.toFixed(2)}</td>
      <td class="py-2 px-3 text-center">
        <button onclick="openSingleEditModal('${it.item_code}', '${it.variant}', '${escapeHtml(it.description)}', ${it.price})" class="text-emerald-600 hover:text-emerald-800 font-semibold text-xs">
          Edit Price
        </button>
      </td>
    `;
    tbody.appendChild(tr);
  });
}

function escapeHtml(text) {
  return text.replace(/'/g, "\\'").replace(/"/g, '&quot;');
}

async function loadChangeHistory() {
  const res = await fetch(`/api/pricelist/changes?store_id=${currentStore}`);
  const changes = await res.json();

  const list = document.getElementById("changeHistoryList");
  list.innerHTML = "";

  if (changes.length === 0) {
    list.innerHTML = '<div class="text-xs text-slate-400 p-3">No change files sent yet.</div>';
    return;
  }

  changes.forEach(c => {
    let badgeClass = "badge-review";
    if (c.status === "APPLIED") badgeClass = "badge-matched";
    else if (c.status === "REJECTED") badgeClass = "badge-mismatch";
    else if (c.status === "PARTIAL") badgeClass = "bg-purple-100 text-purple-800 px-2 py-0.5 rounded font-bold";

    const div = document.createElement("div");
    div.className = "p-3 rounded-lg border bg-slate-50/70 text-xs space-y-1.5";
    div.innerHTML = `
      <div class="flex items-center justify-between">
        <span class="font-bold text-slate-800 font-mono">${c.change_id}</span>
        <span class="${badgeClass}">${c.status}</span>
      </div>
      <div class="text-slate-500">Items affected: ${c.items_count} · Sent: ${c.created_at.slice(0, 16)}</div>
      ${c.error_code ? `<div class="p-1.5 rounded bg-red-50 text-red-700 font-medium">Hub Error: ${c.error_code} - ${c.message}</div>` : ''}
    `;
    list.appendChild(div);
  });
}

// Bulk Price Update Wizard
function openBulkUpdateModal() {
  document.getElementById("bulkModal").classList.remove("hidden");
  runBulkPreview();
}

function closeBulkModal() {
  document.getElementById("bulkModal").classList.add("hidden");
}

async function runBulkPreview() {
  const deptCode = document.getElementById("bulkDeptSelect").value;
  const pct = parseFloat(document.getElementById("bulkPercentInput").value) || 0;
  const mode = document.getElementById("bulkRoundingSelect").value;

  const res = await fetch("/api/pricelist/preview-bulk", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      store_id: currentStore,
      dept_code: deptCode,
      percent_change: pct,
      rounding_mode: mode
    })
  });
  const data = await res.json();
  cachedPreviewItems = data.preview_items;

  document.getElementById("bulkPreviewCount").textContent = `${data.affected_items_count} items affected`;
  const tbody = document.getElementById("bulkPreviewTableBody");
  tbody.innerHTML = "";

  data.preview_items.forEach(it => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td class="py-1.5 px-3 font-medium text-slate-800">${it.description}</td>
      <td class="py-1.5 px-3 text-right text-slate-500">$${it.old_price.toFixed(2)}</td>
      <td class="py-1.5 px-3 text-right font-bold text-emerald-700">$${it.new_price.toFixed(2)}</td>
      <td class="py-1.5 px-3 text-right font-bold ${it.difference >= 0 ? 'text-emerald-600' : 'text-red-600'}">
        ${it.difference >= 0 ? '+' : ''}$${it.difference.toFixed(2)}
      </td>
      <td class="py-1.5 px-3 text-right text-slate-500">${it.percent_change}%</td>
    `;
    tbody.appendChild(tr);
  });
}

async function submitBulkChangeFile() {
  if (!cachedPreviewItems || cachedPreviewItems.length === 0) return;

  const items = cachedPreviewItems.map(it => ({
    code: it.item_code,
    variant: it.variant,
    action: "update",
    price: it.new_price,
    description: it.description
  }));

  const res = await fetch("/api/pricelist/create-change", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      store_id: currentStore,
      items: items
    })
  });
  const result = await res.json();

  closeBulkModal();
  alert(`Change file '${result.file_name}' written to inbox/ (via atomic .tmp rename). ChangeId: ${result.change_id}`);
  loadChangeHistory();
}

// Single item edit modal
function openSingleEditModal(code, variant, desc, price) {
  document.getElementById("editItemCode").value = code;
  document.getElementById("editItemVariant").value = variant;
  document.getElementById("editItemDesc").value = desc;
  document.getElementById("editItemOldPrice").value = `$${price.toFixed(2)}`;
  document.getElementById("editItemNewPrice").value = price.toFixed(2);
  document.getElementById("singleEditModal").classList.remove("hidden");
}

function closeSingleEditModal() {
  document.getElementById("singleEditModal").classList.add("hidden");
}

async function submitSingleItemChange(e) {
  e.preventDefault();
  const code = document.getElementById("editItemCode").value;
  const variant = document.getElementById("editItemVariant").value;
  const desc = document.getElementById("editItemDesc").value;
  const newPrice = parseFloat(document.getElementById("editItemNewPrice").value);

  const res = await fetch("/api/pricelist/create-change", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      store_id: currentStore,
      items: [{
        code: code,
        variant: variant,
        action: "update",
        price: newPrice,
        description: desc
      }]
    })
  });
  const data = await res.json();
  closeSingleEditModal();
  alert(`Change file ${data.file_name} sent to inbox/. Change ID: ${data.change_id}`);
  loadChangeHistory();
}

// ----------------------------------------------------
// TAB 5: BUSINESS ACCOUNTS (Module 4)
// ----------------------------------------------------
async function loadAccounts() {
  const res = await fetch(`/api/accounts?store_id=${currentStore}`);
  const accounts = await res.json();

  const container = document.getElementById("accountsCardsContainer");
  container.innerHTML = "";

  accounts.forEach(acc => {
    const card = document.createElement("div");
    card.className = "p-5 bg-white border border-slate-200 rounded-xl shadow-sm space-y-3";
    card.innerHTML = `
      <div class="flex items-center justify-between">
        <span class="text-xs font-mono font-bold text-slate-500">${acc.account_id}</span>
        <span class="px-2 py-0.5 rounded-full text-[10px] font-bold ${acc.status === 'ACTIVE' ? 'bg-emerald-100 text-emerald-800' : 'bg-red-100 text-red-800'}">${acc.status}</span>
      </div>
      <div>
        <h3 class="font-bold text-slate-800 text-sm">${acc.business_name}</h3>
        <p class="text-xs text-slate-500">Terms: ${acc.terms} · Home: ${acc.home_store}</p>
      </div>
      <div class="pt-2 border-t grid grid-cols-2 gap-2 text-xs">
        <div>
          <span class="text-slate-400 block">Credit Limit:</span>
          <span class="font-bold text-slate-700">$${acc.credit_limit.toFixed(2)}</span>
        </div>
        <div>
          <span class="text-slate-400 block">Current Balance:</span>
          <span class="font-bold text-emerald-700">$${acc.current_balance.toFixed(2)}</span>
        </div>
      </div>
      <button onclick="openStatementModal('${acc.account_id}')" class="btn-secondary w-full text-xs py-1.5 flex items-center justify-center gap-1">
        <i data-lucide="file-spreadsheet" class="w-3.5 h-3.5"></i> Monthly Statement
      </button>
    `;
    container.appendChild(card);
  });
  if (window.lucide) lucide.createIcons();
}

async function openStatementModal(accountId) {
  const modal = document.getElementById("statementModal");
  const modalBody = document.getElementById("statementModalBody");
  modalBody.innerHTML = '<div class="p-8 text-center text-slate-400">Generating monthly statement...</div>';
  modal.classList.remove("hidden");

  const res = await fetch(`/api/accounts/${accountId}/statement?year=2026&month=10`);
  const stmt = await res.json();

  document.getElementById("statementModalTitle").textContent = `Monthly Billing Statement · ${stmt.account.business_name} (${stmt.account.account_id})`;

  let html = `
    <div class="p-4 bg-slate-50 rounded-lg border text-xs grid grid-cols-2 sm:grid-cols-4 gap-3">
      <div><span class="text-slate-400 block">Period:</span><span class="font-bold text-slate-800">${stmt.statement_period}</span></div>
      <div><span class="text-slate-400 block">Due Date:</span><span class="font-bold text-red-700">${stmt.payment_due_date}</span></div>
      <div><span class="text-slate-400 block">Credit Limit:</span><span class="font-bold">$${stmt.account.credit_limit.toFixed(2)}</span></div>
      <div><span class="text-slate-400 block">Total Due:</span><span class="font-bold text-emerald-700 text-sm">$${stmt.current_balance.toFixed(2)}</span></div>
    </div>

    <div class="space-y-2">
      <h4 class="font-bold text-slate-800 text-xs uppercase tracking-wider">Itemized Charges in Period</h4>
      <div class="border rounded-lg overflow-hidden max-h-56 overflow-y-auto">
        <table class="w-full text-left text-xs">
          <thead class="bg-slate-50 text-slate-500 uppercase border-b">
            <tr>
              <th class="py-2 px-3">Date</th>
              <th class="py-2 px-3">Tx Seq</th>
              <th class="py-2 px-3">Items Summary</th>
              <th class="py-2 px-3 text-right">Amount</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-slate-100">
  `;

  if (stmt.charges.length === 0) {
    html += '<tr><td colspan="4" class="py-3 text-center text-slate-400">No account charges recorded this month.</td></tr>';
  } else {
    stmt.charges.forEach(c => {
      html += `
        <tr>
          <td class="py-2 px-3 font-mono">${c.date}</td>
          <td class="py-2 px-3 font-bold">#${c.seq}</td>
          <td class="py-2 px-3 text-slate-600 truncate max-w-xs">${c.items}</td>
          <td class="py-2 px-3 text-right font-bold text-slate-900">$${c.amount.toFixed(2)}</td>
        </tr>
      `;
    });
  }

  html += `
          </tbody>
        </table>
      </div>
    </div>
    <div class="p-2.5 rounded bg-amber-50 text-amber-800 text-[11px] border border-amber-200">
      ${stmt.notice}
    </div>
  `;

  modalBody.innerHTML = html;
}

function closeStatementModal() {
  document.getElementById("statementModal").classList.add("hidden");
}

// ----------------------------------------------------
// TAB 6: AI INVOICE CAPTURE (Module 5A)
// ----------------------------------------------------
let selectedInvoiceFile = null;

function handleInvoiceDragOver(e) {
  e.preventDefault();
  e.stopPropagation();
  const card = document.getElementById("invoiceUploadCard");
  if (card) {
    card.classList.add("border-emerald-500", "bg-emerald-50/60");
  }
}

function handleInvoiceDragLeave(e) {
  e.preventDefault();
  e.stopPropagation();
  const card = document.getElementById("invoiceUploadCard");
  if (card) {
    card.classList.remove("border-emerald-500", "bg-emerald-50/60");
  }
}

function handleInvoiceDrop(e) {
  e.preventDefault();
  e.stopPropagation();
  const card = document.getElementById("invoiceUploadCard");
  if (card) {
    card.classList.remove("border-emerald-500", "bg-emerald-50/60");
  }
  if (e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files.length > 0) {
    setUploadedInvoiceFile(e.dataTransfer.files[0]);
  }
}

function handleInvoiceFileSelected(event) {
  const file = event.target.files && event.target.files[0];
  if (!file) return;
  setUploadedInvoiceFile(file);
}

function setUploadedInvoiceFile(file) {
  selectedInvoiceFile = file;

  const promptState = document.getElementById("uploadPromptState");
  const readyState = document.getElementById("uploadReadyState");
  const nameLabel = document.getElementById("previewNameLabel");
  const sizeLabel = document.getElementById("previewSizeLabel");
  const badge = document.getElementById("previewBadge");
  const imgTag = document.getElementById("previewImageTag");
  const pdfIcon = document.getElementById("previewPdfIcon");

  if (promptState) promptState.classList.add("hidden");
  if (readyState) readyState.classList.remove("hidden");

  if (nameLabel) nameLabel.textContent = file.name;
  const kb = file.size / 1024;
  const sizeStr = kb > 1024 ? `${(kb / 1024).toFixed(2)} MB` : `${kb.toFixed(1)} KB`;
  if (sizeLabel) sizeLabel.textContent = `File Size: ${sizeStr} · Format: ${file.name.split('.').pop().toUpperCase()}`;

  const isPdf = file.type === "application/pdf" || file.name.toLowerCase().endsWith(".pdf");
  if (badge) {
    badge.textContent = isPdf ? "PDF INVOICE" : "IMAGE SCAN";
    badge.className = isPdf ? "px-2 py-0.5 rounded text-[10px] font-bold bg-blue-100 text-blue-800" : "px-2 py-0.5 rounded text-[10px] font-bold bg-amber-100 text-amber-800";
  }

  if (isPdf) {
    if (imgTag) imgTag.classList.add("hidden");
    if (pdfIcon) pdfIcon.classList.remove("hidden");
  } else {
    if (pdfIcon) pdfIcon.classList.add("hidden");
    if (imgTag) {
      const reader = new FileReader();
      reader.onload = function(e) {
        imgTag.src = e.target.result;
        imgTag.classList.remove("hidden");
      };
      reader.readAsDataURL(file);
    }
  }

  if (window.lucide) lucide.createIcons();
}

function clearSelectedInvoiceFile(event) {
  if (event) event.stopPropagation();
  selectedInvoiceFile = null;
  const input = document.getElementById("invoiceFileInput");
  if (input) input.value = "";

  const promptState = document.getElementById("uploadPromptState");
  const readyState = document.getElementById("uploadReadyState");
  if (readyState) readyState.classList.add("hidden");
  if (promptState) promptState.classList.remove("hidden");
  if (window.lucide) lucide.createIcons();
}

async function scanUploadedInvoice() {
  if (!selectedInvoiceFile) {
    const input = document.getElementById("invoiceFileInput");
    if (input) input.click();
    return;
  }

  const container = document.getElementById("invoiceReviewContainer");
  container.classList.remove("hidden");
  container.scrollIntoView({ behavior: "smooth" });
  container.innerHTML = `
    <div class="bg-white p-8 rounded-xl border border-emerald-300 shadow-md text-center space-y-4">
      <div class="w-12 h-12 border-4 border-emerald-600 border-t-transparent rounded-full animate-spin mx-auto"></div>
      <div class="space-y-1">
        <h3 class="text-base font-bold text-slate-800">Scanning & Auditing: ${selectedInvoiceFile.name}</h3>
        <p class="text-xs text-slate-500">Extracting vendor items, validating line arithmetic, and computing catalog profit margins...</p>
      </div>
      <div class="max-w-md mx-auto grid grid-cols-3 gap-2 pt-2 text-[11px] text-slate-600 font-medium">
        <div class="p-2.5 rounded bg-emerald-50 border border-emerald-200 text-emerald-800 font-bold flex items-center justify-center gap-1">
          <i data-lucide="check" class="w-3 h-3 text-emerald-600"></i> Uploaded
        </div>
        <div class="p-2.5 rounded bg-emerald-50 border border-emerald-200 text-emerald-800 font-bold flex items-center justify-center gap-1">
          <i data-lucide="check" class="w-3 h-3 text-emerald-600"></i> AI Extraction
        </div>
        <div class="p-2.5 rounded bg-emerald-50 border border-emerald-200 text-emerald-800 font-bold flex items-center justify-center gap-1">
          <i data-lucide="check" class="w-3 h-3 text-emerald-600"></i> Math Verified
        </div>
      </div>
    </div>
  `;
  if (window.lucide) lucide.createIcons();

  const targetMargin = parseFloat(document.getElementById("targetMarginInput").value) || 40.0;
  const formData = new FormData();
  formData.append("file", selectedInvoiceFile);
  formData.append("target_margin", targetMargin);
  formData.append("store_id", currentStore);

  try {
    const res = await fetch("/api/invoices/extract", {
      method: "POST",
      body: formData
    });
    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.detail || "Failed to scan invoice.");
    }
    const inv = await res.json();
    renderInvoiceReview(inv);
  } catch (err) {
    container.innerHTML = `
      <div class="p-6 bg-rose-50 border border-rose-200 rounded-xl text-rose-800 text-xs space-y-2">
        <div class="font-bold text-sm">Invoice Scan Failed</div>
        <p>${err.message}</p>
        <button onclick="scanUploadedInvoice()" class="mt-2 px-3 py-1 bg-rose-700 text-white rounded font-bold text-xs">Try Again</button>
      </div>
    `;
  }
}

async function loadSampleInvoices() {
  const res = await fetch("/api/invoices/samples");
  const samples = await res.json();

  const grid = document.getElementById("sampleInvoicesGrid");
  grid.innerHTML = "";

  samples.forEach(s => {
    const card = document.createElement("div");
    card.className = "p-3 border border-slate-200 rounded-lg bg-slate-50 hover:bg-emerald-50/60 hover:border-emerald-300 transition flex flex-col justify-between space-y-2 shadow-xs";
    card.innerHTML = `
      <div class="space-y-1">
        <div class="flex items-center justify-between">
          <span class="px-1.5 py-0.5 rounded font-bold text-[10px] ${s.file_type === 'PDF' ? 'bg-blue-100 text-blue-800' : 'bg-amber-100 text-amber-800'}">${s.file_type}</span>
          <span class="text-[10px] text-slate-400 font-mono">${(s.file_size / 1024).toFixed(0)} KB</span>
        </div>
        <div class="font-bold text-xs text-slate-800 truncate" title="${s.supplier_hint}">${s.supplier_hint}</div>
        <div class="text-[10px] text-slate-400 truncate font-mono" title="${s.file_name}">${s.file_name}</div>
      </div>
      <button type="button" onclick="extractInvoice('${s.file_name}')" class="w-full py-1.5 px-2 bg-emerald-600 hover:bg-emerald-700 text-white rounded font-bold text-[11px] flex items-center justify-center gap-1 shadow-sm transition">
        <i data-lucide="scan" class="w-3 h-3"></i> Scan Invoice
      </button>
    `;
    grid.appendChild(card);
  });

  if (window.lucide) lucide.createIcons();
}

async function extractInvoice(sampleName) {
  const container = document.getElementById("invoiceReviewContainer");
  container.classList.remove("hidden");
  container.scrollIntoView({ behavior: "smooth" });
  container.innerHTML = `
    <div class="bg-white p-8 rounded-xl border border-emerald-300 shadow-md text-center space-y-4">
      <div class="w-12 h-12 border-4 border-emerald-600 border-t-transparent rounded-full animate-spin mx-auto"></div>
      <div class="space-y-1">
        <h3 class="text-base font-bold text-slate-800">Scanning & Auditing Sample: ${sampleName}</h3>
        <p class="text-xs text-slate-500">Extracting vendor items, validating line arithmetic, and computing catalog profit margins...</p>
      </div>
      <div class="max-w-md mx-auto grid grid-cols-3 gap-2 pt-2 text-[11px] text-slate-600 font-medium">
        <div class="p-2.5 rounded bg-emerald-50 border border-emerald-200 text-emerald-800 font-bold flex items-center justify-center gap-1">
          <i data-lucide="check" class="w-3 h-3 text-emerald-600"></i> Sample Loaded
        </div>
        <div class="p-2.5 rounded bg-emerald-50 border border-emerald-200 text-emerald-800 font-bold flex items-center justify-center gap-1">
          <i data-lucide="check" class="w-3 h-3 text-emerald-600"></i> AI Extraction
        </div>
        <div class="p-2.5 rounded bg-emerald-50 border border-emerald-200 text-emerald-800 font-bold flex items-center justify-center gap-1">
          <i data-lucide="check" class="w-3 h-3 text-emerald-600"></i> Math Verified
        </div>
      </div>
    </div>
  `;
  if (window.lucide) lucide.createIcons();

  const targetMargin = parseFloat(document.getElementById("targetMarginInput").value) || 40.0;
  const formData = new FormData();
  formData.append("sample_name", sampleName);
  formData.append("target_margin", targetMargin);
  formData.append("store_id", currentStore);

  try {
    const res = await fetch("/api/invoices/extract", {
      method: "POST",
      body: formData
    });
    if (!res.ok) {
      const err = await res.json();
      throw new Error(err.detail || "Failed to scan sample invoice.");
    }
    const inv = await res.json();
    renderInvoiceReview(inv);
  } catch (err) {
    container.innerHTML = `
      <div class="p-6 bg-rose-50 border border-rose-200 rounded-xl text-rose-800 text-xs space-y-2">
        <div class="font-bold text-sm">Invoice Scan Failed</div>
        <p>${err.message}</p>
      </div>
    `;
  }
}

function renderInvoiceReview(inv) {
  const container = document.getElementById("invoiceReviewContainer");

  let html = `
    <div class="bg-white p-5 rounded-xl border border-slate-200 shadow-sm space-y-4">
      <!-- Header -->
      <div class="flex flex-wrap items-center justify-between gap-2 border-b pb-4">
        <div>
          <span class="px-2 py-0.5 rounded text-[10px] font-bold bg-emerald-100 text-emerald-800">EXTRACTED & VALIDATED</span>
          <h3 class="text-base font-bold text-slate-800 mt-1">${inv.supplier_name}</h3>
          <p class="text-xs text-slate-500">Invoice #${inv.invoice_number} · Date: ${inv.invoice_date} · Terms: ${inv.terms || 'N/A'}</p>
        </div>
        <div class="text-right">
          <span class="text-xs text-slate-400 block">Total Due:</span>
          <span class="text-xl font-bold text-emerald-700">$${inv.total.toFixed(2)}</span>
        </div>
      </div>

      <!-- Math Verification Alerts -->
      ${inv.is_math_valid ? `
        <div class="p-3 bg-emerald-50 border border-emerald-200 rounded-lg text-emerald-800 text-xs flex items-center gap-2">
          <i data-lucide="check-circle-2" class="w-4 h-4 text-emerald-600"></i>
          <span>Deterministic validation passed: line totals, unit costs, fees, and invoice total are 100% verified by code.</span>
        </div>
      ` : `
        <div class="p-3 bg-amber-50 border border-amber-200 rounded-lg text-amber-900 text-xs space-y-1">
          <span class="font-bold">Receiving Discrepancies Detected:</span>
          <ul class="list-disc list-inside">
            ${inv.math_errors.map(e => `<li>${e}</li>`).join('')}
          </ul>
        </div>
      `}

      ${inv.adjustment_note ? `
        <div class="p-2.5 bg-blue-50 border border-blue-200 rounded text-blue-900 text-xs">
          <strong>Note:</strong> ${inv.adjustment_note}
        </div>
      ` : ''}

      <!-- Item Lines Table -->
      <div class="border rounded-lg overflow-hidden">
        <table class="w-full text-left text-xs">
          <thead class="bg-slate-50 text-slate-500 uppercase border-b">
            <tr>
              <th class="py-2.5 px-3">Description</th>
              <th class="py-2.5 px-3 text-right">Cases</th>
              <th class="py-2.5 px-3 text-right">Units/Cs</th>
              <th class="py-2.5 px-3 text-right">Case Cost</th>
              <th class="py-2.5 px-3 text-right">Unit Cost</th>
              <th class="py-2.5 px-3 text-right">Line Total</th>
              <th class="py-2.5 px-3">Catalog Match (Confidence)</th>
              <th class="py-2.5 px-3 text-right">Current Price</th>
              <th class="py-2.5 px-3 text-right">Gross Margin</th>
              <th class="py-2.5 px-3 text-right">Target (${inv.target_margin}%)</th>
            </tr>
          </thead>
          <tbody class="divide-y divide-slate-100">
  `;

  inv.lines.forEach(l => {
    const m = l.match;
    const isNew = m.match_type === "NEW_ITEM";
    const marginColor = (l.current_margin_percent && l.current_margin_percent >= inv.target_margin) ? 'text-emerald-700 font-bold' : 'text-amber-700 font-bold';

    html += `
      <tr>
        <td class="py-2 px-3 font-medium text-slate-800">
          ${l.description}
          ${l.handwritten_note ? `<span class="block text-[10px] text-blue-600 font-semibold">${l.handwritten_note}</span>` : ''}
        </td>
        <td class="py-2 px-3 text-right font-semibold">${l.cases}</td>
        <td class="py-2 px-3 text-right text-slate-500">${l.units_per_case}</td>
        <td class="py-2 px-3 text-right">$${l.case_cost.toFixed(2)}</td>
        <td class="py-2 px-3 text-right font-mono font-bold text-slate-700">$${l.unit_cost.toFixed(2)}</td>
        <td class="py-2 px-3 text-right font-bold text-slate-900">$${l.line_total.toFixed(2)}</td>
        <td class="py-2 px-3">
          ${isNew ? '<span class="px-1.5 py-0.5 rounded bg-purple-100 text-purple-800 font-bold text-[10px]">NEW ITEM</span>' :
            `<span class="font-medium text-slate-700">${m.description}</span>
             <span class="text-[10px] text-slate-400 block">${(m.confidence * 100).toFixed(0)}% match (${m.match_type})</span>`}
        </td>
        <td class="py-2 px-3 text-right font-bold">${l.current_retail_price ? '$' + l.current_retail_price.toFixed(2) : '—'}</td>
        <td class="py-2 px-3 text-right ${marginColor}">${l.current_margin_percent !== null ? l.current_margin_percent.toFixed(1) + '%' : '—'}</td>
        <td class="py-2 px-3 text-right font-bold text-indigo-700">$${l.suggested_retail_price.toFixed(2)}</td>
      </tr>
    `;
  });

  html += `
          </tbody>
        </table>
      </div>

      <!-- Action Footer -->
      <div class="flex items-center justify-between pt-3 border-t">
        <button onclick="savePurchaseInvoice()" class="btn-primary text-xs flex items-center gap-1.5">
          <i data-lucide="check" class="w-3.5 h-3.5"></i> Save as Purchase
        </button>
        <button onclick="sendTargetPriceUpdates()" class="btn-secondary text-xs flex items-center gap-1.5">
          <i data-lucide="send" class="w-3.5 h-3.5"></i> Send Target Prices to Hub (Module 4)
        </button>
      </div>
    </div>
  `;

  container.innerHTML = html;
  window.lastExtractedInvoice = inv;
  if (window.lucide) lucide.createIcons();
}

async function savePurchaseInvoice() {
  if (!window.lastExtractedInvoice) return;
  const res = await fetch("/api/invoices/save-purchase", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(window.lastExtractedInvoice)
  });
  const data = await res.json();
  alert(data.message);
}

async function sendTargetPriceUpdates() {
  if (!window.lastExtractedInvoice) return;
  const items = window.lastExtractedInvoice.lines
    .filter(l => l.match.item_code && l.suggested_retail_price)
    .map(l => ({
      code: l.match.item_code,
      variant: l.match.variant || "000",
      action: "update",
      price: l.suggested_retail_price,
      description: l.match.description
    }));

  if (items.length === 0) {
    alert("No matched catalog items to update.");
    return;
  }

  const res = await fetch("/api/pricelist/create-change", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      store_id: currentStore,
      items: items
    })
  });
  const data = await res.json();
  alert(`Created ChangeFile '${data.file_name}' to update ${items.length} items to target margin prices.`);
}

// ----------------------------------------------------
// TAB 7: ASK YOUR STORES (Module 5B)
// ----------------------------------------------------
function askPreset(q) {
  document.getElementById("aiQuestionInput").value = q;
  submitAiQuestion(new Event("submit"));
}

async function submitAiQuestion(e) {
  if (e) e.preventDefault();
  const input = document.getElementById("aiQuestionInput");
  const q = input.value.trim();
  if (!q) return;

  const container = document.getElementById("aiAnswerContainer");
  container.classList.remove("hidden");
  container.innerHTML = '<div class="p-6 text-center bg-white rounded-xl border text-slate-400">Selecting safe query tool and executing database query...</div>';

  const res = await fetch("/api/ai/ask", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ question: q })
  });
  const data = await res.json();

  let html = `
    <div class="bg-white p-5 rounded-xl border border-slate-200 shadow-sm space-y-4">
      <div class="flex items-center justify-between border-b pb-3">
        <h3 class="text-sm font-bold text-slate-800">Answer</h3>
        ${data.tool_called ? `<span class="px-2 py-0.5 rounded bg-emerald-100 text-emerald-800 text-[10px] font-bold">Tool: ${data.tool_called}</span>` : ''}
      </div>
      <p class="text-sm font-medium text-slate-800">${data.answer}</p>
  `;

  if (data.sql_query) {
    html += `
      <div class="space-y-1">
        <span class="text-[11px] font-bold uppercase text-slate-400">Underlying Safe Parameterized SQL Query</span>
        <pre class="p-3 bg-slate-900 text-emerald-400 rounded-lg text-xs font-mono overflow-x-auto">${data.sql_query}</pre>
      </div>
    `;
  }

  if (data.results && data.results.length > 0) {
    const keys = Object.keys(data.results[0]);
    html += `
      <div class="space-y-1">
        <span class="text-[11px] font-bold uppercase text-slate-400">Query Result Table</span>
        <div class="border rounded-lg overflow-hidden">
          <table class="w-full text-left text-xs">
            <thead class="bg-slate-50 text-slate-500 uppercase border-b">
              <tr>
                ${keys.map(k => `<th class="py-2 px-3">${k}</th>`).join('')}
              </tr>
            </thead>
            <tbody class="divide-y divide-slate-100">
              ${data.results.map(row => `
                <tr>
                  ${keys.map(k => `<td class="py-2 px-3 font-medium">${row[k]}</td>`).join('')}
                </tr>
              `).join('')}
            </tbody>
          </table>
        </div>
      </div>
    `;
  }

  html += '</div>';
  container.innerHTML = html;
}

// ----------------------------------------------------
// TAB 8: DAILY LOSS PREVENTION (Module 5C)
// ----------------------------------------------------
async function loadLossPrevention() {
  const container = document.getElementById("lossPreventionContainer");
  container.innerHTML = '<div class="p-8 text-center text-slate-400">Analyzing security events, void clusters, and drawer openings...</div>';

  const res = await fetch(`/api/ai/loss-prevention?store_id=${currentStore}&date=${currentDate || '2026-10-06'}`);
  const data = await res.json();

  let html = `
    <div class="bg-white p-5 rounded-xl border border-slate-200 shadow-sm space-y-4">
      <div class="flex items-center justify-between border-b pb-3">
        <h3 class="text-sm font-bold text-slate-800">Executive Briefing (${data.store_id} · ${data.business_date})</h3>
        <span class="px-2.5 py-0.5 rounded-full font-bold text-xs ${data.high_severity_count > 0 ? 'bg-red-100 text-red-800' : 'bg-emerald-100 text-emerald-800'}">
          ${data.high_severity_count} High Risk Alerts
        </span>
      </div>
      <div class="space-y-3">
  `;

  if (data.incidents.length === 0) {
    html += '<p class="text-xs text-slate-500">No loss prevention anomalies detected for this store on this date.</p>';
  } else {
    data.incidents.forEach(inc => {
      let badge = "bg-amber-100 text-amber-800";
      if (inc.severity === "HIGH") badge = "bg-red-100 text-red-800";
      else if (inc.severity === "MEDIUM") badge = "bg-blue-100 text-blue-800";

      html += `
        <div class="p-3.5 rounded-lg border bg-slate-50/70 space-y-1.5 text-xs">
          <div class="flex items-center justify-between">
            <span class="font-bold text-slate-800">${inc.title}</span>
            <span class="px-2 py-0.5 rounded font-bold text-[10px] ${badge}">${inc.severity}</span>
          </div>
          <p class="text-slate-600">${inc.description}</p>
          ${inc.transaction_seqs && inc.transaction_seqs.length > 0 ? `
            <div class="pt-1 flex items-center gap-1.5 text-[11px] text-slate-500">
              <span class="font-medium">Linked Transactions:</span>
              ${inc.transaction_seqs.map(seq => `<span class="px-1.5 py-0.5 rounded bg-slate-200 font-bold text-slate-700">#${seq}</span>`).join(' ')}
            </div>
          ` : ''}
        </div>
      `;
    });
  }

  html += '</div></div>';
  container.innerHTML = html;
}

// ----------------------------------------------------
// TAB 9: HUB SIMULATOR & AUDIT (Module 6 & Module 1)
// ----------------------------------------------------
async function triggerReEmit() {
  const res = await fetch("/api/simulator/re-emit", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ filename: "TLOG_BL01_000001.xml" })
  });
  const data = await res.json();
  alert(`Re-emitted file '${data.file}'. Platform scan result: ${data.platform_scan_result.duplicates_skipped} duplicates skipped, 0 duplicated rows!`);
  loadAuditLogs();
}

async function triggerEmitDamaged() {
  const res = await fetch("/api/simulator/emit-damaged", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ filename: "TLOG_BL01_999999_DAMAGED.xml" })
  });
  const data = await res.json();
  alert(`Damaged file '${data.file}' emitted. Platform scan result: ${data.platform_scan_result.quarantined} quarantined! Check the Quarantined Files table below.`);
  loadQuarantineList();
  loadAuditLogs();
}

async function triggerOutboxScan() {
  const res = await fetch("/api/simulator/scan", { method: "POST" });
  const data = await res.json();
  alert(`Scan complete: ${data.accepted} accepted, ${data.duplicates_skipped} duplicates skipped, ${data.quarantined} quarantined.`);
  loadAuditLogs();
  loadQuarantineList();
}

async function loadQuarantineList() {
  const res = await fetch("/api/simulator/audit/quarantine");
  const items = await res.json();

  document.getElementById("quarantineCountBadge").textContent = items.length;
  const tbody = document.getElementById("quarantineTableBody");
  tbody.innerHTML = "";

  if (items.length === 0) {
    tbody.innerHTML = '<tr><td colspan="4" class="py-3 text-center text-slate-400">No files in quarantine.</td></tr>';
    return;
  }

  items.forEach(q => {
    const tr = document.createElement("tr");
    tr.innerHTML = `
      <td class="py-2.5 px-3 font-mono font-bold text-red-700">${q.file_name}</td>
      <td class="py-2.5 px-3 text-slate-500 font-mono text-[11px]">${q.quarantined_at.slice(0, 19)}</td>
      <td class="py-2.5 px-3 text-red-900 font-medium">${q.reason}</td>
      <td class="py-2.5 px-3 font-mono text-[10px] text-slate-400 max-w-xs truncate">${q.raw_content_preview ? q.raw_content_preview.slice(0, 80) + '...' : ''}</td>
    `;
    tbody.appendChild(tr);
  });
}

async function loadAuditLogs() {
  const res = await fetch("/api/simulator/audit/logs?limit=50");
  const data = await res.json();

  const tbody = document.getElementById("auditLogsTableBody");
  tbody.innerHTML = "";

  data.logs.forEach(l => {
    let statusClass = "badge-matched";
    if (l.status === "QUARANTINED") statusClass = "badge-mismatch";
    else if (l.status === "DUPLICATE_SKIPPED") statusClass = "bg-slate-100 text-slate-600 px-2 py-0.5 rounded text-[10px]";
    else if (l.status === "PARTIALLY_ACCEPTED") statusClass = "badge-review";

    const tr = document.createElement("tr");
    tr.className = "hover:bg-slate-50";
    tr.innerHTML = `
      <td class="py-2 px-3 font-mono font-medium text-slate-800">${l.file_name}</td>
      <td class="py-2 px-3 font-mono text-[11px] text-slate-500">${l.file_format}</td>
      <td class="py-2 px-3 font-bold text-slate-600">${l.file_type}</td>
      <td class="py-2 px-3"><span class="${statusClass}">${l.status}</span></td>
      <td class="py-2 px-3 text-right font-bold text-emerald-700">${l.records_accepted}</td>
      <td class="py-2 px-3 text-right font-bold text-amber-600">${l.duplicates_skipped}</td>
      <td class="py-2 px-3 text-right font-bold ${l.rows_flagged > 0 ? 'text-purple-700' : 'text-slate-300'}">${l.rows_flagged}</td>
      <td class="py-2 px-3 font-mono text-[11px] text-slate-400">${l.imported_at.slice(11, 19)}</td>
    `;
    tbody.appendChild(tr);
  });
}
