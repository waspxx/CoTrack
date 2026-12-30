// Panoramica: patrimonio netto nel tempo e riepilogo per il 730
let overviewChart = null;
let overviewAccounts = [];

const OVERVIEW_SERIES = [
    { key: 'cash', label: () => window.Translations.cash, color: '#257de0' },
    { key: 'investments', label: () => window.Translations.investments, color: '#f47230' },
    { key: 'pension', label: () => window.Translations.pensionFund, color: '#00b894' },
    { key: 'debt', label: () => window.Translations.debts, color: '#9ca3af', sign: -1 }
];

const formatEuroIntero = (v) => new Intl.NumberFormat('it-IT', { style: 'currency', currency: 'EUR', maximumFractionDigits: 0 }).format(v);
const formatDataIt = (iso) => iso.split('-').reverse().join('/');
const formatMese = (mese) => new Date(mese + '-01T00:00:00').toLocaleDateString(document.documentElement.lang, { month: 'short', year: 'numeric' });

window.caricaDatiPanoramica = async function () {
    const res = await fetch('/api/overview/net_worth');
    if (!res.ok) return;
    const data = await res.json();
    const ultimo = data.months.length - 1;

    ['net_worth', 'cash', 'investments', 'pension', 'debt'].forEach(key => {
        document.getElementById('overview-' + key).innerText = formatEuroIntero(data[key][ultimo]);
        const aggiornato = data.updated[key];
        document.getElementById('overview-' + key + '-sub').innerText = aggiornato ? `${window.Translations.updatedTo} ${formatDataIt(aggiornato)}` : '';
    });
    if (ultimo >= 12) {
        const delta = data.net_worth[ultimo] - data.net_worth[ultimo - 12];
        const sub = document.getElementById('overview-net_worth-sub');
        sub.innerText = `${delta >= 0 ? '▲ +' : '▼ '}${formatEuroIntero(delta)} ${window.Translations.in12Months}`;
        sub.style.color = delta >= 0 ? '#006c10' : '#dc3545';
    }

    disegnaGraficoPanoramica(data);

    document.getElementById('overview-months').innerHTML = data.months.map((mese, i) => `<tr><td>${formatMese(mese)}</td>`
        + ['cash', 'investments', 'pension', 'debt', 'net_worth'].map(key => `<td>${formatEuro(data[key][i])}</td>`).join('') + '</tr>').reverse().join('');

    overviewAccounts = data.accounts;
    document.getElementById('overview-accounts').innerHTML = data.accounts.map((a, i) => `<tr style="${a.included ? '' : 'opacity: 0.5;'}">
        <td><label style="font: inherit; margin: 0; cursor: pointer;"><input type="checkbox" ${a.included ? 'checked' : ''} onchange="window.includiContoPanoramica(${i}, this.checked)"> ${escapeHtml(a.account)}</label></td>
        <td>${escapeHtml(a.wallet)}</td><td>${formatEuro(a.balance)}</td></tr>`).join('') || `<tr><td colspan="3">${window.Translations.noData}</td></tr>`;

    const selectAnno = document.getElementById('overview-tax-year');
    if (!selectAnno.options.length) {
        const oggi = new Date();
        for (let anno = oggi.getFullYear(); anno >= parseInt(data.months[0]); anno--) selectAnno.add(new Option(anno, anno));
        // Fino a settembre si dichiara l'anno precedente
        if (oggi.getMonth() < 9 && selectAnno.options.length > 1) selectAnno.selectedIndex = 1;
    }
    window.carica730();
};

function disegnaGraficoPanoramica(data) {
    if (overviewChart) overviewChart.destroy();
    overviewChart = new Chart(document.getElementById('overview-chart'), {
        type: 'bar',
        data: {
            labels: data.months.map(formatMese),
            datasets: [
                { type: 'line', label: window.Translations.netWorth, data: data.net_worth, borderColor: '#191919', backgroundColor: '#191919', borderWidth: 2, pointRadius: 0, pointHoverRadius: 4 },
                ...OVERVIEW_SERIES.map(s => ({
                    label: s.label(), data: data[s.key].map(v => v * (s.sign || 1)), backgroundColor: s.color,
                    borderColor: '#ffffff', borderWidth: { top: 1 }, borderSkipped: false, maxBarThickness: 24
                }))
            ]
        },
        options: {
            responsive: true, maintainAspectRatio: false,
            interaction: { mode: 'index', intersect: false },
            plugins: {
                legend: { position: 'bottom', labels: { boxWidth: 12 } },
                tooltip: { callbacks: { label: (ctx) => `${ctx.dataset.label}: ${formatEuro(ctx.raw)}` } }
            },
            scales: {
                x: { stacked: true, grid: { display: false }, ticks: { maxTicksLimit: 12, maxRotation: 0 } },
                y: { stacked: true, grid: { color: (ctx) => ctx.tick.value === 0 ? '#c2c2c2' : '#e7e7e7' }, ticks: { maxTicksLimit: 8, callback: (v) => formatEuroIntero(v) } }
            }
        }
    });
}

window.includiContoPanoramica = async function (index, incluso) {
    const conto = overviewAccounts[index];
    await fetch('/api/wallet/account_config?wallet_id=' + conto.wallet_id, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ account: conto.account, in_net_worth: incluso })
    });
    window.caricaDatiPanoramica();
};

window.carica730 = async function () {
    const res = await fetch('/api/overview/tax_return?year=' + document.getElementById('overview-tax-year').value);
    if (!res.ok) return;
    const { items } = await res.json();
    document.getElementById('overview-tax-items').innerHTML = items.map(v => `<tr><td>${escapeHtml(v.label)}</td><td>${escapeHtml(v.rule)}</td>
        <td>${v.benefit === null ? '–' : formatEuro(v.benefit)}</td><td><strong>${formatEuro(v.amount)}</strong></td></tr>`).join('');
    document.getElementById('overview-tax-details').innerHTML = items.filter(v => v.transactions.length).map(v => `
        <details class="spiegazione-metriche"><summary>${escapeHtml(v.label)} (${v.transactions.length})</summary>
            <div class="spiegazione-contenuto table-scroll" style="max-height: 400px; overflow: auto;"><table class="tabella-pmc"><tbody>${v.transactions.map(t => `<tr>
                <td>${formatDataIt(t.date)}</td><td>${escapeHtml(t.category)}</td><td>${escapeHtml(t.account)}</td><td>${escapeHtml(t.note)}</td><td>${formatEuro(t.amount)}</td></tr>`).join('')}
            </tbody></table></div>
        </details>`).join('');
};

window.esporta730 = function () {
    window.location.href = '/api/overview/tax_return/export?year=' + document.getElementById('overview-tax-year').value;
};
