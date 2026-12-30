// Simulatore del passaggio dallo scambio sul posto (SSP) al ritiro dedicato (RID)
const RESA_BATTERIA = 0.9;
const PARAMETRI_RID = { prezzoRid: 0.10, irpef: 33, prezzoEnergia: 0.25, spostamento: 10, batteria: 5, costoBatteria: 3500 };

// Confronto annuo sui flussi mensili: energia in kWh, prezzi in €/kWh, irpef e spostamento in %.
function simulaRid(mesi, ssp, p) {
    const ricavoKwh = p.prezzoRid * (1 - p.irpef / 100);
    const r = { ssp, immessa: 0, prelevata: 0, spostati: 0, risparmioSpostati: 0, resaBatteria: 0, risparmioBatteria: 0 };
    mesi.forEach(m => {
        r.immessa += m.immessa;
        r.prelevata += m.prelevata;
        // Un kWh usato subito evita un acquisto, ma rinuncia al ricavo RID
        const spostati = Math.min(m.immessa * p.spostamento / 100, m.prelevata);
        r.spostati += spostati;
        r.risparmioSpostati += spostati * (p.prezzoEnergia - ricavoKwh);
        // La batteria lavora sui flussi rimasti ed è limitata da capacità, sole disponibile e consumi
        const resa = Math.min(p.batteria * m.giorni, (m.immessa - spostati) * RESA_BATTERIA, m.prelevata - spostati);
        r.resaBatteria += resa;
        r.risparmioBatteria += resa * p.prezzoEnergia - resa / RESA_BATTERIA * ricavoKwh;
    });
    r.rid = r.immessa * ricavoKwh;
    r.differenza = r.rid - ssp;
    r.saldo = r.differenza + r.risparmioSpostati + r.risparmioBatteria;
    return r;
}

// Media annua dello scambio sul posto incassato nei tre anni prima del passaggio (inizio: YYYY-MM)
function mediaScambioSulPosto(pagamenti, inizio) {
    const da = (parseInt(inizio) - 3) + inizio.slice(4);
    const validi = pagamenti.filter(i => i.type === 'scambio_posto' && i.payment_date >= da && i.payment_date < inizio);
    const anni = new Set(validi.map(i => i.payment_date.slice(0, 4))).size;
    return validi.reduce((tot, i) => tot + parseFloat(i.amount), 0) / (anni || 1);
}

const campoRid = (nome) => document.getElementById('rid-' + nome);

function mesiSimulatoreRid() {
    return bolletteGlobal.filter(b => b.solar_production > 0 && b.electricity_consumption > 0)
        .sort((a, b) => (b.year - a.year) || (b.month - a.month)).slice(0, 12)
        .map(b => ({ giorni: new Date(b.year, b.month, 0).getDate(), immessa: b.grid_feed_in || 0, prelevata: b.electricity_consumption, spesa: b.electricity_price || 0 }));
}

window.inizializzaSimulatoreRid = function () {
    const mesi = mesiSimulatoreRid();
    const usaScambio = bolletteSolarIncentivesGlobal.some(i => i.type === 'scambio_posto');
    document.getElementById('sezione-simulatore-rid').style.display = mesi.length === 12 && usaScambio ? '' : 'none';
    const salvati = JSON.parse(bolletteConfigGlobal.rid_params || '{}');
    const parametri = { inizio: `${new Date().getFullYear() + 1}-01`, ...PARAMETRI_RID, ...salvati };
    Object.keys(parametri).forEach(nome => { campoRid(nome).value = parametri[nome]; });
    window.aggiornaSimulatoreRid();
};

function leggiParametriRid() {
    const parametri = { inizio: campoRid('inizio').value };
    Object.keys(PARAMETRI_RID).forEach(nome => { parametri[nome] = Math.max(0, parseFloat(campoRid(nome).value) || 0); });
    return parametri;
}

window.aggiornaSimulatoreRid = function () {
    const T = window.Translations, mesi = mesiSimulatoreRid(), p = leggiParametriRid();
    if (mesi.length < 12 || !p.inizio) return;
    const r = simulaRid(mesi, mediaScambioSulPosto(bolletteSolarIncentivesGlobal, p.inizio), p);
    const kwh = (v) => `${formatNumShort(v)} kWh`;
    const spesaMedia = mesi.reduce((tot, m) => tot + m.spesa, 0) / r.prelevata;
    campoRid('flussi').innerText = `${T.ridLast12Months}: ${kwh(r.immessa)} ${T.ridFedIn}, ${kwh(r.prelevata)} ${T.ridDrawn}.`;
    campoRid('prezzoEnergia-hint').innerText = `${T.ridAverageCost}: ${spesaMedia.toFixed(2).replace('.', ',')} €/kWh`;

    const [anno, mese] = p.inizio.split('-');
    const rientro = r.risparmioBatteria > 0 ? p.costoBatteria / r.risparmioBatteria : Infinity;
    const notaBatteria = !p.batteria ? '' : rientro === Infinity ? T.ridNeverPaysBack
        : `${T.ridPaysBackIn} ${rientro.toFixed(1).replace('.', ',')} ${T.ridYears}. ${T.ridTenYearCost} ${formatEuro(r.risparmioBatteria * 10)}`;
    const righe = [
        [T.ridSspAverage, r.ssp],
        [T.ridAfterTax, r.rid],
        [`${T.ridDifferenceFrom} ${mese}/${anno}`, r.differenza, '', true],
        [T.ridShiftedUse, r.risparmioSpostati, kwh(r.spostati)],
        [T.ridBattery, r.risparmioBatteria, `${kwh(r.resaBatteria)}. ${notaBatteria}`],
        [T.ridFinalBalance, r.saldo, '', true]
    ];
    campoRid('risultati').innerHTML = righe.map(([voce, importo, nota, totale]) => `<tr style="${totale ? 'font-weight: bold; background: #f8f9fa;' : ''}">
        <td>${voce}${nota ? `<div style="font-size: 0.85em; color: #6c757d;">${nota}</div>` : ''}</td>
        <td style="text-align: right; white-space: nowrap;${totale ? ` color: ${importo < 0 ? '#dc3545' : '#006c10'};` : ''}">${formatEuro(importo)}</td></tr>`).join('');
};

window.salvaParametriRid = async function () {
    const parametri = leggiParametriRid();
    if (!parametri.inizio) return;
    const res = await fetch('/api/bills/config', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ bills_id: activeBillsId, rid_params: parametri })
    });
    if (res.ok) bolletteConfigGlobal.rid_params = JSON.stringify(parametri);
};
