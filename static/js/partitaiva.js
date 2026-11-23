// ── PARTITA IVA STATE ─────────────────────────────────────────────────────────
const pivaState = {
    groups: [],
    activeGroupId: null,
    activities: [],
    activeActivityId: null,
    year: null,
    years: [],
    params: {},
    activity: null,
    invoices: [],
    expenses: [],
    payments: [],
    accruals: [],
    deadlines: [],
    summary: null,
    family: null,
    subTab: 'cruscotto'
};

const PIVA_SUB_TABS = ['cruscotto', 'ricavi', 'spese', 'fiscale', 'scadenze', 'scenari'];
const PIVA_REGIME_LABELS = { forfettario: 'Forfettario', ordinario: 'Ordinario', altro: 'Altro' };

let pivaCharts = { monthly: null, clients: null, categories: null, family: null };

function syncPivaTheme() {
    const tab = document.getElementById('tab-partitaiva');
    if (!tab) return;
    const isDark = document.body.classList.contains('dark-theme') ||
                   document.documentElement.getAttribute('data-theme') === 'dark';
    tab.classList.toggle('dark-theme', isDark);
    tab.classList.toggle('light-theme', !isDark);
}

function pivaMoney(v) {
    return '€ ' + (Number(v) || 0).toLocaleString('it-IT', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
}

function pivaNumber(v, digits = 1) {
    return (Number(v) || 0).toLocaleString('it-IT', { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

function pivaEsc(text) {
    if (text === null || text === undefined) return '';
    return String(text)
        .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;').replace(/'/g, '&#039;');
}

async function pivaFetch(url, options) {
    const res = await fetch(url, options);
    if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        throw new Error(data.errore || 'Errore di rete.');
    }
    return res.json();
}

// ── GRUPPI ────────────────────────────────────────────────────────────────────
async function loadPivaGroups(selectId = null) {
    pivaState.groups = await pivaFetch('/api/piva/groups');
    const sel = document.getElementById('select-piva-group');
    if (!sel) return;
    sel.innerHTML = '';
    pivaState.groups.forEach(g => {
        const opt = document.createElement('option');
        opt.value = g.id;
        opt.textContent = g.name;
        sel.appendChild(opt);
    });
    if (pivaState.groups.length === 0) {
        const created = await pivaFetch('/api/piva/groups', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name: 'Famiglia' })
        });
        await loadPivaGroups(created.id);
        return;
    }
    const saved = parseInt(localStorage.getItem('activePivaGroupId'));
    if (selectId && pivaState.groups.some(g => g.id === selectId)) pivaState.activeGroupId = selectId;
    else if (saved && pivaState.groups.some(g => g.id === saved)) pivaState.activeGroupId = saved;
    else pivaState.activeGroupId = pivaState.groups[0].id;
    localStorage.setItem('activePivaGroupId', pivaState.activeGroupId);
    sel.value = pivaState.activeGroupId;
}

window.cambiaGruppoPiva = async function () {
    pivaState.activeGroupId = parseInt(document.getElementById('select-piva-group').value);
    localStorage.setItem('activePivaGroupId', pivaState.activeGroupId);
    pivaState.activeActivityId = null;
    await window.caricaDatiPiva();
};

window.nuovoGruppoPiva = async function () {
    const nome = prompt('Nome nuovo gruppo Partita IVA:');
    if (!nome || !nome.trim()) return;
    const group = await pivaFetch('/api/piva/groups', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: nome.trim() })
    });
    await loadPivaGroups(group.id);
    pivaState.activeActivityId = null;
    await window.caricaDatiPiva();
};

window.rinominaGruppoPiva = async function () {
    if (!pivaState.activeGroupId) return;
    const sel = document.getElementById('select-piva-group');
    const cur = sel.options[sel.selectedIndex]?.text || '';
    const nome = prompt('Nuovo nome:', cur);
    if (!nome || !nome.trim() || nome.trim() === cur) return;
    await pivaFetch(`/api/piva/groups/${pivaState.activeGroupId}`, {
        method: 'PUT', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ name: nome.trim() })
    });
    await loadPivaGroups(pivaState.activeGroupId);
};

window.eliminaGruppoPiva = async function () {
    if (!pivaState.activeGroupId) return;
    const sel = document.getElementById('select-piva-group');
    const cur = sel.options[sel.selectedIndex]?.text || '';
    if (!confirm(`Eliminare il gruppo "${cur}" e tutte le attività e i documenti associati?`)) return;
    await pivaFetch(`/api/piva/groups/${pivaState.activeGroupId}`, { method: 'DELETE' });
    localStorage.removeItem('activePivaGroupId');
    pivaState.activeGroupId = null;
    pivaState.activeActivityId = null;
    await loadPivaGroups();
    await window.caricaDatiPiva();
};

// ── ATTIVITÀ ──────────────────────────────────────────────────────────────────
async function loadPivaActivities(selectId = null) {
    if (!pivaState.activeGroupId) return;
    pivaState.activities = await pivaFetch(`/api/piva/groups/${pivaState.activeGroupId}/activities`);
    const sel = document.getElementById('active-piva-activity-select');
    if (sel) {
        sel.innerHTML = '';
        if (pivaState.activities.length === 0) {
            const opt = document.createElement('option');
            opt.value = '';
            opt.textContent = window.Translations?.noActivitiesRegistered || 'Nessuna attività';
            sel.appendChild(opt);
        }
        pivaState.activities.forEach(a => {
            const opt = document.createElement('option');
            opt.value = a.id;
            opt.textContent = `${a.name} (${PIVA_REGIME_LABELS[a.regime] || a.regime})`;
            sel.appendChild(opt);
        });
    }
    if (pivaState.activities.length === 0) {
        pivaState.activeActivityId = null;
        return;
    }
    const saved = localStorage.getItem('activePivaActivityId');
    if (selectId && pivaState.activities.some(a => a.id === selectId)) pivaState.activeActivityId = selectId;
    else if (saved && pivaState.activities.some(a => a.id === saved)) pivaState.activeActivityId = saved;
    else pivaState.activeActivityId = pivaState.activities[0].id;
    localStorage.setItem('activePivaActivityId', pivaState.activeActivityId);
    if (sel) sel.value = pivaState.activeActivityId;
}

window.handlePivaActivityChange = async function (e) {
    pivaState.activeActivityId = e.target.value || null;
    localStorage.setItem('activePivaActivityId', pivaState.activeActivityId || '');
    await window.caricaDatiPiva();
};

window.handlePivaYearChange = async function (e) {
    pivaState.year = parseInt(e.target.value) || new Date().getFullYear();
    localStorage.setItem('activePivaYear', pivaState.year);
    await window.caricaDatiPiva();
};

function renderPivaYearSelect() {
    const sel = document.getElementById('piva-year-select');
    if (!sel) return;
    const years = pivaState.years.length ? pivaState.years : [new Date().getFullYear()];
    if (!years.includes(pivaState.year)) years.unshift(pivaState.year);
    sel.innerHTML = '';
    years.forEach(y => {
        const opt = document.createElement('option');
        opt.value = y;
        opt.textContent = y;
        sel.appendChild(opt);
    });
    sel.value = pivaState.year;
}

// ── CARICAMENTO ───────────────────────────────────────────────────────────────
window.caricaDatiPiva = async function () {
    syncPivaTheme();
    if (!pivaState.activeGroupId) await loadPivaGroups();
    if (!pivaState.activeGroupId) return;
    await loadPivaActivities(pivaState.activeActivityId);

    const savedYear = parseInt(localStorage.getItem('activePivaYear'));
    if (savedYear && !pivaState.year) pivaState.year = savedYear;
    if (!pivaState.year) pivaState.year = new Date().getFullYear();

    if (!pivaState.activeActivityId) {
        pivaState.activity = null;
        pivaState.invoices = [];
        pivaState.expenses = [];
        pivaState.payments = [];
        pivaState.accruals = [];
        pivaState.deadlines = [];
        pivaState.summary = null;
        renderPivaYearSelect();
        renderPivaEverything();
        await loadPivaFamilySummary();
        return;
    }

    const data = await pivaFetch(`/api/piva/activities/${pivaState.activeActivityId}/data`);
    pivaState.activity = data.activity;
    pivaState.invoices = data.invoices;
    pivaState.expenses = data.expenses;
    pivaState.payments = data.payments;
    pivaState.accruals = data.accruals;
    pivaState.deadlines = data.deadlines;

    const summaryData = await pivaFetch(`/api/piva/activities/${pivaState.activeActivityId}/summary?year=${pivaState.year}`);
    pivaState.summary = summaryData.summary;
    pivaState.params = summaryData.params;
    pivaState.years = summaryData.years;
    renderPivaYearSelect();
    renderPivaParamsForm();
    renderPivaEverything();
    await loadPivaFamilySummary();
};

async function loadPivaFamilySummary() {
    try {
        pivaState.family = await pivaFetch(`/api/piva/family_summary?year=${pivaState.year}`);
    } catch (e) {
        pivaState.family = null;
    }
    const mini = document.getElementById('piva-family-summary-mini');
    const family = pivaState.family;
    if (mini) {
        mini.innerHTML = family
            ? `<div>Stipendi: <strong>${pivaMoney(family.salaries_net)}</strong></div>
               <div>P.IVA: <strong>${pivaMoney(family.activities_net)}</strong></div>
               <div>Totale: <strong>${pivaMoney(family.total_net)}</strong></div>
               <div>Quota variabile: <strong>${pivaNumber(family.variable_share_pct)}%</strong></div>`
            : '';
    }
    renderPivaFamilyChart();
}

// ── SUB-TAB ───────────────────────────────────────────────────────────────────
window.switchPivaSubTab = function (tab, event) {
    if (event) event.preventDefault();
    if (!PIVA_SUB_TABS.includes(tab)) return;
    pivaState.subTab = tab;
    document.querySelectorAll('#tab-partitaiva [data-piva-tab]').forEach(el => {
        el.classList.toggle('active', el.getAttribute('data-piva-tab') === tab);
    });
    document.querySelectorAll('#tab-partitaiva .piva-tab-content').forEach(el => {
        el.classList.toggle('active', el.id === `piva-tab-${tab}`);
    });
};

// ── RENDER ────────────────────────────────────────────────────────────────────
function renderPivaEverything() {
    renderPivaDashboard();
    renderPivaInvoicesTable();
    renderPivaExpensesTable();
    renderPivaPaymentsTable();
    renderPivaAccrualsTable();
    renderPivaDeadlinesTable();
    renderPivaSummaryTable();
}

function renderPivaDashboard() {
    const summary = pivaState.summary;
    const activity = pivaState.activity;
    const title = document.getElementById('piva-dashboard-title');
    if (title) {
        title.textContent = activity
            ? `${activity.name} — ${pivaState.year}`
            : (window.Translations?.noActivitiesRegistered || 'Nessuna attività');
    }

    const set = (id, value) => { const el = document.getElementById(id); if (el) el.textContent = value; };
    const setSub = (id, value) => { const el = document.getElementById(id); if (el) el.innerHTML = value; };

    if (!summary) {
        ['kpi-piva-revenue', 'kpi-piva-threshold', 'kpi-piva-load', 'kpi-piva-gap', 'kpi-piva-net', 'kpi-piva-cash']
            .forEach(id => set(id, '—'));
        ['kpi-piva-revenue-sub', 'kpi-piva-threshold-sub', 'kpi-piva-load-sub', 'kpi-piva-gap-sub',
         'kpi-piva-net-sub', 'kpi-piva-cash-sub'].forEach(id => setSub(id, ''));
        const body = document.getElementById('piva-dashboard-deadlines-body');
        if (body) body.innerHTML = '<tr><td colspan="4" style="text-align:center;color:var(--text-muted);padding:20px;">—</td></tr>';
        return;
    }

    set('kpi-piva-revenue', pivaMoney(summary.revenue.collected));
    setSub('kpi-piva-revenue-sub',
        `Emessi ${pivaMoney(summary.revenue.issued)} · anno prec. ${pivaMoney(summary.revenue.previous_year_collected)}`);

    set('kpi-piva-threshold', `${pivaNumber(summary.thresholds.progress_pct)}%`);
    setSub('kpi-piva-threshold-sub', `Soglia ${pivaMoney(summary.thresholds.threshold)}`);

    set('kpi-piva-load', pivaMoney(summary.accrual.fiscal_load));
    setSub('kpi-piva-load-sub', `Imposta ${pivaMoney(summary.income.tax_due)} · contributi ${pivaMoney(summary.contributions.due)}`);

    set('kpi-piva-gap', pivaMoney(summary.accrual.gap));
    setSub('kpi-piva-gap-sub', `Accantonato ${pivaMoney(summary.accrual.accrued)}`);

    set('kpi-piva-net', pivaMoney(summary.net.net));
    setSub('kpi-piva-net-sub', `Netto mensile ${pivaMoney(summary.net.net_monthly)} · margine ${pivaNumber(summary.net.margin_pct)}%`);

    set('kpi-piva-cash', pivaMoney(summary.accrual.cash_available));
    setSub('kpi-piva-cash-sub', `Aliquota di carico ${pivaNumber(summary.accrual.effective_rate_pct)}%`);

    const bar = document.getElementById('piva-threshold-bar');
    if (bar) {
        const pct = Math.min(100, Math.max(0, summary.thresholds.progress_pct || 0));
        bar.style.width = `${pct}%`;
        bar.classList.toggle('danger', summary.thresholds.progress_pct >= 95);
        bar.classList.toggle('warn', summary.thresholds.progress_pct >= 85 && summary.thresholds.progress_pct < 95);
    }
    set('piva-threshold-target',
        `Soglia ${pivaMoney(summary.thresholds.threshold)} · uscita immediata ${pivaMoney(summary.thresholds.immediate_threshold)}`);
    set('piva-threshold-remaining', pivaMoney(summary.thresholds.remaining));
    set('piva-threshold-avg3', pivaMoney(summary.thresholds.average_monthly_recent));
    set('piva-threshold-required', pivaMoney(summary.thresholds.required_monthly));
    set('piva-threshold-projection', pivaMoney(summary.thresholds.projection));

    const alerts = document.getElementById('piva-threshold-alerts');
    if (alerts) {
        const chips = summary.thresholds.alerts.map(a =>
            `<span class="piva-chip ${a.reached ? 'reached' : ''}">${pivaNumber(a.level, 0)}% — ${pivaMoney(a.amount)}</span>`);
        if (summary.thresholds.immediate_exit_reached) {
            chips.push(`<span class="piva-chip reached">Soglia di uscita immediata superata</span>`);
        }
        alerts.innerHTML = chips.join('');
    }

    const body = document.getElementById('piva-dashboard-deadlines-body');
    if (body) {
        const upcoming = pivaState.deadlines
            .filter(d => (d.stato || '') === 'da_pagare')
            .sort((a, b) => (a.data || '').localeCompare(b.data || ''))
            .slice(0, 6);
        body.innerHTML = upcoming.length
            ? upcoming.map(d => `
                <tr>
                    <td>${pivaEsc(d.data)}</td>
                    <td>${pivaEsc(d.descrizione)}</td>
                    <td style="text-align:right;">${pivaMoney(d.importo)}</td>
                    <td><span class="badge badge-${pivaEsc(d.stato)}">${pivaEsc(d.stato)}</span></td>
                </tr>`).join('')
            : '<tr><td colspan="4" style="text-align:center;color:var(--text-muted);padding:20px;">Nessuna scadenza.</td></tr>';
    }

    renderPivaCharts();
}

function pivaExpensesByMonth() {
    const totals = {};
    pivaState.expenses.forEach(e => {
        const year = parseInt(String(e.data || '').slice(0, 4));
        if (year !== pivaState.year) return;
        const month = String(e.data || '').slice(5, 7);
        if (!month) return;
        totals[month] = (totals[month] || 0) + (Number(e.importo) || 0);
    });
    return totals;
}

function renderPivaCharts() {
    const summary = pivaState.summary;
    if (!summary || typeof Chart === 'undefined') return;

    const months = Object.keys(summary.revenue.by_month).sort();
    const labels = months.map(m => `${m}/${String(pivaState.year).slice(2)}`);
    const expensesByMonth = pivaExpensesByMonth();
    const collected = months.map(m => summary.revenue.by_month[m]);
    const expenses = months.map(m => expensesByMonth[m] || 0);
    const net = months.map((m, i) => collected[i] - expenses[i]);

    if (pivaCharts.monthly) pivaCharts.monthly.destroy();
    const monthlyCtx = document.getElementById('chart-piva-monthly');
    if (monthlyCtx) {
        pivaCharts.monthly = new Chart(monthlyCtx, {
            type: 'bar',
            data: {
                labels,
                datasets: [
                    { label: 'Incassato', data: collected, backgroundColor: '#10b981' },
                    { label: 'Spese', data: expenses, backgroundColor: '#ef4444' },
                    { label: 'Netto', data: net, type: 'line', borderColor: '#0ea5e9', backgroundColor: '#0ea5e9', tension: 0.3 }
                ]
            },
            options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { position: 'bottom' } } }
        });
    }

    const clients = Object.entries(summary.revenue.by_client).slice(0, 8);
    if (pivaCharts.clients) pivaCharts.clients.destroy();
    const clientsCtx = document.getElementById('chart-piva-clients');
    if (clientsCtx) {
        pivaCharts.clients = new Chart(clientsCtx, {
            type: 'doughnut',
            data: {
                labels: clients.map(c => c[0]),
                datasets: [{ data: clients.map(c => c[1]), backgroundColor: ['#10b981', '#3b82f6', '#f59e0b', '#ef4444', '#8b5cf6', '#14b8a6', '#ec4899', '#64748b'] }]
            },
            options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { position: 'bottom' } } }
        });
    }

    const categories = Object.entries(summary.revenue.by_category).slice(0, 8);
    if (pivaCharts.categories) pivaCharts.categories.destroy();
    const categoriesCtx = document.getElementById('chart-piva-categories');
    if (categoriesCtx) {
        pivaCharts.categories = new Chart(categoriesCtx, {
            type: 'bar',
            data: {
                labels: categories.map(c => c[0]),
                datasets: [{ label: 'Incassato', data: categories.map(c => c[1]), backgroundColor: '#3b82f6' }]
            },
            options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { display: false } } }
        });
    }

    renderPivaFamilyChart();
}

function renderPivaFamilyChart() {
    if (typeof Chart === 'undefined') return;
    const family = pivaState.family;
    const ctx = document.getElementById('chart-piva-family');
    if (!ctx) return;
    if (pivaCharts.family) pivaCharts.family.destroy();
    if (!family) return;
    pivaCharts.family = new Chart(ctx, {
        type: 'doughnut',
        data: {
            labels: ['Stipendi', 'Partita IVA'],
            datasets: [{ data: [family.salaries_net, family.activities_net], backgroundColor: ['#3b82f6', '#10b981'] }]
        },
        options: { responsive: true, maintainAspectRatio: false, plugins: { legend: { position: 'bottom' } } }
    });
}

// ── FATTURE / RICAVI ─────────────────────────────────────────────────────────
function pivaInvoiceTotal() {
    const value = (id) => parseFloat(document.getElementById(id)?.value) || 0;
    return value('piva-invoice-imponibile') + value('piva-invoice-rivalsa')
        + value('piva-invoice-iva') + value('piva-invoice-bollo');
}

window.updatePivaInvoiceTotalPreview = function () {
    const el = document.getElementById('piva-invoice-total-preview');
    if (el) el.textContent = pivaMoney(pivaInvoiceTotal());
};

window.syncPivaInvoiceStatus = function () {
    const incasso = document.getElementById('piva-invoice-incasso');
    const stato = document.getElementById('piva-invoice-stato');
    if (incasso && stato && incasso.value && stato.value === 'emessa') stato.value = 'incassata';
};

window.resetPivaInvoiceForm = function () {
    const form = document.getElementById('piva-invoice-form');
    if (form) form.reset();
    document.getElementById('piva-invoice-id').value = '';
    document.getElementById('piva-invoice-imponibile').value = '0';
    document.getElementById('piva-invoice-rivalsa').value = '0';
    document.getElementById('piva-invoice-iva').value = '0';
    document.getElementById('piva-invoice-bollo').value = '0';
    document.getElementById('piva-invoice-form-title').textContent = window.Translations?.newDocument || 'Nuovo documento';
    window.updatePivaInvoiceTotalPreview();
};

window.handlePivaInvoiceSubmit = async function (event) {
    event.preventDefault();
    if (!pivaState.activeActivityId) return;
    const id = document.getElementById('piva-invoice-id').value;
    const body = {
        numero: document.getElementById('piva-invoice-numero').value,
        data_emissione: document.getElementById('piva-invoice-emissione').value,
        cliente: document.getElementById('piva-invoice-cliente').value,
        imponibile: parseFloat(document.getElementById('piva-invoice-imponibile').value) || 0,
        rivalsa: parseFloat(document.getElementById('piva-invoice-rivalsa').value) || 0,
        iva: parseFloat(document.getElementById('piva-invoice-iva').value) || 0,
        bollo: parseFloat(document.getElementById('piva-invoice-bollo').value) || 0,
        data_incasso: document.getElementById('piva-invoice-incasso').value,
        stato: document.getElementById('piva-invoice-stato').value,
        categoria: document.getElementById('piva-invoice-categoria').value,
        notes: document.getElementById('piva-invoice-notes').value
    };
    try {
        if (id) await pivaFetch(`/api/piva/records/invoices/${id}`, {
            method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
        });
        else await pivaFetch(`/api/piva/activities/${pivaState.activeActivityId}/invoices`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
        });
        window.resetPivaInvoiceForm();
        await window.caricaDatiPiva();
    } catch (e) {
        alert(e.message);
    }
};

window.editPivaInvoice = function (id) {
    const inv = pivaState.invoices.find(i => i.id === id);
    if (!inv) return;
    document.getElementById('piva-invoice-id').value = inv.id;
    document.getElementById('piva-invoice-numero').value = inv.numero || '';
    document.getElementById('piva-invoice-emissione').value = inv.data_emissione || '';
    document.getElementById('piva-invoice-cliente').value = inv.cliente || '';
    document.getElementById('piva-invoice-imponibile').value = inv.imponibile || 0;
    document.getElementById('piva-invoice-rivalsa').value = inv.rivalsa || 0;
    document.getElementById('piva-invoice-iva').value = inv.iva || 0;
    document.getElementById('piva-invoice-bollo').value = inv.bollo || 0;
    document.getElementById('piva-invoice-incasso').value = inv.data_incasso || '';
    document.getElementById('piva-invoice-stato').value = inv.stato || 'emessa';
    document.getElementById('piva-invoice-categoria').value = inv.categoria || '';
    document.getElementById('piva-invoice-notes').value = inv.notes || '';
    document.getElementById('piva-invoice-form-title').textContent = window.Translations?.editDocument || 'Modifica documento';
    window.updatePivaInvoiceTotalPreview();
};

window.deletePivaInvoice = async function (id) {
    if (!confirm('Eliminare questo documento?')) return;
    await pivaFetch(`/api/piva/records/invoices/${id}`, { method: 'DELETE' });
    await window.caricaDatiPiva();
};

function renderPivaInvoicesTable() {
    const body = document.getElementById('piva-invoices-table-body');
    if (!body) return;
    const rows = pivaState.invoices.filter(i => String(i.data_emissione || '').startsWith(String(pivaState.year)));
    body.innerHTML = rows.length ? rows.map(i => `
        <tr>
            <td>${pivaEsc(i.numero)}</td>
            <td>${pivaEsc(i.data_emissione)}</td>
            <td>${pivaEsc(i.cliente)}</td>
            <td style="text-align:right;">${pivaMoney(i.totale)}</td>
            <td>${pivaEsc(i.data_incasso) || '—'}</td>
            <td><span class="badge badge-${pivaEsc(i.stato)}">${pivaEsc(i.stato)}</span></td>
            <td style="text-align:center;white-space:nowrap;">
                <button class="icon-btn" onclick="window.editPivaInvoice('${i.id}')" title="Modifica">✏️</button>
                <button class="icon-btn btn-delete" onclick="window.deletePivaInvoice('${i.id}')" title="Elimina">🗑️</button>
            </td>
        </tr>`).join('')
        : `<tr><td colspan="7" style="text-align:center;color:var(--text-muted);padding:20px;">${window.Translations?.noItems || 'Nessun elemento.'}</td></tr>`;

    const receivables = document.getElementById('piva-receivables-table-body');
    if (!receivables) return;
    const open = pivaState.summary ? pivaState.summary.revenue.open_receivables : [];
    receivables.innerHTML = open.length ? open.map(r => `
        <tr>
            <td>${pivaEsc(r.numero)}</td>
            <td>${pivaEsc(r.cliente)}</td>
            <td>${pivaEsc(r.data_emissione)}</td>
            <td style="text-align:right;">${pivaMoney(r.totale)}</td>
            <td style="text-align:right;">${r.days_overdue}</td>
        </tr>`).join('')
        : `<tr><td colspan="5" style="text-align:center;color:var(--text-muted);padding:20px;">${window.Translations?.noItems || 'Nessun elemento.'}</td></tr>`;
}

// ── SPESE ─────────────────────────────────────────────────────────────────────
window.resetPivaExpenseForm = function () {
    const form = document.getElementById('piva-expense-form');
    if (form) form.reset();
    document.getElementById('piva-expense-id').value = '';
    document.getElementById('piva-expense-importo').value = '0';
    document.getElementById('piva-expense-deducibile').value = '0';
};

window.handlePivaExpenseSubmit = async function (event) {
    event.preventDefault();
    if (!pivaState.activeActivityId) return;
    const id = document.getElementById('piva-expense-id').value;
    const body = {
        data: document.getElementById('piva-expense-data').value,
        importo: parseFloat(document.getElementById('piva-expense-importo').value) || 0,
        fornitore: document.getElementById('piva-expense-fornitore').value,
        categoria: document.getElementById('piva-expense-categoria').value,
        deducibile_pct: parseFloat(document.getElementById('piva-expense-deducibile').value) || 0,
        ricorrente: document.getElementById('piva-expense-ricorrente').value,
        notes: document.getElementById('piva-expense-notes').value
    };
    try {
        if (id) await pivaFetch(`/api/piva/records/expenses/${id}`, {
            method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
        });
        else await pivaFetch(`/api/piva/activities/${pivaState.activeActivityId}/expenses`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
        });
        window.resetPivaExpenseForm();
        await window.caricaDatiPiva();
    } catch (e) {
        alert(e.message);
    }
};

window.editPivaExpense = function (id) {
    const exp = pivaState.expenses.find(e => e.id === id);
    if (!exp) return;
    document.getElementById('piva-expense-id').value = exp.id;
    document.getElementById('piva-expense-data').value = exp.data || '';
    document.getElementById('piva-expense-importo').value = exp.importo || 0;
    document.getElementById('piva-expense-fornitore').value = exp.fornitore || '';
    document.getElementById('piva-expense-categoria').value = exp.categoria || '';
    document.getElementById('piva-expense-deducibile').value = exp.deducibile_pct || 0;
    document.getElementById('piva-expense-ricorrente').value = exp.ricorrente || '';
    document.getElementById('piva-expense-notes').value = exp.notes || '';
};

window.deletePivaExpense = async function (id) {
    if (!confirm('Eliminare questa spesa?')) return;
    await pivaFetch(`/api/piva/records/expenses/${id}`, { method: 'DELETE' });
    await window.caricaDatiPiva();
};

function renderPivaExpensesTable() {
    const body = document.getElementById('piva-expenses-table-body');
    if (!body) return;
    const rows = pivaState.expenses.filter(e => String(e.data || '').startsWith(String(pivaState.year)));
    body.innerHTML = rows.length ? rows.map(e => `
        <tr>
            <td>${pivaEsc(e.data)}</td>
            <td>${pivaEsc(e.fornitore)}</td>
            <td>${pivaEsc(e.categoria)}</td>
            <td style="text-align:right;">${pivaMoney(e.importo)}</td>
            <td style="text-align:right;">${pivaNumber(e.deducibile_pct)}%</td>
            <td>${pivaEsc(e.ricorrente) || '—'}</td>
            <td style="text-align:center;white-space:nowrap;">
                <button class="icon-btn" onclick="window.editPivaExpense('${e.id}')" title="Modifica">✏️</button>
                <button class="icon-btn btn-delete" onclick="window.deletePivaExpense('${e.id}')" title="Elimina">🗑️</button>
            </td>
        </tr>`).join('')
        : `<tr><td colspan="7" style="text-align:center;color:var(--text-muted);padding:20px;">${window.Translations?.noExpenses || 'Nessuna spesa.'}</td></tr>`;
}

// ── PARAMETRI ─────────────────────────────────────────────────────────────────
function renderPivaParamsForm() {
    document.querySelectorAll('#tab-partitaiva .piva-param').forEach(input => {
        const key = input.id.replace('piva-param-', '');
        const value = pivaState.params ? pivaState.params[key] : undefined;
        input.value = value === undefined || value === null ? '' : value;
    });
    const label = document.getElementById('piva-params-year-label');
    if (label) label.textContent = `Parametri validi per l'anno ${pivaState.year}.`;
}

window.savePivaParams = async function () {
    if (!pivaState.activeActivityId) return;
    const params = {};
    document.querySelectorAll('#tab-partitaiva .piva-param').forEach(input => {
        const key = input.id.replace('piva-param-', '');
        params[key] = input.getAttribute('data-kind') === 'number'
            ? (parseFloat(input.value) || 0)
            : input.value;
    });
    try {
        pivaState.params = await pivaFetch(`/api/piva/activities/${pivaState.activeActivityId}/params`, {
            method: 'PUT', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ year: pivaState.year, params })
        });
        await window.caricaDatiPiva();
    } catch (e) {
        alert(e.message);
    }
};

// ── PAGAMENTI ─────────────────────────────────────────────────────────────────
window.resetPivaPaymentForm = function () {
    const form = document.getElementById('piva-payment-form');
    if (form) form.reset();
    document.getElementById('piva-payment-id').value = '';
    document.getElementById('piva-payment-importo').value = '0';
};

window.handlePivaPaymentSubmit = async function (event) {
    event.preventDefault();
    if (!pivaState.activeActivityId) return;
    const id = document.getElementById('piva-payment-id').value;
    const body = {
        data: document.getElementById('piva-payment-data').value,
        importo: parseFloat(document.getElementById('piva-payment-importo').value) || 0,
        tipo: document.getElementById('piva-payment-tipo').value,
        periodo: document.getElementById('piva-payment-periodo').value,
        stato: document.getElementById('piva-payment-stato').value,
        notes: document.getElementById('piva-payment-notes').value
    };
    try {
        if (id) await pivaFetch(`/api/piva/records/payments/${id}`, {
            method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
        });
        else await pivaFetch(`/api/piva/activities/${pivaState.activeActivityId}/payments`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
        });
        window.resetPivaPaymentForm();
        await window.caricaDatiPiva();
    } catch (e) {
        alert(e.message);
    }
};

window.editPivaPayment = function (id) {
    const p = pivaState.payments.find(x => x.id === id);
    if (!p) return;
    document.getElementById('piva-payment-id').value = p.id;
    document.getElementById('piva-payment-data').value = p.data || '';
    document.getElementById('piva-payment-importo').value = p.importo || 0;
    document.getElementById('piva-payment-tipo').value = p.tipo || 'altro';
    document.getElementById('piva-payment-periodo').value = p.periodo || 'anno';
    document.getElementById('piva-payment-stato').value = p.stato || 'da_pagare';
    document.getElementById('piva-payment-notes').value = p.notes || '';
};

window.deletePivaPayment = async function (id) {
    if (!confirm('Eliminare questo pagamento?')) return;
    await pivaFetch(`/api/piva/records/payments/${id}`, { method: 'DELETE' });
    await window.caricaDatiPiva();
};

function renderPivaPaymentsTable() {
    const body = document.getElementById('piva-payments-table-body');
    if (!body) return;
    const rows = pivaState.payments.filter(p => String(p.data || '').startsWith(String(pivaState.year)));
    body.innerHTML = rows.length ? rows.map(p => `
        <tr>
            <td>${pivaEsc(p.data)}</td>
            <td>${pivaEsc(p.tipo)}</td>
            <td>${pivaEsc(p.periodo)}</td>
            <td style="text-align:right;">${pivaMoney(p.importo)}</td>
            <td><span class="badge badge-${pivaEsc(p.stato)}">${pivaEsc(p.stato)}</span></td>
            <td style="text-align:center;white-space:nowrap;">
                <button class="icon-btn" onclick="window.editPivaPayment('${p.id}')" title="Modifica">✏️</button>
                <button class="icon-btn btn-delete" onclick="window.deletePivaPayment('${p.id}')" title="Elimina">🗑️</button>
            </td>
        </tr>`).join('')
        : `<tr><td colspan="6" style="text-align:center;color:var(--text-muted);padding:20px;">${window.Translations?.noPayments || 'Nessun pagamento registrato.'}</td></tr>`;
}

// ── ACCANTONAMENTI ────────────────────────────────────────────────────────────
window.resetPivaAccrualForm = function () {
    const form = document.getElementById('piva-accrual-form');
    if (form) form.reset();
    document.getElementById('piva-accrual-id').value = '';
    document.getElementById('piva-accrual-importo').value = '0';
};

window.handlePivaAccrualSubmit = async function (event) {
    event.preventDefault();
    if (!pivaState.activeActivityId) return;
    const id = document.getElementById('piva-accrual-id').value;
    const body = {
        data: document.getElementById('piva-accrual-data').value,
        importo: parseFloat(document.getElementById('piva-accrual-importo').value) || 0,
        destination: document.getElementById('piva-accrual-destination').value,
        notes: document.getElementById('piva-accrual-notes').value
    };
    try {
        if (id) await pivaFetch(`/api/piva/records/accruals/${id}`, {
            method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
        });
        else await pivaFetch(`/api/piva/activities/${pivaState.activeActivityId}/accruals`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
        });
        window.resetPivaAccrualForm();
        await window.caricaDatiPiva();
    } catch (e) {
        alert(e.message);
    }
};

window.deletePivaAccrual = async function (id) {
    if (!confirm('Eliminare questo accantonamento?')) return;
    await pivaFetch(`/api/piva/records/accruals/${id}`, { method: 'DELETE' });
    await window.caricaDatiPiva();
};

function renderPivaAccrualsTable() {
    const body = document.getElementById('piva-accruals-table-body');
    if (!body) return;
    const rows = pivaState.accruals.filter(a => String(a.data || '').startsWith(String(pivaState.year)));
    body.innerHTML = rows.length ? rows.map(a => `
        <tr>
            <td>${pivaEsc(a.data)}</td>
            <td style="text-align:right;">${pivaMoney(a.importo)}</td>
            <td>${pivaEsc(a.destination)}</td>
            <td style="text-align:center;">
                <button class="icon-btn btn-delete" onclick="window.deletePivaAccrual('${a.id}')" title="Elimina">🗑️</button>
            </td>
        </tr>`).join('')
        : `<tr><td colspan="4" style="text-align:center;color:var(--text-muted);padding:20px;">${window.Translations?.noItems || 'Nessun elemento.'}</td></tr>`;
}

// ── SCADENZE ──────────────────────────────────────────────────────────────────
window.generatePivaDeadlines = async function () {
    if (!pivaState.activeActivityId) return;
    try {
        const result = await pivaFetch(`/api/piva/activities/${pivaState.activeActivityId}/generate_deadlines`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ year: pivaState.year })
        });
        alert(`${result.created} scadenze stimate generate.`);
        await window.caricaDatiPiva();
    } catch (e) {
        alert(e.message);
    }
};

window.openPivaDeadlineModal = function (id = null) {
    const modal = document.getElementById('piva-deadline-modal');
    const title = document.getElementById('piva-deadline-modal-title');
    document.getElementById('piva-deadline-edit-id').value = '';
    if (id) {
        const deadline = pivaState.deadlines.find(d => d.id === id);
        if (!deadline) return;
        document.getElementById('piva-deadline-edit-id').value = deadline.id;
        document.getElementById('piva-deadline-data').value = deadline.data || '';
        document.getElementById('piva-deadline-descrizione').value = deadline.descrizione || '';
        document.getElementById('piva-deadline-importo').value = deadline.importo || 0;
        document.getElementById('piva-deadline-stato').value = deadline.stato || 'da_pagare';
        document.getElementById('piva-deadline-reminder').value = deadline.reminder || '';
        if (title) title.textContent = 'Modifica scadenza';
    } else {
        document.getElementById('piva-deadline-data').value = '';
        document.getElementById('piva-deadline-descrizione').value = '';
        document.getElementById('piva-deadline-importo').value = '0';
        document.getElementById('piva-deadline-stato').value = 'da_pagare';
        document.getElementById('piva-deadline-reminder').value = '';
        if (title) title.textContent = 'Scadenza manuale';
    }
    if (modal) modal.classList.add('open');
};

window.closePivaDeadlineModal = function () {
    const modal = document.getElementById('piva-deadline-modal');
    if (modal) modal.classList.remove('open');
};

window.handlePivaDeadlineSubmit = async function (event) {
    event.preventDefault();
    if (!pivaState.activeActivityId) return;
    const id = document.getElementById('piva-deadline-edit-id').value;
    const body = {
        data: document.getElementById('piva-deadline-data').value,
        descrizione: document.getElementById('piva-deadline-descrizione').value,
        importo: parseFloat(document.getElementById('piva-deadline-importo').value) || 0,
        stato: document.getElementById('piva-deadline-stato').value,
        reminder: document.getElementById('piva-deadline-reminder').value
    };
    try {
        if (id) await pivaFetch(`/api/piva/records/deadlines/${id}`, {
            method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
        });
        else await pivaFetch(`/api/piva/activities/${pivaState.activeActivityId}/deadlines`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
        });
        window.closePivaDeadlineModal();
        await window.caricaDatiPiva();
    } catch (e) {
        alert(e.message);
    }
};

window.deletePivaDeadline = async function (id) {
    if (!confirm('Eliminare questa scadenza?')) return;
    await pivaFetch(`/api/piva/records/deadlines/${id}`, { method: 'DELETE' });
    await window.caricaDatiPiva();
};

function renderPivaDeadlinesTable() {
    const body = document.getElementById('piva-deadlines-table-body');
    if (!body) return;
    const rows = [...pivaState.deadlines].sort((a, b) => (a.data || '').localeCompare(b.data || ''));
    body.innerHTML = rows.length ? rows.map(d => `
        <tr>
            <td>${pivaEsc(d.data)}</td>
            <td>${pivaEsc(d.descrizione)}${d.generated ? ' <span class="piva-muted">(stimata)</span>' : ''}</td>
            <td style="text-align:right;">${pivaMoney(d.importo)}</td>
            <td><span class="badge badge-${pivaEsc(d.stato)}">${pivaEsc(d.stato)}</span></td>
            <td>${pivaEsc(d.reminder) || '—'}</td>
            <td style="text-align:center;white-space:nowrap;">
                <button class="icon-btn" onclick="window.openPivaDeadlineModal('${d.id}')" title="Modifica">✏️</button>
                <button class="icon-btn btn-delete" onclick="window.deletePivaDeadline('${d.id}')" title="Elimina">🗑️</button>
            </td>
        </tr>`).join('')
        : `<tr><td colspan="6" style="text-align:center;color:var(--text-muted);padding:20px;">${window.Translations?.noEventsRegistered || 'Nessun elemento.'}</td></tr>`;
}

// ── SCENARI ED EXPORT ─────────────────────────────────────────────────────────
window.runPivaSimulation = async function (event) {
    event.preventDefault();
    if (!pivaState.activeActivityId) return;
    const result = document.getElementById('piva-simulation-result');
    try {
        const summary = await pivaFetch(`/api/piva/activities/${pivaState.activeActivityId}/simulate`, {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                year: pivaState.year,
                amount: parseFloat(document.getElementById('piva-sim-amount').value) || 0,
                data_incasso: document.getElementById('piva-sim-date').value
            })
        });
        if (result) {
            result.innerHTML = `
                <div>Ricavi rilevanti: <strong>${pivaMoney(summary.revenue.relevant)}</strong></div>
                <div>Avanzamento soglia: <strong>${pivaNumber(summary.thresholds.progress_pct)}%</strong></div>
                <div>Imposta stimata: <strong>${pivaMoney(summary.income.tax_due)}</strong></div>
                <div>Contributi stimati: <strong>${pivaMoney(summary.contributions.due)}</strong></div>
                <div>Netto stimato: <strong>${pivaMoney(summary.net.net)}</strong></div>`;
        }
    } catch (e) {
        alert(e.message);
    }
};

window.exportPivaDataset = function (dataset) {
    if (!pivaState.activeActivityId) return;
    window.location.href = `/api/piva/activities/${pivaState.activeActivityId}/export?dataset=${dataset}&year=${pivaState.year}`;
};

function renderPivaSummaryTable() {
    const body = document.getElementById('piva-summary-table-body');
    if (!body) return;
    const s = pivaState.summary;
    if (!s) {
        body.innerHTML = `<tr><td colspan="3" style="text-align:center;color:var(--text-muted);padding:20px;">${window.Translations?.noData || 'Nessun dato disponibile.'}</td></tr>`;
        return;
    }
    const rows = [
        ['Ricavi', 'Incassati', s.revenue.collected],
        ['Ricavi', 'Emessi', s.revenue.issued],
        ['Ricavi', 'Crediti aperti', s.revenue.open_receivables_total],
        ['Soglie', 'Avanzamento %', s.thresholds.progress_pct],
        ['Soglie', 'Proiezione fine anno', s.thresholds.projection],
        ['Reddito', 'Reddito lordo', s.income.gross_income],
        ['Reddito', 'Base imponibile', s.income.tax_base],
        ['Imposta', 'Dovuta', s.income.tax_due],
        ['Contributi', 'Dovuti', s.contributions.due],
        ['Contributi', 'Versati', s.contributions.paid],
        ['Contributi', 'Residuo', s.contributions.remaining],
        ['Acconti', 'Acconto dovuto', s.advances.due],
        ['Acconti', 'Saldo', s.advances.balance_due],
        ['Accantonamento', 'Carico stimato', s.accrual.fiscal_load],
        ['Accantonamento', 'Gap', s.accrual.gap],
        ['Netto', 'Netto stimato', s.net.net],
        ['Netto', 'Netto mensile', s.net.net_monthly]
    ];
    body.innerHTML = rows.map(r => `
        <tr>
            <td>${pivaEsc(r[0])}</td>
            <td>${pivaEsc(r[1])}</td>
            <td style="text-align:right;">${typeof r[2] === 'number' ? pivaMoney(r[2]) : pivaEsc(r[2])}</td>
        </tr>`).join('');
}

// ── MODAL ATTIVITÀ ────────────────────────────────────────────────────────────
window.openPivaActivityModal = function (id = null) {
    const modal = document.getElementById('piva-activity-modal');
    const title = document.getElementById('piva-activity-modal-title');
    document.getElementById('piva-activity-edit-id').value = '';
    if (id) {
        const activity = pivaState.activities.find(a => a.id === id);
        if (!activity) return;
        document.getElementById('piva-activity-edit-id').value = activity.id;
        document.getElementById('piva-activity-name').value = activity.name || '';
        document.getElementById('piva-activity-holder').value = activity.holder || '';
        document.getElementById('piva-activity-regime').value = activity.regime || 'forfettario';
        document.getElementById('piva-activity-ateco').value = activity.ateco_code || '';
        document.getElementById('piva-activity-opened').value = activity.opened_on || '';
        document.getElementById('piva-activity-active').checked = !!activity.active;
        document.getElementById('piva-activity-notes').value = activity.notes || '';
        if (title) title.textContent = 'Modifica attività';
    } else {
        document.getElementById('piva-activity-form').reset();
        document.getElementById('piva-activity-active').checked = true;
        if (title) title.textContent = 'Nuova attività';
    }
    if (modal) modal.classList.add('open');
};

window.closePivaActivityModal = function () {
    const modal = document.getElementById('piva-activity-modal');
    if (modal) modal.classList.remove('open');
};

window.handlePivaActivitySubmit = async function (event) {
    event.preventDefault();
    if (!pivaState.activeGroupId) return;
    const id = document.getElementById('piva-activity-edit-id').value;
    const body = {
        name: document.getElementById('piva-activity-name').value,
        holder: document.getElementById('piva-activity-holder').value,
        regime: document.getElementById('piva-activity-regime').value,
        ateco_code: document.getElementById('piva-activity-ateco').value,
        opened_on: document.getElementById('piva-activity-opened').value,
        active: document.getElementById('piva-activity-active').checked,
        notes: document.getElementById('piva-activity-notes').value,
        year: pivaState.year
    };
    try {
        const saved = id
            ? await pivaFetch(`/api/piva/activities/${id}`, {
                method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
            })
            : await pivaFetch(`/api/piva/groups/${pivaState.activeGroupId}/activities`, {
                method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body)
            });
        window.closePivaActivityModal();
        pivaState.activeActivityId = saved.id;
        localStorage.setItem('activePivaActivityId', saved.id);
        await window.caricaDatiPiva();
    } catch (e) {
        alert(e.message);
    }
};
