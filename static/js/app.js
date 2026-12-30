let mioGrafico = null;
let graficoAndamentoLinee = null;
let graficoAssetTypeObj = null;
let graficoAnniObj = null;
let graficoDDObj = null;
let graficoBenchmarkObj = null;
let gaugeSaldoObj = null;
let gaugeFlussoObj = null;
let gaugeSpeseObj = null;
let trendSaldoObj = null;
let trendSaldoObjFullscreen = null;
let trendSaldoLabels = [];   // Etichette (YYYY-MM o YYYY-MM-DD) del trend saldo corrente
let trendSaldoData = [];     // Valori cumulativi del trend saldo corrente
// let graficoSaldiObj = null;

// VARIABILI GLOBALI PER I FILTRI DEL GRAFICO
let datiStoriciGlobal = null;
let currentMetricaAndamento = 'Valore';
let currentPeriodoAndamento = 'All';
let activeTickers = []; // Ticker attualmente selezionati per l'andamento
let activePortfolioId = null; // ID del portafoglio correntemente visualizzato (Investimenti)
let activeWalletId = null;    // ID del wallet correntemente visualizzato (Wallet)
let walletEvents = [];        // Eventi importanti del wallet attivo
let activeBillsId = null;     // ID del gruppo bollette correntemente visualizzato (Bollette)
let activeGarageId = null;    // ID del garage correntemente visualizzato (Veicoli)
let mostraDividendi = false;

async function handleReload() {
    const reloadBtn = document.getElementById('reload-button');
    if (reloadBtn.classList.contains('loading')) return; // Evita click multipli

    reloadBtn.classList.add('loading');

    // 1. Resetta lo stato dei dati globali e dei filtri
    datiStoriciGlobal = null;
    activeTickers = [];

    // 2. Distruggi le istanze dei grafici esistenti per evitare di mostrare dati vecchi
    if (mioGrafico) { mioGrafico.destroy(); mioGrafico = null; }
    if (graficoAssetTypeObj) { graficoAssetTypeObj.destroy(); graficoAssetTypeObj = null; }
    if (graficoAndamentoLinee) { graficoAndamentoLinee.destroy(); graficoAndamentoLinee = null; }
    if (graficoAnniObj) { graficoAnniObj.destroy(); graficoAnniObj = null; }
    if (graficoDDObj) { graficoDDObj.destroy(); graficoDDObj = null; }
    if (graficoBenchmarkObj) { graficoBenchmarkObj.destroy(); graficoBenchmarkObj = null; }
    if (gaugeSaldoObj) { gaugeSaldoObj.destroy(); gaugeSaldoObj = null; }
    if (gaugeFlussoObj) { gaugeFlussoObj.destroy(); gaugeFlussoObj = null; }
    if (gaugeSpeseObj) { gaugeSpeseObj.destroy(); gaugeSpeseObj = null; }
    if (trendSaldoObj) { trendSaldoObj.destroy(); trendSaldoObj = null; }
    if (trendSaldoObjFullscreen) { trendSaldoObjFullscreen.destroy(); trendSaldoObjFullscreen = null; }
    if (graficoRisparmioPercentualeObj) { graficoRisparmioPercentualeObj.destroy(); graficoRisparmioPercentualeObj = null; }

    // Mostra i messaggi di caricamento in modo più visibile
    document.getElementById('graficoAndamento').style.display = 'none';
    document.getElementById('loading-grafico').style.display = 'block';
    document.getElementById('loading-grafico').innerText = document.documentElement.lang === 'it' ? "Ricaricando tutti i dati..." : "Reloading all data...";

    // Svuota le tabelle e i KPI per un feedback visivo immediato
    document.getElementById("corpo-tabella-pmc").innerHTML = `<tr><td colspan="8" style="text-align:center;">${window.Translations.loading || 'Loading...'}</td></tr>`;
    document.getElementById("piede-tabella-pmc").innerHTML = '';
    document.getElementById("corpo-tabella").innerHTML = `<tr><td colspan="9" style="text-align:center;">${window.Translations.loading || 'Loading...'}</td></tr>`;
    document.getElementById("kpi-valore").innerText = "...";
    document.getElementById("kpi-investito").innerText = "...";
    document.getElementById("kpi-guadagno").innerText = "...";
    document.getElementById("kpi-rendimento").innerText = "...";
    document.getElementById("kpi-annualizzato").innerText = "...";
    document.getElementById("kpi-dividendi").innerText = "...";
    document.getElementById("kpi-volatilita").innerText = "...";
    document.getElementById("kpi-sharpe").innerText = "...";
    document.getElementById("kpi-tassa-gain").innerText = "...";

    try {
        await caricaDati();
        await caricaDatiWallet();
        await caricaDatiBollette();
        // await caricaSaldiWallet();
        if (typeof window.caricaDatiVeicoli === 'function') {
            await window.caricaDatiVeicoli();
        }
        if (typeof window.caricaDatiPrestiti === 'function') {
            await window.caricaDatiPrestiti();
        }
    } catch (error) {
        console.error("Errore durante il ricaricamento:", error);
        alert("An error occurred while reloading data.");
        document.getElementById('loading-grafico').innerText = "Error loading data.";
    } finally {
        reloadBtn.classList.remove('loading');
    }
}

function ottieniTabIdDaHash(hash) {
    if (!hash) return null;
    let h = hash.replace('#', '').toLowerCase();
    if (h === 'investimenti' || h === 'investments' || h === 'tab-investimenti') return 'tab-investimenti';
    if (h === 'wallet' || h === 'tab-wallet') return 'tab-wallet';
    if (h === 'bollette' || h === 'bills' || h === 'tab-bollette') return 'tab-bollette';
    if (h === 'veicoli' || h === 'vehicles' || h === 'tab-veicoli') return 'tab-veicoli';
    if (h === 'prestiti' || h === 'loans' || h === 'tab-prestiti') return 'tab-prestiti';
    if (h === 'stipendi' || h === 'salaries' || h === 'tab-stipendi') return 'tab-stipendi';
    if (h === 'fondopensione' || h === 'pension' || h === 'tab-fondopensione') return 'tab-fondopensione';
    if (h === 'partitaiva' || h === 'vat' || h === 'piva' || h === 'tab-partitaiva') return 'tab-partitaiva';
    if (h === 'panoramica' || h === 'overview' || h === 'tab-panoramica') return 'tab-panoramica';
    if (h === 'settings' || h === 'tab-settings') return 'tab-settings';
    return null;
}

function gestisciCambioHash() {
    let tabId = ottieniTabIdDaHash(window.location.hash);
    if (tabId) {
        let btnId = 'btn-' + tabId;
        let btn = document.getElementById(btnId);
        if (btn) {
            switchTab(tabId, btn);
        }
    }
}

window.onload = () => {
    const urlParams = new URLSearchParams(window.location.search);
    const resetToken = urlParams.get('reset_token');
    if (resetToken) {
        let newPassword = prompt("Enter your new password:");
        if (newPassword) {
            fetch('/api/auth/reset_password', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ token: resetToken, password: newPassword })
            }).then(res => res.json()).then(data => {
                if (data.errore) alert(data.errore);
                else alert("Password updated successfully! You can now log in.");
                window.location.href = '/';
            }).catch(err => {
                alert("Network error.");
                window.location.href = '/';
            });
        } else {
            window.location.href = '/';
        }
        return; // Interrompe il normale avvio se si è in fase di reset
    }

    checkAuth();
    setupFiltriAndamento();
    // caricaTokenWallet();
    // caricaSaldiWallet();
    scheduleDailyUpdate();

    // Ripristina il tab attivo tramite Hash o localStorage
    window.addEventListener('hashchange', gestisciCambioHash);

    // Hide/show tabs based on settings
    if (typeof window.applyTabVisibility === 'function') {
        window.applyTabVisibility();
    }

    let tabIdFromHash = ottieniTabIdDaHash(window.location.hash);
    let defaultTab = localStorage.getItem('default_tab') || 'tab-investimenti';
    let activeTab = tabIdFromHash || localStorage.getItem('activeTab') || defaultTab;
    
    // Check if the loaded tab is actually visible/enabled
    const isTabActive = localStorage.getItem(activeTab.replace('tab-', 'tab_') + '_active') !== 'false';
    if (!isTabActive && activeTab !== 'tab-settings') {
        // Fall back to default tab if enabled, or first active tab
        const tabs = [
            'tab-investimenti', 'tab-wallet', 'tab-bollette', 'tab-veicoli', 'tab-prestiti', 'tab-stipendi', 'tab-fondopensione', 'tab-partitaiva', 'tab-panoramica'
        ];
        const firstActive = tabs.find(t => localStorage.getItem(t.replace('tab-', 'tab_') + '_active') !== 'false') || 'tab-settings';
        activeTab = firstActive;
    }

    let btnId = 'btn-' + activeTab;
    let btn = document.getElementById(btnId);
    if (btn) {
        switchTab(activeTab, btn);
    }

    // Inietta il link "Password dimenticata" sotto al pulsante di Login
    let loginBox = document.getElementById('login-box');
    if (loginBox && !document.getElementById('forgot-password-link')) {
        let forgotLink = document.createElement('div');
        forgotLink.id = 'forgot-password-link';
        forgotLink.className = 'toggle-auth';
        forgotLink.style.marginTop = '15px';
        forgotLink.innerText = 'Forgot Password?';
        forgotLink.onclick = eseguiForgotPassword;
        loginBox.appendChild(forgotLink);
    }
};

const formatEuro = (num) => new Intl.NumberFormat('it-IT', { style: 'currency', currency: 'EUR' }).format(num);
const escapeHtml = (text) => {
    if (text === null || text === undefined) return '';
    return String(text)
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
        .replace(/'/g, '&#039;');
};

// --- LOGICA AUTH E PORTAFOGLI ---
function toggleAuthMode() {
    let loginBox = document.getElementById('login-box');
    let registerBox = document.getElementById('register-box');
    if (loginBox.style.display === 'none') {
        loginBox.style.display = 'block';
        registerBox.style.display = 'none';
    } else {
        loginBox.style.display = 'none';
        registerBox.style.display = 'block';
    }
}

function togglePasswordVisibility(inputId, iconElement) {
    let input = document.getElementById(inputId);
    if (input.type === "password") {
        input.type = "text";
        iconElement.innerText = "🙈";
    } else {
        input.type = "password";
        iconElement.innerText = "👁️";
    }
}

async function checkAuth() {
    try {
        let res = await fetch('/api/auth/me');
        if (res.ok) {
            let user = await res.json();
            document.getElementById('auth-screen').style.display = 'none';
            document.getElementById('user-display').innerText = user.username;
            const reportEmailInput = document.getElementById('settings-report-email');
            if (reportEmailInput && !reportEmailInput.value) {
                reportEmailInput.value = user.username;
            }
            
            await Promise.all([
                caricaImpostazioniExchange(),
                caricaImpostazioniTab(),
                window.caricaImpostazioniNotificheEmail ? window.caricaImpostazioniNotificheEmail() : Promise.resolve(),
                caricaPortafogli(),
                caricaWallets(),
                caricaBills(),
                caricaGarages()
            ]);
        } else {
            document.getElementById('auth-screen').style.display = 'flex';
        }
    } catch (e) { console.error("Auth check err:", e); }
}

// --- IMPOSTAZIONI EXCHANGE DI DEFAULT ---
async function caricaImpostazioniExchange() {
    try {
        let res = await fetch('/api/settings/exchange');
        if (res.ok) {
            let data = await res.json();
            let sel = document.getElementById('select-default-exchange');
            if (sel && data.exchange) sel.value = data.exchange;
        }
    } catch (e) { console.warn('Impossibile caricare impostazioni exchange:', e); }
}

async function caricaImpostazioniTab() {
    try {
        let res = await fetch('/api/settings/tabs');
        if (res.ok) {
            let data = await res.json();
            for (let key in data) {
                localStorage.setItem(key, data[key] ? 'true' : 'false');
            }
            if (typeof window.applyTabVisibility === 'function') {
                window.applyTabVisibility();
            }
        }
    } catch (e) { console.warn('Impossibile caricare impostazioni tab:', e); }
}

async function cambiaExchangeDefault(exchange) {
    try {
        let res = await fetch('/api/settings/exchange', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ exchange: exchange })
        });
        if (res.ok) {
            // Svuota il ticker già risolto nel form (ora obsoleto col nuovo exchange)
            let overrideInput = document.getElementById('ticker_override');
            if (overrideInput) { overrideInput.value = ''; }
            // Ri-risolvi l'ISIN corrente col nuovo exchange, se presente
            let isinInput = document.getElementById('asset_name');
            if (isinInput && isinInput.value.trim()) onIsinInput(isinInput.value.trim());
        }
    } catch (e) { console.error('Errore salvataggio exchange:', e); }
}

// --- RISOLUZIONE ISIN IN TEMPO REALE ---
let _isinDebounceTimer = null;
function onIsinInput(val) {
    clearTimeout(_isinDebounceTimer);
    let isin = val.trim().toUpperCase();
    let group = document.getElementById('ticker-override-group');
    let status = document.getElementById('ticker-resolve-status');
    let overrideInput = document.getElementById('ticker_override');
    if (!group || !status || !overrideInput) return;

    // Mostra il campo solo per ISIN validi non italiani
    let isValidIsin = /^[A-Z]{2}[A-Z0-9]{10}$/.test(isin) && !isin.startsWith('IT');
    if (!isValidIsin) {
        group.style.display = 'none';
        overrideInput.value = '';
        return;
    }
    group.style.display = 'block';
    overrideInput.value = '';
    status.textContent = '⏳ Risoluzione...';
    status.style.color = '#6c757d';

    _isinDebounceTimer = setTimeout(async () => {
        try {
            let res = await fetch('/api/resolve_ticker?isin=' + encodeURIComponent(isin));
            if (res.ok) {
                let data = await res.json();
                overrideInput.value = data.ticker;
                if (data.ticker !== isin) {
                    status.textContent = '✅ Trovato';
                    status.style.color = '#28a745';
                } else {
                    status.textContent = '⚠️ Non trovato';
                    status.style.color = '#ffc107';
                }
            }
        } catch (e) {
            status.textContent = '❌ Errore';
            status.style.color = '#dc3545';
        }
    }, 600); // debounce 600ms
}

function handleLoginKeyPress(event) {
    if (event.key === 'Enter') {
        eseguiLogin();
    }
}

function handleRegisterKeyPress(event) {
    if (event.key === 'Enter') {
        eseguiRegistrazione();
    }
}

async function eseguiLogin() {
    let u = document.getElementById('login-email').value;
    let p = document.getElementById('login-password').value;
    let res = await fetch('/api/auth/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username: u, password: p }) });
    if (res.ok) {
        checkAuth();
        if (document.getElementById('tab-panoramica').classList.contains('active')) window.caricaDatiPanoramica();
    } else { let err = await res.json(); alert(err.errore); }
}

async function eseguiRegistrazione() {
    let u = document.getElementById('register-email').value;
    let p = document.getElementById('register-password').value;
    let pConfirm = document.getElementById('register-password-confirm').value;
    if (!u || !p) { alert("Complete all fields"); return; }
    if (p !== pConfirm) { alert("Passwords do not match!"); return; }
    if (!u.includes('@')) { alert("Please enter a valid email address as username."); return; }
    let res = await fetch('/api/auth/register', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ username: u, password: p }) });
    if (res.ok) { 
        let data = await res.json();
        alert(data.messaggio || "Registration completed! Now log in."); 
        toggleAuthMode(); 
    }
    else { let err = await res.json(); alert(err.errore); }
}

async function eseguiForgotPassword() {
    let email = prompt("Enter the email address associated with your account to receive a reset link:");
    if (email && email.includes('@')) {
        let res = await fetch('/api/auth/forgot_password', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ username: email })
        });
        let data = await res.json();
        alert(data.messaggio || data.errore);
    } else if (email) {
        alert("Please enter a valid email.");
    }
}

async function eseguiLogout() {
    localStorage.removeItem('activePortfolioId');
    localStorage.removeItem('activeWalletId');
    localStorage.removeItem('activeBillsId');
    localStorage.removeItem('activeGarageId');
    await fetch('/api/auth/logout', { method: 'POST' });
    window.location.reload();
}

async function ricaricaDatiInvestimenti() {
    // 1. Resetta lo stato dei dati globali e dei filtri di investimenti
    datiStoriciGlobal = null;
    activeTickers = [];

    // 2. Distruggi le istanze dei grafici di investimenti
    if (mioGrafico) { mioGrafico.destroy(); mioGrafico = null; }
    if (graficoAssetTypeObj) { graficoAssetTypeObj.destroy(); graficoAssetTypeObj = null; }
    if (graficoAndamentoLinee) { graficoAndamentoLinee.destroy(); graficoAndamentoLinee = null; }
    if (graficoAnniObj) { graficoAnniObj.destroy(); graficoAnniObj = null; }
    if (graficoDDObj) { graficoDDObj.destroy(); graficoDDObj = null; }
    if (graficoBenchmarkObj) { graficoBenchmarkObj.destroy(); graficoBenchmarkObj = null; }

    // Mostra caricamento
    document.getElementById('graficoAndamento').style.display = 'none';
    document.getElementById('loading-grafico').style.display = 'block';
    const isIt = document.documentElement.lang === 'it';
    document.getElementById('loading-grafico').innerText = isIt ? "Ricaricando dati investimenti..." : "Reloading investments data...";

    // Svuota tabelle e KPI
    document.getElementById("corpo-tabella-pmc").innerHTML = `<tr><td colspan="8" style="text-align:center;">${window.Translations.loading || 'Loading...'}</td></tr>`;
    document.getElementById("piede-tabella-pmc").innerHTML = '';
    document.getElementById("corpo-tabella").innerHTML = `<tr><td colspan="9" style="text-align:center;">${window.Translations.loading || 'Loading...'}</td></tr>`;
    document.getElementById("kpi-valore").innerText = "...";
    document.getElementById("kpi-investito").innerText = "...";
    document.getElementById("kpi-guadagno").innerText = "...";
    document.getElementById("kpi-rendimento").innerText = "...";
    document.getElementById("kpi-annualizzato").innerText = "...";
    document.getElementById("kpi-dividendi").innerText = "...";
    document.getElementById("kpi-volatilita").innerText = "...";
    document.getElementById("kpi-sharpe").innerText = "...";
    document.getElementById("kpi-tassa-gain").innerText = "...";

    try {
        await caricaDati();
    } catch (error) {
        console.error("Errore ricaricamento investimenti:", error);
        alert("An error occurred while reloading investments data.");
        document.getElementById('loading-grafico').innerText = "Error loading data.";
    }
}

async function caricaPortafogli(selezionaId = null) {
    let res = await fetch('/api/portfolios');
    let portafogli = await res.json();
    let sel = document.getElementById('select-portafoglio');
    if (!sel) return;
    sel.innerHTML = '';
    portafogli.forEach(p => {
        let opt = document.createElement('option');
        opt.value = p.id;
        opt.innerText = p.name;
        sel.appendChild(opt);
    });
    if (portafogli.length > 0) {
        let savedId = localStorage.getItem('activePortfolioId');

        if (selezionaId && portafogli.find(p => p.id == selezionaId)) {
            activePortfolioId = selezionaId;
        } else if (!activePortfolioId && savedId && portafogli.find(p => p.id == savedId)) {
            activePortfolioId = savedId;
        } else if (!activePortfolioId || !portafogli.find(p => p.id == activePortfolioId)) {
            activePortfolioId = portafogli[0].id;
        }
        localStorage.setItem('activePortfolioId', activePortfolioId);
        sel.value = activePortfolioId;
        await ricaricaDatiInvestimenti();
    } else {
        let resNuovo = await fetch('/api/portfolios', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: 'Main Portfolio' }) });
        if (resNuovo.ok) caricaPortafogli();
    }
}

function cambiaPortafoglio() {
    activePortfolioId = document.getElementById('select-portafoglio').value;
    localStorage.setItem('activePortfolioId', activePortfolioId);
    ricaricaDatiInvestimenti();
}

async function nuovoPortafoglio() {
    let nome = prompt("New portfolio name:");
    if (nome && nome.trim() !== "") {
        let res = await fetch('/api/portfolios', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: nome.trim() }) });
        if (res.ok) {
            let created = await res.json();
            await caricaPortafogli(created.id);
        }
    }
}

async function rinominaPortafoglio() {
    if (!activePortfolioId) return;

    const sel = document.getElementById('select-portafoglio');
    const currentName = sel.options[sel.selectedIndex].text;

    const nuovoNome = prompt("Enter the new portfolio name:", currentName);

    if (nuovoNome && nuovoNome.trim() !== "" && nuovoNome.trim() !== currentName) {
        try {
            const res = await fetch(`/api/portfolios/${activePortfolioId}`, {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ name: nuovoNome.trim() })
            });

            if (res.ok) {
                const currentId = activePortfolioId;
                await caricaPortafogli(currentId);
            } else {
                const err = await res.json();
                alert("Error: " + err.errore);
            }
        } catch (e) {
            alert("Connection error while trying to rename the portfolio.");
        }
    }
}

async function eliminaPortafoglio() {
    if (!activePortfolioId) return;

    const sel = document.getElementById('select-portafoglio');
    const currentName = sel.options[sel.selectedIndex].text;

    let conferma = confirm(`WARNING! Are you sure you want to delete the portfolio "${currentName}" and ALL its transactions?\n\nThis action cannot be undone.`);
    if (conferma) {
        try {
            const res = await fetch(`/api/portfolios/${activePortfolioId}`, {
                method: 'DELETE'
            });

            if (res.ok) {
                alert("Portfolio successfully deleted.");
                activePortfolioId = null; // Resettiamo per forzare la selezione automatica del primo portafoglio in lista
                localStorage.removeItem('activePortfolioId');
                // Se eliminiamo tutti i portafogli, la funzione caricaPortafogli ne creerà automaticamente uno nuovo "Principale"
                await caricaPortafogli();
            } else {
                let err = await res.json();
                alert("Error: " + err.errore);
            }
        } catch (e) {
            alert("Connection error while trying to delete the portfolio.");
        }
    }
}

// --- GESTIONE WALLETS ---
async function caricaWallets(selezionaId = null) {
    let res = await fetch('/api/wallets');
    let wallets = await res.json();
    let sel = document.getElementById('select-wallet');
    if (!sel) return;
    sel.innerHTML = '';
    wallets.forEach(w => {
        let opt = document.createElement('option');
        opt.value = w.id;
        opt.innerText = w.name;
        sel.appendChild(opt);
    });
    if (wallets.length > 0) {
        let savedId = localStorage.getItem('activeWalletId');

        if (selezionaId && wallets.find(w => w.id == selezionaId)) {
            activeWalletId = selezionaId;
        } else if (!activeWalletId && savedId && wallets.find(w => w.id == savedId)) {
            activeWalletId = savedId;
        } else if (!activeWalletId || !wallets.find(w => w.id == activeWalletId)) {
            activeWalletId = wallets[0].id;
        }
        localStorage.setItem('activeWalletId', activeWalletId);
        sel.value = activeWalletId;
        await caricaDatiWallet();
    } else {
        let resNuovo = await fetch('/api/wallets', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: 'Main Wallet' }) });
        if (resNuovo.ok) caricaWallets();
    }
}

function cambiaWallet() {
    let sel = document.getElementById('select-wallet');
    if (!sel) return;
    activeWalletId = sel.value;
    localStorage.setItem('activeWalletId', activeWalletId);
    caricaDatiWallet();
}

async function nuovoWallet() {
    let nome = prompt("New wallet name:");
    if (nome && nome.trim() !== "") {
        let res = await fetch('/api/wallets', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: nome.trim() }) });
        if (res.ok) {
            let created = await res.json();
            await caricaWallets(created.id);
        }
    }
}

async function rinominaWallet() {
    if (!activeWalletId) return;
    const sel = document.getElementById('select-wallet');
    if (!sel) return;
    const currentName = sel.options[sel.selectedIndex].text;
    const nuovoNome = prompt("Enter the new wallet name:", currentName);
    if (nuovoNome && nuovoNome.trim() !== "" && nuovoNome.trim() !== currentName) {
        try {
            const res = await fetch(`/api/wallets/${activeWalletId}`, {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ name: nuovoNome.trim() })
            });
            if (res.ok) {
                const currentId = activeWalletId;
                await caricaWallets(currentId);
            } else {
                const err = await res.json();
                alert("Error: " + err.errore);
            }
        } catch (e) {
            alert("Connection error while trying to rename the wallet.");
        }
    }
}

async function eliminaWallet() {
    if (!activeWalletId) return;
    const sel = document.getElementById('select-wallet');
    if (!sel) return;
    const currentName = sel.options[sel.selectedIndex].text;
    let conferma = confirm(`WARNING! Are you sure you want to delete the wallet "${currentName}" and ALL its transactions?\n\nThis action cannot be undone.`);
    if (conferma) {
        try {
            const res = await fetch(`/api/wallets/${activeWalletId}`, {
                method: 'DELETE'
            });
            if (res.ok) {
                alert("Wallet successfully deleted.");
                activeWalletId = null;
                localStorage.removeItem('activeWalletId');
                await caricaWallets();
            } else {
                let err = await res.json();
                alert("Error: " + err.errore);
            }
        } catch (e) {
            alert("Connection error while trying to delete the wallet.");
        }
    }
}

// --- GESTIONE BILLS PROFILES ---
async function caricaBills(selezionaId = null) {
    let res = await fetch('/api/bills_profiles');
    let profiles = await res.json();
    let sel = document.getElementById('select-bills');
    if (!sel) return;
    sel.innerHTML = '';
    profiles.forEach(p => {
        let opt = document.createElement('option');
        opt.value = p.id;
        opt.innerText = p.name;
        sel.appendChild(opt);
    });
    if (profiles.length > 0) {
        let savedId = localStorage.getItem('activeBillsId');

        if (selezionaId && profiles.find(p => p.id == selezionaId)) {
            activeBillsId = selezionaId;
        } else if (!activeBillsId && savedId && profiles.find(p => p.id == savedId)) {
            activeBillsId = savedId;
        } else if (!activeBillsId || !profiles.find(p => p.id == activeBillsId)) {
            activeBillsId = profiles[0].id;
        }
        localStorage.setItem('activeBillsId', activeBillsId);
        sel.value = activeBillsId;
        await caricaDatiBollette();
    } else {
        let resNuovo = await fetch('/api/bills_profiles', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: 'Main Bills Profile' }) });
        if (resNuovo.ok) caricaBills();
    }
}

function cambiaBills() {
    let sel = document.getElementById('select-bills');
    if (!sel) return;
    activeBillsId = sel.value;
    localStorage.setItem('activeBillsId', activeBillsId);
    caricaDatiBollette();
}

async function nuovoBills() {
    let nome = prompt("New bills group name:");
    if (nome && nome.trim() !== "") {
        let res = await fetch('/api/bills_profiles', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: nome.trim() }) });
        if (res.ok) {
            let created = await res.json();
            await caricaBills(created.id);
        }
    }
}

async function rinominaBills() {
    if (!activeBillsId) return;
    const sel = document.getElementById('select-bills');
    if (!sel) return;
    const currentName = sel.options[sel.selectedIndex].text;
    const nuovoNome = prompt("Enter the new bills group name:", currentName);
    if (nuovoNome && nuovoNome.trim() !== "" && nuovoNome.trim() !== currentName) {
        try {
            const res = await fetch(`/api/bills_profiles/${activeBillsId}`, {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ name: nuovoNome.trim() })
            });
            if (res.ok) {
                const currentId = activeBillsId;
                await caricaBills(currentId);
            } else {
                const err = await res.json();
                alert("Error: " + err.errore);
            }
        } catch (e) {
            alert("Connection error while trying to rename the bills group.");
        }
    }
}

async function eliminaBills() {
    if (!activeBillsId) return;
    const sel = document.getElementById('select-bills');
    if (!sel) return;
    const currentName = sel.options[sel.selectedIndex].text;
    let conferma = confirm(`WARNING! Are you sure you want to delete the bills group "${currentName}" and ALL its data?\n\nThis action cannot be undone.`);
    if (conferma) {
        try {
            const res = await fetch(`/api/bills_profiles/${activeBillsId}`, {
                method: 'DELETE'
            });
            if (res.ok) {
                alert("Bills group successfully deleted.");
                activeBillsId = null;
                localStorage.removeItem('activeBillsId');
                await caricaBills();
            } else {
                let err = await res.json();
                alert("Error: " + err.errore);
            }
        } catch (e) {
            alert("Connection error while trying to delete the bills group.");
        }
    }
}

// --- GESTIONE GARAGES (VEICOLI) ---
async function caricaGarages(selezionaId = null) {
    let res = await fetch('/api/garages');
    let garages = await res.json();
    let sel = document.getElementById('select-garage');
    if (!sel) return;
    sel.innerHTML = '';
    garages.forEach(g => {
        let opt = document.createElement('option');
        opt.value = g.id;
        opt.innerText = g.name;
        sel.appendChild(opt);
    });
    if (garages.length > 0) {
        let savedId = localStorage.getItem('activeGarageId');

        if (selezionaId && garages.find(g => g.id == selezionaId)) {
            activeGarageId = selezionaId;
        } else if (!activeGarageId && savedId && garages.find(g => g.id == savedId)) {
            activeGarageId = savedId;
        } else if (!activeGarageId || !garages.find(g => g.id == activeGarageId)) {
            activeGarageId = garages[0].id;
        }
        localStorage.setItem('activeGarageId', activeGarageId);
        sel.value = activeGarageId;
        if (typeof window.caricaDatiVeicoli === 'function') {
            await window.caricaDatiVeicoli();
        }
    } else {
        let resNuovo = await fetch('/api/garages', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: 'Main Garage' }) });
        if (resNuovo.ok) caricaGarages();
    }
}

function cambiaGarage() {
    let sel = document.getElementById('select-garage');
    if (!sel) return;
    activeGarageId = sel.value;
    localStorage.setItem('activeGarageId', activeGarageId);
    if (typeof window.caricaDatiVeicoli === 'function') {
        window.caricaDatiVeicoli();
    }
}

async function nuovoGarage() {
    let nome = prompt("New garage name:");
    if (nome && nome.trim() !== "") {
        let res = await fetch('/api/garages', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ name: nome.trim() }) });
        if (res.ok) {
            let created = await res.json();
            await caricaGarages(created.id);
        }
    }
}

async function rinominaGarage() {
    if (!activeGarageId) return;
    const sel = document.getElementById('select-garage');
    if (!sel) return;
    const currentName = sel.options[sel.selectedIndex].text;
    const nuovoNome = prompt("Enter the new garage name:", currentName);
    if (nuovoNome && nuovoNome.trim() !== "" && nuovoNome.trim() !== currentName) {
        try {
            const res = await fetch(`/api/garages/${activeGarageId}`, {
                method: 'PUT',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ name: nuovoNome.trim() })
            });
            if (res.ok) {
                const currentId = activeGarageId;
                await caricaGarages(currentId);
            } else {
                const err = await res.json();
                alert("Error: " + err.errore);
            }
        } catch (e) {
            alert("Connection error while trying to rename the garage.");
        }
    }
}

async function eliminaGarage() {
    if (!activeGarageId) return;
    const sel = document.getElementById('select-garage');
    if (!sel) return;
    const currentName = sel.options[sel.selectedIndex].text;
    let conferma = confirm(`WARNING! Are you sure you want to delete the garage "${currentName}" and ALL its data?\n\nThis action cannot be undone.`);
    if (conferma) {
        try {
            const res = await fetch(`/api/garages/${activeGarageId}`, {
                method: 'DELETE'
            });
            if (res.ok) {
                alert("Garage successfully deleted.");
                activeGarageId = null;
                localStorage.removeItem('activeGarageId');
                await caricaGarages();
            } else {
                let err = await res.json();
                alert("Error: " + err.errore);
            }
        } catch (e) {
            alert("Connection error while trying to delete the garage.");
        }
    }
}

async function cambiaLingua(lang) {
    try {
        let res = await fetch('/api/set_language', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ language: lang })
        });
        if (res.ok) {
            window.location.reload(); // Ricarica la pagina per applicare la nuova lingua
        }
    } catch (e) { console.error("Errore cambio lingua:", e); }
}

// Imposta i listener per i pulsanti dei filtri (Periodo e Metrica)
function setupFiltriAndamento() {
    document.querySelectorAll('#filter-periodo .btn-filter').forEach(btn => {
        btn.addEventListener('click', (e) => {
            document.querySelectorAll('#filter-periodo .btn-filter').forEach(b => b.classList.remove('active'));
            e.target.classList.add('active');
            currentPeriodoAndamento = e.target.innerText.trim();
            aggiornaGraficoAndamento();
        });
    });

    document.querySelectorAll('#filter-metrica .btn-filter').forEach(btn => {
        btn.addEventListener('click', (e) => {
            document.querySelectorAll('#filter-metrica .btn-filter').forEach(b => b.classList.remove('active'));
            e.target.classList.add('active');
            currentMetricaAndamento = e.target.innerText.trim();
            aggiornaGraficoAndamento();
        });
    });

    document.getElementById('btn-toggle-dividendi').addEventListener('click', (e) => {
        mostraDividendi = !mostraDividendi;
        if (mostraDividendi) {
            e.target.classList.add('active');
        } else {
            e.target.classList.remove('active');
        }
        aggiornaGraficoAndamento();
    });
}

// Funzione per il calcolo di Volatilità e Sharpe Ratio
function calcolaVolatilitaESharpe(valori, investito) {
    if (!valori || !investito || valori.length < 2) {
        return { volatilita: 0, sharpe: 0 };
    }

    let dailyReturns = [];
    for (let i = 1; i < valori.length; i++) {
        let v_prev = valori[i - 1];
        let inv_prev = investito[i - 1];
        let cash_flow_oggi = investito[i] - inv_prev;
        let base_calcolo = v_prev + cash_flow_oggi;

        let r = 0;
        if (base_calcolo > 0) {
            r = (valori[i] - base_calcolo) / base_calcolo;
        }
        dailyReturns.push(r);
    }

    if (dailyReturns.length === 0) return { volatilita: 0, sharpe: 0 };

    let sum = 0;
    for (let i = 0; i < dailyReturns.length; i++) sum += dailyReturns[i];
    let mean = sum / dailyReturns.length;

    let sumSq = 0;
    for (let i = 0; i < dailyReturns.length; i++) {
        sumSq += Math.pow(dailyReturns[i] - mean, 2);
    }

    let variance = sumSq / (dailyReturns.length - 1 || 1);
    let stdDev = Math.sqrt(variance);
    // I dati arrivano con una cadenza di 365 giorni solari all'anno a causa del fill dei weekend
    let volatilita = stdDev * Math.sqrt(365);
    let sharpe = volatilita > 0 ? (mean * 365) / volatilita : 0;
    return { volatilita: volatilita, sharpe: sharpe };
}

// Chiamata al server Python per il prezzo in tempo reale
async function ottieniPrezzoMercato(ticker) {
    try {
        let risposta = await fetch(`/api/prezzo/${encodeURIComponent(ticker)}`);
        if (risposta.ok) {
            let data = await risposta.json();
            return { prezzo: data.prezzo, data: data.data };
        }
    } catch (error) {
        console.error(`Errore di connessione al server per il ticker ${ticker}:`, error);
    }
    return { prezzo: null, data: null };
}

// Funzione per aggiornare le statistiche basate sul periodo selezionato col mouse
function aggiornaStatsSelezione(chart) {
    let xScale = chart.scales.x;
    let minIndex = Math.max(0, Math.floor(xScale.min));
    let maxIndex = Math.min(chart.data.labels.length - 1, Math.ceil(xScale.max));

    // Se non c'è zoom o c'è un solo punto visibile, nascondi le stats
    if (maxIndex <= minIndex || (minIndex === 0 && maxIndex === chart.data.labels.length - 1)) {
        document.getElementById('selection-stats').style.display = 'none';
        return;
    }

    let vSlice = window.currentValoriSlice;
    let invSlice = window.currentInvestitoSlice;
    let divSlice = window.currentDividendiSlice;
    let dSlice = window.currentDateSlice;

    if (!vSlice || !invSlice) return;

    // Tagliamo i dati in base all'area visualizzata
    let subValori = vSlice.slice(minIndex, maxIndex + 1);
    let subInvestito = invSlice.slice(minIndex, maxIndex + 1);
    let subDividendi = divSlice.slice(minIndex, maxIndex + 1);
    let subDate = dSlice.slice(minIndex, maxIndex + 1);

    // Calcolo TWR specifico per il sottoperiodo
    let fattoreCumulativo = 1.0;

    for (let i = 1; i < subValori.length; i++) {
        let v_prev = subValori[i - 1];
        let inv_prev = subInvestito[i - 1];
        let cash_flow_oggi = subInvestito[i] - inv_prev;

        let base_calcolo = v_prev + cash_flow_oggi;

        if (mostraDividendi) {
            let div_prev = subDividendi[i - 1] || 0;
            let div_oggi = subDividendi[i] || 0;
            base_calcolo = (v_prev + div_prev) + cash_flow_oggi;
            if (base_calcolo > 0) {
                fattoreCumulativo *= (1 + ((subValori[i] + div_oggi) - base_calcolo) / base_calcolo);
            }
        } else {
            if (base_calcolo > 0) {
                fattoreCumulativo *= (1 + (subValori[i] - base_calcolo) / base_calcolo);
            }
        }
    }

    let rendimentoPeriodo = (fattoreCumulativo - 1) * 100;
    let dataInizio = new Date(subDate[0]);
    let dataFine = new Date(subDate[subDate.length - 1]);
    let anniTrascorsi = (dataFine - dataInizio) / (1000 * 60 * 60 * 24 * 365.25);

    let cagr = 0;
    if (anniTrascorsi > 0 && fattoreCumulativo > 0) {
        cagr = (Math.pow(fattoreCumulativo, 1 / anniTrascorsi) - 1) * 100;
    }

    // Visualizzazione sul box informativo
    let formattaData = (dStr) => { let p = dStr.split('-'); return p.length === 3 ? `${p[2]}/${p[1]}/${p[0]}` : dStr; };
    document.getElementById('sel-period').innerText = `${formattaData(subDate[0])} ➔ ${formattaData(subDate[subDate.length - 1])}`;

    let spanRendimento = document.getElementById('sel-rendimento');
    spanRendimento.innerText = (rendimentoPeriodo > 0 ? '+' : '') + rendimentoPeriodo.toFixed(2) + '%';
    spanRendimento.style.color = rendimentoPeriodo >= 0 ? '#28a745' : '#dc3545';

    let spanCagr = document.getElementById('sel-cagr');
    if (anniTrascorsi >= 1) {
        spanCagr.innerText = (cagr > 0 ? '+' : '') + cagr.toFixed(2) + '%';
        spanCagr.style.color = cagr >= 0 ? '#28a745' : '#dc3545';
    } else {
        spanCagr.innerText = "N/A (< 1 anno)";
        spanCagr.style.color = '#6c757d';
    }

    document.getElementById('selection-stats').style.display = 'block';
}

function resetZoomAndamento() {
    if (graficoAndamentoLinee) {
        graficoAndamentoLinee.resetZoom();
        document.getElementById('selection-stats').style.display = 'none';
    }
}

// 1. CARICAMENTO DATI
async function caricaDati() {
    try {
        let activeTab = localStorage.getItem('activeTab') || 'tab-investimenti';
        if (activeTab !== 'tab-investimenti') return;

        if (!activePortfolioId) return;

        let risposta = await fetch('/api/transactions?portfolio_id=' + activePortfolioId);
        let listaTransazioni = await risposta.json();

        // Salviamo le transazioni per poterle impaginare
        transazioniValideInvestimenti = listaTransazioni;
        renderTabellaInvestimenti();

        // Chiamata asincrona per aggiornare cruscotto e grafici
        aggiornaDashboard(listaTransazioni);

    } catch (error) {
        console.error("Errore nel caricamento:", error);
    }
}

// 2. AGGIORNAMENTO DASHBOARD E PREZZI REALI
async function aggiornaDashboard(transazioni) {
    let isIt = document.documentElement.lang === 'it';

    document.getElementById("kpi-valore").innerText = isIt ? "Aggiornamento live..." : "Live update...";

    let portafoglio = {};
    let totaleDividendi = 0;

    // Variabili per calcolo ritorno annualizzato
    let dataPrimaTransazione = transazioni.length > 0 ? new Date(transazioni.sort((a, b) => new Date(a.date) - new Date(b.date))[0].date) : new Date();

    // Calcolo Costo e Quote, e mappa da ISIN a Ticker
    let isinToTickerMap = {};
    transazioni.forEach(t => {
        let isin = t.asset_name.trim().toUpperCase();

        if (!portafoglio[isin]) {
            portafoglio[isin] = { quote: 0, costoTotale: 0 };
            isinToTickerMap[isin] = t.ticker.trim().toUpperCase();
        }

        if (t.operation_type === "Buy" || t.operation_type === "Acquisto") {
            portafoglio[isin].costoTotale += t.total_value;
            portafoglio[isin].quote += t.quantity;
        } else if (t.operation_type === "Sell" || t.operation_type === "Vendita") {
            if (portafoglio[isin].quote > 0) {
                let pmc = portafoglio[isin].costoTotale / portafoglio[isin].quote;
                portafoglio[isin].quote -= t.quantity;
                portafoglio[isin].costoTotale = portafoglio[isin].quote * pmc;
            }
        } else if (t.operation_type === "Dividend" || t.operation_type === "Dividendo") {
            totaleDividendi += t.total_value;
        }
    });

    let valoreAttualePortafoglio = 0;
    let capitaleInvestitoNetto = 0;
    let portafoglioValoriETF = {};
    let totalCapitalGainTax = 0;

    // Creiamo una mappa da Ticker a Tipo Asset, usando l'ultima transazione per definire il tipo
    let tickerToAssetType = {};
    transazioni.sort((a, b) => new Date(a.date) - new Date(b.date)).forEach(t => {
        // L'ultima transazione per un ISIN (nomeEtf) ne definisce il tipo
        tickerToAssetType[t.asset_name.trim().toUpperCase()] = t.asset_type || 'Undefined';
    });

    // Variabili per la nuova Tabella PMC
    let tbodyPmc = document.getElementById("corpo-tabella-pmc");
    let htmlRighePmc = "";
    let totaleQuoteComplessive = 0;
    let erroriPrezzoLive = [];

    // Recupero prezzi LIVE, Calcolo Valori e Costruzione Tabella PMC
    for (let isin in portafoglio) {
        let pos = portafoglio[isin];
        if (pos.quote <= 0) continue;

        capitaleInvestitoNetto += pos.costoTotale;
        totaleQuoteComplessive += pos.quote;

        let fetchTicker = isinToTickerMap[isin];
        let infoPrezzo = await ottieniPrezzoMercato(fetchTicker);
        let prezzoReale = infoPrezzo.prezzo;
        let dataPrezzo = infoPrezzo.data;

        let valorePosizione = 0;
        let pmcPosizione = pos.costoTotale / pos.quote;
        let prezzoAttualeVisivo = pmcPosizione;

        if (prezzoReale !== null) {
            prezzoAttualeVisivo = prezzoReale;
            valorePosizione = prezzoReale * pos.quote;
        } else {
            valorePosizione = pos.costoTotale;
            erroriPrezzoLive.push(fetchTicker);
        }

        valoreAttualePortafoglio += valorePosizione;
        portafoglioValoriETF[isin] = valorePosizione;

        // --- CALCOLO TASSA CAPITAL GAIN ---
        let capitalGainPosizione = valorePosizione - pos.costoTotale;
        if (capitalGainPosizione > 0) {
            const isBTP = isin.startsWith('IT') && /^[A-Z]{2}[A-Z0-9]{10}$/.test(isin);
            const isObbligazione = tickerToAssetType[isin] === 'Obbligazioni Singole';
            const taxRate = (isBTP || isObbligazione) ? 0.125 : 0.26;
            totalCapitalGainTax += capitalGainPosizione * taxRate;
        }

        // Generazione riga per Tabella PMC
        let rendimentoETF = pos.costoTotale > 0 ? ((valorePosizione - pos.costoTotale) / pos.costoTotale) * 100 : 0;

        let today = new Date();
        let todayYMD = today.getFullYear() + '-' + String(today.getMonth() + 1).padStart(2, '0') + '-' + String(today.getDate()).padStart(2, '0');

        let dataVisualizzata = "-";
        let avvisoIcona = "";

        if (dataPrezzo) {
            let parts = dataPrezzo.split('-');
            if (parts.length === 3) {
                dataVisualizzata = `${parts[2]}/${parts[1]}/${parts[0]}`;
            } else {
                dataVisualizzata = dataPrezzo;
            }

            if (dataPrezzo !== todayYMD) {
                avvisoIcona = `<span title="Attenzione: l'ultimo prezzo disponibile non è di oggi" style="color: #ffc107; margin-left: 5px;">⚠️</span>`;
            }
        }

        htmlRighePmc += `
                    <tr>
                        <td><strong>${fetchTicker}</strong></td>
                        <td>${formatEuro(pmcPosizione)}</td>
                        <td>${pos.quote.toLocaleString('it-IT', { minimumFractionDigits: 2, maximumFractionDigits: 4 })}</td>
                        <td>${formatEuro(pos.costoTotale)}</td>
                        <td>${formatEuro(prezzoAttualeVisivo)}</td>
                        <td>${dataVisualizzata}${avvisoIcona}</td>
                        <td>${formatEuro(valorePosizione)}</td>
                        <td style="color: ${rendimentoETF >= 0 ? '#28a745' : '#dc3545'}; font-weight: bold;">
                            ${rendimentoETF > 0 ? '+' : ''}${rendimentoETF.toFixed(2)}%
                        </td>
                    </tr>
                `;
    }

    // Calcoli finali globali
    let capitalGain = valoreAttualePortafoglio - capitaleInvestitoNetto;
    let guadagnoTotale = capitalGain + totaleDividendi;
    let rendimentoReale = capitaleInvestitoNetto > 0 ? (capitalGain / capitaleInvestitoNetto) * 100 : 0;

    // Calcolo CAGR reale (Ritorno Annualizzato)
    let anniTrascorsi = (new Date() - dataPrimaTransazione) / (1000 * 60 * 60 * 24 * 365.25);
    let ritornoAnnualizzatoReale = rendimentoReale; // Fallback
    if (anniTrascorsi > 0 && capitaleInvestitoNetto > 0) {
        // Formula CAGR
        ritornoAnnualizzatoReale = (Math.pow((valoreAttualePortafoglio + totaleDividendi) / capitaleInvestitoNetto, 1 / anniTrascorsi) - 1) * 100;
    }

    // Aggiornamento Tabella PMC - Totali
    if (htmlRighePmc === "") {
        htmlRighePmc = `<tr><td colspan="8" style="text-align: center; color: var(--text-muted); padding: 20px;">${window.Translations.noAssetsInPortfolio || 'No assets in portfolio.'}</td></tr>`;
    }
    tbodyPmc.innerHTML = htmlRighePmc;
    let pmcTotaleGlobale = totaleQuoteComplessive > 0 ? capitaleInvestitoNetto / totaleQuoteComplessive : 0;

    document.getElementById("piede-tabella-pmc").innerHTML = `
                <tr>
                    <td><strong>${isIt ? 'TOTALE' : 'TOTAL'}</strong></td>
                    <td><strong>${formatEuro(pmcTotaleGlobale)}</strong></td>
                    <td><strong>${totaleQuoteComplessive.toLocaleString('it-IT', { minimumFractionDigits: 2, maximumFractionDigits: 4 })}</strong></td>
                    <td><strong>${formatEuro(capitaleInvestitoNetto)}</strong></td>
                    <td></td>
                    <td></td>
                    <td><strong>${formatEuro(valoreAttualePortafoglio)}</strong></td>
                    <td style="color: ${rendimentoReale >= 0 ? '#28a745' : '#dc3545'}; font-weight: bold;">
                        ${rendimentoReale > 0 ? '+' : ''}${rendimentoReale.toFixed(2)}%
                    </td>
                </tr>
            `;

    // Aggiornamento interfaccia KPI Dashboard
    let segnoRend = rendimentoReale >= 0 ? "+" : "";
    let coloreClasse = rendimentoReale >= 0 ? "kpi-verde" : "kpi-rosso";
    if (rendimentoReale === 0) coloreClasse = "kpi-neutro";

    let lblRendimento = document.getElementById("kpi-rendimento");
    lblRendimento.innerText = segnoRend + rendimentoReale.toFixed(2) + "%";
    lblRendimento.className = "kpi-valore " + coloreClasse;

    let lblAnnualizzato = document.getElementById("kpi-annualizzato");
    lblAnnualizzato.innerText = (ritornoAnnualizzatoReale >= 0 ? "+" : "") + ritornoAnnualizzatoReale.toFixed(2) + "%";
    lblAnnualizzato.className = "kpi-valore " + (ritornoAnnualizzatoReale >= 0 ? "kpi-verde" : "kpi-rosso");

    document.getElementById("kpi-investito").innerText = formatEuro(capitaleInvestitoNetto);
    document.getElementById("kpi-valore").innerText = formatEuro(valoreAttualePortafoglio);

    let lblGuadagno = document.getElementById("kpi-guadagno");
    let segnoGuadagno = guadagnoTotale >= 0 ? "+" : "-";
    lblGuadagno.innerText = segnoGuadagno + formatEuro(Math.abs(guadagnoTotale));
    lblGuadagno.className = "kpi-valore " + (guadagnoTotale >= 0 ? "kpi-verde" : "kpi-rosso");

    document.getElementById("kpi-dividendi").innerText = formatEuro(totaleDividendi);
    document.getElementById("kpi-tassa-gain").innerText = formatEuro(totalCapitalGainTax);

    // Raggruppiamo i valori per tipo di asset per il nuovo grafico
    let assetTypeValues = {};
    for (const isin in portafoglioValoriETF) {
        const value = portafoglioValoriETF[isin];
        let assetType = tickerToAssetType[isin] || 'Non Definito';

        if (!isIt) {
            if (assetType === 'Azioni singole' || assetType === 'Single Stocks') assetType = 'Single Stocks';
            else if (assetType === 'Obbligazioni Singole' || assetType === 'Single Bonds') assetType = 'Single Bonds';
            else if (assetType === 'Oro' || assetType === 'Gold') assetType = 'Gold';
            else if (assetType === 'Liquidità' || assetType === 'Cash') assetType = 'Cash';
            else if (assetType === 'Non Definito' || assetType === 'Undefined') assetType = 'Undefined';
        }

        if (!assetTypeValues[assetType]) {
            assetTypeValues[assetType] = 0;
        }
        assetTypeValues[assetType] += value;
    }

    // Raggruppiamo i valori per Ticker per il grafico a ciambella per maggiore leggibilità
    let portafoglioValoriTicker = {};
    for (const isin in portafoglioValoriETF) {
        const ticker = isinToTickerMap[isin] || isin;
        portafoglioValoriTicker[ticker] = portafoglioValoriETF[isin];
    }

    // Salvataggio snapshot per l'analisi AI
    window.portfolioSnapshot = {
        investito: formatEuro(capitaleInvestitoNetto),
        valore: formatEuro(valoreAttualePortafoglio),
        rendimento: rendimentoReale.toFixed(2),
        guadagno: formatEuro(guadagnoTotale),
        allocazione: Object.keys(portafoglioValoriTicker).map(t => `${t}: ${formatEuro(portafoglioValoriTicker[t])}`).join('\n')
    };

    disegnaGraficoCiambella(portafoglioValoriTicker);
    disegnaGraficoAssetType(assetTypeValues);

    // Disegno grafico storico scaricando i dati dal server Python
    await caricaDisegnaAndamentoReale(erroriPrezzoLive);
}

// 3. GRAFICO A CIAMBELLA
function disegnaGraficoCiambella(datiRaggruppati) {
    const etichetteBase = Object.keys(datiRaggruppati);
    const valori = Object.values(datiRaggruppati);
    const totale = valori.reduce((acc, val) => acc + val, 0);

    // Aggiungiamo la percentuale alle etichette per mostrarla nella legenda
    const etichette = etichetteBase.map((etichetta, indice) => {
        let percentuale = totale > 0 ? ((valori[indice] / totale) * 100).toFixed(1) : 0;
        return `${etichetta} (${percentuale}%)`;
    });

    const ctx = document.getElementById('graficoAllocazione').getContext('2d');

    if (mioGrafico !== null) mioGrafico.destroy();

    mioGrafico = new Chart(ctx, {
        type: 'doughnut',
        data: {
            labels: etichette,
            datasets: [{
                data: valori,
                backgroundColor: ['#f8b4cb', '#8fd9c2', '#a3c2e0', '#f9c595', '#d4a5d9', '#f2db94'],
                borderWidth: 2,
                borderColor: '#ffffff'
            }]
        },
        options: {
            responsive: true, maintainAspectRatio: false,
            plugins: {
                legend: { position: (ctx) => (ctx.chart.width < 500 ? 'bottom' : 'right') },
                tooltip: {
                    callbacks: {
                        label: function (context) {
                            let label = context.label || '';
                            if (label) {
                                label += ': ';
                            }
                            // Formattiamo anche il valore interno al tooltip in Euro
                            label += formatEuro(context.raw);
                            return label;
                        }
                    }
                }
            }
        }
    });
}

// 3.1 GRAFICO A CIAMBELLA PER TIPO ASSET
function disegnaGraficoAssetType(datiRaggruppati) {
    let isIt = document.documentElement.lang === 'it';
    const etichetteBase = Object.keys(datiRaggruppati);
    const valori = Object.values(datiRaggruppati);
    const totale = valori.reduce((acc, val) => acc + val, 0);

    const etichette = etichetteBase.map((etichetta, indice) => {
        let percentuale = totale > 0 ? ((valori[indice] / totale) * 100).toFixed(1) : 0;
        return `${etichetta} (${percentuale}%)`;
    });

    const ctx = document.getElementById('graficoAssetType').getContext('2d');

    if (graficoAssetTypeObj !== null) graficoAssetTypeObj.destroy();

    graficoAssetTypeObj = new Chart(ctx, {
        type: 'doughnut',
        data: {
            labels: etichette,
            datasets: [{
                label: isIt ? 'Allocazione per Tipo Asset' : 'Asset Type Allocation',
                data: valori,
                backgroundColor: ['#6f42c1', '#e83e8c', '#fd7e14', '#20c997', '#17a2b8', '#6610f2', '#ffc107'],
                borderWidth: 2,
                borderColor: '#ffffff'
            }]
        },
        options: {
            responsive: true, maintainAspectRatio: false,
            plugins: {
                legend: { position: (ctx) => (ctx.chart.width < 500 ? 'bottom' : 'right') },
                tooltip: {
                    callbacks: {
                        label: function (context) {
                            return context.label.split(' (')[0] + ': ' + formatEuro(context.raw);
                        }
                    }
                }
            }
        }
    });
}

// 4. SCARICA DATI STORICI DA PYTHON
async function caricaDisegnaAndamentoReale() {
    try {
        let risposta = await fetch('/api/historical_performance?portfolio_id=' + activePortfolioId);

        if (risposta.ok) {
            datiStoriciGlobal = await risposta.json();

            document.getElementById('loading-grafico').style.display = 'none';
            document.getElementById('graficoAndamento').style.display = 'block';

            if (datiStoriciGlobal.date.length === 0) {
                datiStoriciGlobal.date = ["Oggi"];
                datiStoriciGlobal.investito = [0];
                datiStoriciGlobal.values = [0];
                datiStoriciGlobal.dividends = [0];
                datiStoriciGlobal.tickers = {};
            }

            // Calcolo Volatilità e Sharpe Ratio globali
            let metricheRischio = calcolaVolatilitaESharpe(datiStoriciGlobal.values, datiStoriciGlobal.invested);
            document.getElementById("kpi-volatilita").innerText = (metricheRischio.volatilita * 100).toFixed(2) + "%";
            let kpiSharpe = document.getElementById("kpi-sharpe");
            kpiSharpe.innerText = metricheRischio.sharpe.toFixed(2);
            if (metricheRischio.sharpe >= 1) kpiSharpe.className = "kpi-valore kpi-verde";
            else if (metricheRischio.sharpe >= 0) kpiSharpe.className = "kpi-valore kpi-neutro";
            else kpiSharpe.className = "kpi-valore kpi-rosso";

            // --- Generazione bottoni Ticker per il filtro dinamico ---
            let isinMap = datiStoriciGlobal.isin_map || {};
            let tickerContainer = document.getElementById('ticker-buttons-container');
            tickerContainer.innerHTML = '';
            if (datiStoriciGlobal.tickers) {
                activeTickers = Object.keys(datiStoriciGlobal.tickers); // Di base li selezioniamo tutti
                if (activeTickers.length > 0) {
                    document.getElementById('filter-ticker').style.display = 'flex';
                    activeTickers.forEach(isin => {
                        let btn = document.createElement('button');
                        btn.className = 'btn-filter active';
                        let ticker = isinMap[isin] || isin;
                        btn.innerText = ticker.toUpperCase();
                        btn.onclick = (e) => {
                            btn.classList.toggle('active');
                            if (btn.classList.contains('active')) activeTickers.push(isin);
                            else activeTickers = activeTickers.filter(t => t !== isin);
                            aggiornaGraficoAndamento();
                        };
                        tickerContainer.appendChild(btn);
                    });
                } else {
                    document.getElementById('filter-ticker').style.display = 'none';
                }
            }

            // Calcola e aggiorna il grafico in base ai filtri correnti
            aggiornaGraficoAndamento();
        }
    } catch (error) {
        console.error("Errore nel recupero storico:", error);
        document.getElementById('loading-grafico').innerText = "Errore nel caricamento dei dati storici.";
    }
}

// 5. CALCOLO METRICHE E AGGIORNAMENTO GRAFICO A LINEE
function aggiornaGraficoAndamento() {
    if (!datiStoriciGlobal || !datiStoriciGlobal.date || datiStoriciGlobal.date.length === 0) return;

    let dateAll = datiStoriciGlobal.date;

    // --- AGGREGAZIONE VALORI BASATA SUI TICKER SELEZIONATI ---
    let valoriAll = new Array(dateAll.length).fill(0);
    let investitoAll = new Array(dateAll.length).fill(0);
    let dividendiAll = new Array(dateAll.length).fill(0);

    if (datiStoriciGlobal.tickers && activeTickers.length > 0) {
        activeTickers.forEach(ticker => {
            if (datiStoriciGlobal.tickers[ticker]) {
                let dataTicker = datiStoriciGlobal.tickers[ticker];
                for (let i = 0; i < dateAll.length; i++) {
                    valoriAll[i] += dataTicker.values[i];
                    investitoAll[i] += dataTicker.invested[i];
                    if (dataTicker.dividends) {
                        dividendiAll[i] += dataTicker.dividends[i];
                    }
                }
            }
        });
    } else if (!datiStoriciGlobal.tickers) {
        // Fallback in caso di mancanza del campo JSON
        valoriAll = datiStoriciGlobal.values;
        investitoAll = datiStoriciGlobal.invested;
        if (datiStoriciGlobal.dividends) {
            dividendiAll = datiStoriciGlobal.dividends;
        }
    }

    // --- FILTRO: PERIODO ---
    let startIndex = 0;
    if (currentPeriodoAndamento !== 'All') {
        let dateOggi = new Date(dateAll[dateAll.length - 1]);
        let anniSottrazione = 0;
        let mesiSottrazione = 0;

        if (currentPeriodoAndamento === '5y') anniSottrazione = 5;
        else if (currentPeriodoAndamento === '2y') anniSottrazione = 2;
        else if (currentPeriodoAndamento === '1y') anniSottrazione = 1;
        else if (currentPeriodoAndamento === '6m') mesiSottrazione = 6;
        else if (currentPeriodoAndamento === '3m') mesiSottrazione = 3;
        else if (currentPeriodoAndamento === '2m') mesiSottrazione = 2;
        else if (currentPeriodoAndamento === '1m') mesiSottrazione = 1;

        if (anniSottrazione > 0 || mesiSottrazione > 0) {
            let dateCutoff = new Date(dateOggi);
            if (anniSottrazione > 0) dateCutoff.setFullYear(dateOggi.getFullYear() - anniSottrazione);
            if (mesiSottrazione > 0) dateCutoff.setMonth(dateOggi.getMonth() - mesiSottrazione);

            let cutoffStr = dateCutoff.toISOString().split('T')[0];
            startIndex = dateAll.findIndex(d => d >= cutoffStr);
            if (startIndex === -1) startIndex = 0; // Se lo storico è più corto, prendi tutto
        }
    }

    let dateSlice = dateAll.slice(startIndex);
    let valoriSlice = valoriAll.slice(startIndex);
    let investitoSlice = investitoAll.slice(startIndex);
    let dividendiSlice = dividendiAll.slice(startIndex);

    // --- FILTRO: METRICA ---
    let datasetsConfig = [];
    let formatoValuta = true;
    let kpiValue = 0;

    if (currentMetricaAndamento === 'Valore') {
        datasetsConfig = [
            { label: 'Valore Portafoglio', data: valoriSlice, borderColor: '#28a745', backgroundColor: 'transparent', borderWidth: 2, tension: 0.1, pointRadius: 0 },
            { label: 'Totale Investito', data: investitoSlice, borderColor: '#adb5bd', borderDash: [5, 5], backgroundColor: 'transparent', borderWidth: 2, tension: 0.1, pointRadius: 0 }
        ];

        if (mostraDividendi) {
            let valoreConDividendiSlice = valoriSlice.map((v, i) => v + (dividendiSlice[i] || 0));
            datasetsConfig.push({ label: 'Valore + Dividendi', data: valoreConDividendiSlice, borderColor: '#ffc107', backgroundColor: 'transparent', borderWidth: 2, tension: 0.1, pointRadius: 0, borderDash: [4, 4] });
            kpiValue = valoreConDividendiSlice[valoreConDividendiSlice.length - 1];
        } else {
            kpiValue = valoriSlice[valoriSlice.length - 1];
        }
    }
    else if (currentMetricaAndamento === 'Guadagno') {
        // Guadagno = Valore - Investito
        let guadagnoSlice = valoriSlice.map((v, i) => v - investitoSlice[i]);
        datasetsConfig = [
            { label: 'Guadagno', data: guadagnoSlice, borderColor: '#0d6efd', backgroundColor: 'transparent', borderWidth: 2, tension: 0.1, pointRadius: 0 }
        ];

        if (mostraDividendi) {
            let guadagnoConDividendiSlice = guadagnoSlice.map((v, i) => v + (dividendiSlice[i] || 0));
            datasetsConfig.push({ label: 'Guadagno Totale (con Dividendi)', data: guadagnoConDividendiSlice, borderColor: '#17a2b8', backgroundColor: 'transparent', borderWidth: 2, tension: 0.1, pointRadius: 0, borderDash: [4, 4] });
            kpiValue = guadagnoConDividendiSlice[guadagnoConDividendiSlice.length - 1];
        } else {
            kpiValue = guadagnoSlice[guadagnoSlice.length - 1];
        }
    }
    else if (currentMetricaAndamento === 'TWR') {
        formatoValuta = false;
        // Calcolo esatto del Time-Weighted Return (TWR)
        let twrSlice = [0]; // Il primo giorno del periodo di analisi parte sempre da 0%
        let twrDivSlice = [0];
        let fattoreCumulativo = 1.0;
        let fattoreCumulativoDiv = 1.0;

        for (let i = 1; i < valoriSlice.length; i++) {
            let v_prev = valoriSlice[i - 1];
            let inv_prev = investitoSlice[i - 1];
            let cash_flow_oggi = investitoSlice[i] - inv_prev;

            let base_calcolo = v_prev + cash_flow_oggi;
            let rendimento_giornaliero = 0;

            if (base_calcolo > 0) {
                rendimento_giornaliero = (valoriSlice[i] - base_calcolo) / base_calcolo;
            }

            fattoreCumulativo *= (1 + rendimento_giornaliero);
            twrSlice.push((fattoreCumulativo - 1) * 100);

            if (mostraDividendi) {
                let div_prev = dividendiSlice[i - 1] || 0;
                let div_oggi = dividendiSlice[i] || 0;
                let cash_flow_div = div_oggi - div_prev;
                let base_calcolo_div = (v_prev + div_prev) + cash_flow_oggi;
                let rendimento_giornaliero_div = 0;

                if (base_calcolo_div > 0) {
                    rendimento_giornaliero_div = ((valoriSlice[i] + div_oggi) - base_calcolo_div) / base_calcolo_div;
                }
                fattoreCumulativoDiv *= (1 + rendimento_giornaliero_div);
                twrDivSlice.push((fattoreCumulativoDiv - 1) * 100);
            }
        }

        datasetsConfig = [
            { label: 'TWR (%)', data: twrSlice, borderColor: '#6f42c1', backgroundColor: 'transparent', borderWidth: 2, tension: 0.1, pointRadius: 0 }
        ];

        if (mostraDividendi) {
            datasetsConfig.push({ label: 'TWR + Dividendi (%)', data: twrDivSlice, borderColor: '#e83e8c', backgroundColor: 'transparent', borderWidth: 2, tension: 0.1, pointRadius: 0, borderDash: [4, 4] });
            kpiValue = twrDivSlice[twrDivSlice.length - 1];
        } else {
            kpiValue = twrSlice[twrSlice.length - 1];
        }
    }

    // --- AGGIORNAMENTO KPI IN ALTO AL GRAFICO ---
    document.getElementById('andamento-kpi-label').innerText = currentMetricaAndamento + " (" + currentPeriodoAndamento + ")";
    let kpiDom = document.getElementById('andamento-valore-top');

    if (formatoValuta) {
        kpiDom.innerText = formatEuro(kpiValue);
        kpiDom.style.color = (currentMetricaAndamento === 'Guadagno' && kpiValue < 0) ? '#dc3545' : '#212529';
    } else {
        let segno = kpiValue > 0 ? '+' : '';
        kpiDom.innerText = segno + kpiValue.toFixed(2) + "%";
        kpiDom.style.color = kpiValue >= 0 ? '#28a745' : '#dc3545';
    }

    // --- DISEGNO EFFETTIVO DEL GRAFICO CON ZOOM PLUG-IN ---
    const ctx = document.getElementById('graficoAndamento').getContext('2d');
    if (graficoAndamentoLinee !== null) {
        graficoAndamentoLinee.destroy();
    }

    document.getElementById('selection-stats').style.display = 'none';

    window.currentValoriSlice = valoriSlice;
    window.currentInvestitoSlice = investitoSlice;
    window.currentDividendiSlice = dividendiSlice;
    window.currentDateSlice = dateSlice;

    graficoAndamentoLinee = new Chart(ctx, {
        type: 'line',
        data: { labels: dateSlice, datasets: datasetsConfig },
        options: {
            responsive: true, maintainAspectRatio: false, interaction: { mode: 'index', intersect: false },
            plugins: {
                legend: { position: 'top', align: 'start', labels: { usePointStyle: true, boxWidth: 10 } },
                tooltip: {
                    callbacks: {
                        label: function (context) {
                            if (formatoValuta) return context.dataset.label + ': ' + formatEuro(context.raw);
                            else return context.dataset.label + ': ' + context.raw.toFixed(2) + '%';
                        }
                    }
                },
                zoom: {
                    zoom: {
                        wheel: { enabled: true, speed: 0.05 },
                        pinch: { enabled: true }, // Zoom con dita da mobile
                        drag: { enabled: true, backgroundColor: 'rgba(13, 110, 253, 0.2)' }, // Selezione con trascinamento
                        mode: 'x', // Abilita lo zoom sull'asse orizzontale
                        onZoomComplete: function ({ chart }) { aggiornaStatsSelezione(chart); }
                    },
                    pan: {
                        enabled: true,
                        mode: 'x', // Permette di trascinare orizzontalmente
                        modifierKey: 'ctrl', // Premi Ctrl per il pan orizzontale anzichè selezionare
                        onPanComplete: function ({ chart }) { aggiornaStatsSelezione(chart); }
                    }
                }
            },
            scales: {
                x: { grid: { display: false }, ticks: { maxTicksLimit: 7 } },
                y: {
                    grid: { color: '#f1f3f5', drawBorder: false },
                    ticks: {
                        callback: function (value) {
                            if (formatoValuta) return '€' + value.toLocaleString('it-IT');
                            else return value.toFixed(1) + '%';
                        }
                    }
                }
            }
        }
    });

    // --- AGGIORNAMENTO GRAFICI AVANZATI ---
    aggiornaGraficiAvanzati();
}

// 5.1 CALCOLO E DISEGNO GRAFICI AVANZATI (Rendimenti Annuali e Drawdown)
function aggiornaGraficiAvanzati() {
    if (!datiStoriciGlobal || !datiStoriciGlobal.date || datiStoriciGlobal.date.length === 0) return;

    let dateAll = datiStoriciGlobal.date;

    // Aggregazione valori basata sui ticker selezionati
    let valoriAll = new Array(dateAll.length).fill(0);
    let investitoAll = new Array(dateAll.length).fill(0);

    if (datiStoriciGlobal.tickers && activeTickers.length > 0) {
        activeTickers.forEach(ticker => {
            if (datiStoriciGlobal.tickers[ticker]) {
                let dataTicker = datiStoriciGlobal.tickers[ticker];
                for (let i = 0; i < dateAll.length; i++) {
                    valoriAll[i] += dataTicker.values[i];
                    investitoAll[i] += dataTicker.invested[i];
                }
            }
        });
    } else if (!datiStoriciGlobal.tickers) {
        valoriAll = datiStoriciGlobal.values;
        investitoAll = datiStoriciGlobal.invested;
    }

    // --- FILTRO: PERIODO ---
    let startIndex = 0;
    if (currentPeriodoAndamento !== 'All') {
        let dateOggi = new Date(dateAll[dateAll.length - 1]);
        let anniSottrazione = 0;
        let mesiSottrazione = 0;

        if (currentPeriodoAndamento === '5y') anniSottrazione = 5;
        else if (currentPeriodoAndamento === '2y') anniSottrazione = 2;
        else if (currentPeriodoAndamento === '1y') anniSottrazione = 1;
        else if (currentPeriodoAndamento === '6m') mesiSottrazione = 6;
        else if (currentPeriodoAndamento === '3m') mesiSottrazione = 3;
        else if (currentPeriodoAndamento === '2m') mesiSottrazione = 2;
        else if (currentPeriodoAndamento === '1m') mesiSottrazione = 1;

        if (anniSottrazione > 0 || mesiSottrazione > 0) {
            let dateCutoff = new Date(dateOggi);
            if (anniSottrazione > 0) dateCutoff.setFullYear(dateOggi.getFullYear() - anniSottrazione);
            if (mesiSottrazione > 0) dateCutoff.setMonth(dateOggi.getMonth() - mesiSottrazione);

            let cutoffStr = dateCutoff.toISOString().split('T')[0];
            startIndex = dateAll.findIndex(d => d >= cutoffStr);
            if (startIndex === -1) startIndex = 0;
        }
    }

    let dateSlice = dateAll.slice(startIndex);
    let valoriSlice = valoriAll.slice(startIndex);
    let investitoSlice = investitoAll.slice(startIndex);

    // --- CALCOLO RENDIMENTI ANNUALI E TWR CUMULATIVO ---
    let rendimentiAnnuali = {};
    let twrCumulativo = [0];
    let fattoreCumulativoAll = 1.0;

    let currentYear = "";
    let fattoreCumulativoAnno = 1.0;

    for (let i = 1; i < valoriSlice.length; i++) {
        let dateObj = new Date(dateSlice[i]);
        let year = dateObj.getFullYear().toString();

        if (year !== currentYear) {
            if (currentYear !== "") {
                rendimentiAnnuali[currentYear] = (fattoreCumulativoAnno - 1) * 100;
            }
            currentYear = year;
            fattoreCumulativoAnno = 1.0;
        }

        let v_prev = valoriSlice[i - 1];
        let inv_prev = investitoSlice[i - 1];
        let cash_flow_oggi = investitoSlice[i] - inv_prev;

        let base_calcolo = v_prev + cash_flow_oggi;
        let rendimento_giornaliero = 0;

        if (base_calcolo > 0) {
            rendimento_giornaliero = (valoriSlice[i] - base_calcolo) / base_calcolo;
        }

        fattoreCumulativoAnno *= (1 + rendimento_giornaliero);
        fattoreCumulativoAll *= (1 + rendimento_giornaliero);

        twrCumulativo.push((fattoreCumulativoAll - 1) * 100);
    }
    if (currentYear !== "") {
        rendimentiAnnuali[currentYear] = (fattoreCumulativoAnno - 1) * 100;
    }

    // --- CALCOLO DRAWDOWN SUL TWR CUMULATIVO ---
    let drawdowns = [0];
    let peakTwr = twrCumulativo[0] !== undefined ? twrCumulativo[0] : 0;
    let maxDrawdown = 0;
    let sumDrawdown = 0;
    let drawdownCount = 0;
    let currentDuration = 0;
    let maxDuration = 0;

    for (let i = 1; i < twrCumulativo.length; i++) {
        if (twrCumulativo[i] > peakTwr) {
            peakTwr = twrCumulativo[i];
        }

        let dd = 0;
        let peakValueFactor = 1 + peakTwr / 100;
        let currentValueFactor = 1 + twrCumulativo[i] / 100;

        if (peakValueFactor > 0) {
            dd = (currentValueFactor / peakValueFactor - 1) * 100;
        }

        drawdowns.push(dd);

        if (dd < -0.01) { // Tolleranza per arrotondamenti
            currentDuration++;
            if (currentDuration > maxDuration) maxDuration = currentDuration;
            if (dd < maxDrawdown) maxDrawdown = dd;
            sumDrawdown += dd;
            drawdownCount++;
        } else {
            currentDuration = 0;
        }
    }

    let avgDrawdown = drawdownCount > 0 ? sumDrawdown / drawdownCount : 0;

    // --- DISEGNO GRAFICO RENDIMENTI ANNUALI ---
    let labelsAnni = Object.keys(rendimentiAnnuali);
    let dataAnni = Object.values(rendimentiAnnuali);
    let bgColorsAnni = dataAnni.map(v => v >= 0 ? 'rgba(40, 167, 69, 0.7)' : 'rgba(220, 53, 69, 0.7)');
    let borderColorsAnni = dataAnni.map(v => v >= 0 ? '#28a745' : '#dc3545');

    const ctxAnni = document.getElementById('graficoRendimentiAnnuali').getContext('2d');
    if (graficoAnniObj !== null) graficoAnniObj.destroy();
    graficoAnniObj = new Chart(ctxAnni, {
        type: 'bar',
        data: {
            labels: labelsAnni,
            datasets: [{
                label: 'Rendimento Annuale (%)',
                data: dataAnni,
                backgroundColor: bgColorsAnni,
                borderColor: borderColorsAnni,
                borderWidth: 1
            }]
        },
        options: {
            responsive: true, maintainAspectRatio: false,
            plugins: {
                legend: { display: false },
                tooltip: { callbacks: { label: function (context) { return context.raw.toFixed(2) + '%'; } } }
            },
            scales: { y: { ticks: { callback: function (value) { return value.toFixed(2) + '%'; } } } }
        }
    });

    // --- DISEGNO GRAFICO DRAWDOWN ---
    const ctxDD = document.getElementById('graficoDrawdown').getContext('2d');
    if (graficoDDObj !== null) graficoDDObj.destroy();
    graficoDDObj = new Chart(ctxDD, {
        type: 'line',
        data: {
            labels: dateSlice,
            datasets: [{
                label: 'Drawdown (%)',
                data: drawdowns,
                borderColor: '#dc3545',
                backgroundColor: 'rgba(220, 53, 69, 0.1)',
                borderWidth: 1.5,
                fill: true,
                pointRadius: 0,
                tension: 0.1
            }]
        },
        options: {
            responsive: true, maintainAspectRatio: false,
            interaction: { mode: 'index', intersect: false },
            plugins: {
                legend: { display: false },
                tooltip: { callbacks: { label: function (context) { return context.raw.toFixed(2) + '%'; } } }
            },
            scales: {
                x: { grid: { display: false }, ticks: { maxTicksLimit: 7 } },
                y: { grid: { color: '#f1f3f5' }, ticks: { callback: function (value) { return value + '%'; } }, max: 0 }
            }
        }
    });

    // --- AGGIORNAMENTO STATS DRAWDOWN ---
    document.getElementById('drawdown-stats').innerHTML = `
                <div><strong>Max DD:</strong> <span style="color: #dc3545;">${maxDrawdown.toFixed(2)}%</span></div>
                <div><strong>DD Medio:</strong> <span>${avgDrawdown.toFixed(2)}%</span></div>
                <div><strong>Durata Max:</strong> <span>${maxDuration} gg</span></div>
            `;

    aggiornaGraficoBenchmark();
}

// 5.2 AGGIORNAMENTO GRAFICO CONFRONTO BENCHMARK
function aggiornaGraficoBenchmark() {
    if (!datiStoriciGlobal || !datiStoriciGlobal.date || datiStoriciGlobal.date.length === 0) return;

    let dateAll = datiStoriciGlobal.date;

    // Mantieni coerenza con il filtro "Periodo" selezionato globalmente
    let startIndex = 0;
    if (currentPeriodoAndamento !== 'All') {
        let dateOggi = new Date(dateAll[dateAll.length - 1]);
        let anniSottrazione = 0;
        let mesiSottrazione = 0;

        if (currentPeriodoAndamento === '5y') anniSottrazione = 5;
        else if (currentPeriodoAndamento === '2y') anniSottrazione = 2;
        else if (currentPeriodoAndamento === '1y') anniSottrazione = 1;
        else if (currentPeriodoAndamento === '6m') mesiSottrazione = 6;
        else if (currentPeriodoAndamento === '3m') mesiSottrazione = 3;
        else if (currentPeriodoAndamento === '2m') mesiSottrazione = 2;
        else if (currentPeriodoAndamento === '1m') mesiSottrazione = 1;

        if (anniSottrazione > 0 || mesiSottrazione > 0) {
            let dateCutoff = new Date(dateOggi);
            if (anniSottrazione > 0) dateCutoff.setFullYear(dateOggi.getFullYear() - anniSottrazione);
            if (mesiSottrazione > 0) dateCutoff.setMonth(dateOggi.getMonth() - mesiSottrazione);

            let cutoffStr = dateCutoff.toISOString().split('T')[0];
            startIndex = dateAll.findIndex(d => d >= cutoffStr);
            if (startIndex === -1) startIndex = 0;
        }
    }

    let dateSlice = dateAll.slice(startIndex);

    let valoriAll = new Array(dateAll.length).fill(0);
    let investitoAll = new Array(dateAll.length).fill(0);
    let dividendiAll = new Array(dateAll.length).fill(0);

    if (datiStoriciGlobal.tickers && activeTickers.length > 0) {
        activeTickers.forEach(ticker => {
            if (datiStoriciGlobal.tickers[ticker]) {
                let dataTicker = datiStoriciGlobal.tickers[ticker];
                for (let i = 0; i < dateAll.length; i++) {
                    valoriAll[i] += dataTicker.values[i];
                    investitoAll[i] += dataTicker.invested[i];
                    if (dataTicker.dividends) dividendiAll[i] += dataTicker.dividends[i];
                }
            }
        });
    } else if (!datiStoriciGlobal.tickers) {
        valoriAll = datiStoriciGlobal.values;
        investitoAll = datiStoriciGlobal.invested;
        if (datiStoriciGlobal.dividends) dividendiAll = datiStoriciGlobal.dividends;
    }

    let valoriSlice = valoriAll.slice(startIndex);
    let investitoSlice = investitoAll.slice(startIndex);
    let dividendiSlice = dividendiAll.slice(startIndex);

    let twrPortafoglio = [0];
    let fattoreCumulativo = 1.0;

    for (let i = 1; i < valoriSlice.length; i++) {
        let v_prev = valoriSlice[i - 1];
        let inv_prev = investitoSlice[i - 1];
        let cash_flow_oggi = investitoSlice[i] - inv_prev;

        let base_calcolo = v_prev + cash_flow_oggi;

        if (mostraDividendi) {
            let div_prev = dividendiSlice[i - 1] || 0;
            let div_oggi = dividendiSlice[i] || 0;
            base_calcolo = (v_prev + div_prev) + cash_flow_oggi;
            let r = 0;
            if (base_calcolo > 0) r = ((valoriSlice[i] + div_oggi) - base_calcolo) / base_calcolo;
            fattoreCumulativo *= (1 + r);
        } else {
            let r = 0;
            if (base_calcolo > 0) r = (valoriSlice[i] - base_calcolo) / base_calcolo;
            fattoreCumulativo *= (1 + r);
        }

        twrPortafoglio.push((fattoreCumulativo - 1) * 100);
    }

    let selectedBenchmark = document.getElementById('select-benchmark').value;
    let bPricesAll = datiStoriciGlobal.benchmarks ? datiStoriciGlobal.benchmarks[selectedBenchmark] : null;
    let twrBenchmark = new Array(dateSlice.length).fill(0);

    if (bPricesAll) {
        let bPricesSlice = bPricesAll.slice(startIndex);
        let startPrice = 0;
        // Cerca il primo giorno valido dall'inizio del periodo in cui il benchmark era già scambiabile
        for (let i = 0; i < bPricesSlice.length; i++) {
            if (bPricesSlice[i] > 0) {
                startPrice = bPricesSlice[i];
                break;
            }
        }

        if (startPrice > 0) {
            for (let i = 0; i < bPricesSlice.length; i++) {
                if (bPricesSlice[i] > 0) {
                    twrBenchmark[i] = ((bPricesSlice[i] - startPrice) / startPrice) * 100;
                } else if (i > 0) {
                    twrBenchmark[i] = twrBenchmark[i - 1];
                }
            }
        }
    }

    const ctxB = document.getElementById('graficoBenchmark').getContext('2d');
    if (graficoBenchmarkObj !== null) graficoBenchmarkObj.destroy();
    graficoBenchmarkObj = new Chart(ctxB, {
        type: 'line',
        data: {
            labels: dateSlice,
            datasets: [
                {
                    label: 'Portafoglio (TWR %)',
                    data: twrPortafoglio,
                    borderColor: '#6f42c1',
                    backgroundColor: 'transparent',
                    borderWidth: 2,
                    tension: 0.1,
                    pointRadius: 0
                },
                {
                    label: selectedBenchmark + ' (TWR %)',
                    data: twrBenchmark,
                    borderColor: '#fd7e14',
                    backgroundColor: 'transparent',
                    borderWidth: 2,
                    borderDash: [5, 5],
                    tension: 0.1,
                    pointRadius: 0
                }
            ]
        },
        options: {
            responsive: true, maintainAspectRatio: false,
            interaction: { mode: 'index', intersect: false },
            plugins: {
                legend: { position: 'top' },
                tooltip: { callbacks: { label: function (context) { return context.dataset.label + ': ' + context.raw.toFixed(2) + '%'; } } }
            },
            scales: {
                x: { grid: { display: false }, ticks: { maxTicksLimit: 7 } },
                y: { grid: { color: '#f1f3f5' }, ticks: { callback: function (value) { return value + '%'; } } }
            }
        }
    });
}

// 5.3 ANALISI GEMINI AI
async function chiediAnalisiGemini() {
    if (!window.portfolioSnapshot) {
        alert(window.Translations.noPortfolioData || "No portfolio data available.");
        return;
    }

    const modal = document.getElementById('gemini-modal');
    const content = document.getElementById('gemini-content');
    modal.style.display = 'flex';
    let isIt = document.documentElement.lang === 'it';
    content.innerHTML = '<div style="text-align:center; padding:30px; font-size:1.1em; color:#6c757d;">⏳ ' + (isIt ? 'Analisi del portafoglio in corso...' : 'Analyzing portfolio...') + '</div>';

    try {
        let res = await fetch('/api/analyze_portfolio', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                ...window.portfolioSnapshot,
                portfolio_id: activePortfolioId
            })
        });
        let data = await res.json();
        if (res.ok) {
            let formattedText = data.analisi.replace(/### (.*?)\n/g, '<h4>$1</h4>').replace(/## (.*?)\n/g, '<h3>$1</h3>').replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>').replace(/\*(.*?)\*/g, '<em>$1</em>').replace(/\n/g, '<br>');
            content.innerHTML = formattedText;
        } else {
            content.innerHTML = '<span style="color:#dc3545; font-weight:bold;">❌ Errore: ' + (data.errore || 'Unknown error') + '</span>';
        }
    } catch (e) {
        content.innerHTML = '<span style="color:#dc3545; font-weight:bold;">❌ Errore di rete durante la richiesta a Gemini.</span>';
    }
}

// 6. AGGIUNTA TRANSAZIONE 
async function aggiungiTransazione() {
    let asset_name = document.getElementById("asset_name").value.trim();
    let date = document.getElementById("date").value;
    let asset_type = document.getElementById("asset_type").value;
    let price_per_share = parseFloat(document.getElementById("price_per_share").value) || 0;
    let fees = parseFloat(document.getElementById("fees").value) || 0;
    let quantity = parseFloat(document.getElementById("quantity").value) || 0;
    let type = document.querySelector('input[name="type"]:checked').value;
    // Ticker override: usa il valore mostrato nel campo (già auto-risolto o modificato dall'utente)
    let ticker_override = (document.getElementById("ticker_override") || {}).value || '';

    if (!asset_name || !date || !price_per_share || !quantity) { alert("Compila tutti i campi principali prima di salvare."); return; }

    let totale = price_per_share * quantity;
    let nuovaTransazione = {
        date: date,
        asset_name: asset_name,
        operation_type: type,
        price_per_share: price_per_share,
        fees: fees,
        quantity: quantity,
        total_value: totale,
        asset_type: asset_type,
        ticker: ticker_override.trim() // vuoto = il backend risolve automaticamente
    };

    try {
        await fetch('/api/transactions?portfolio_id=' + activePortfolioId, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(nuovaTransazione)
        });

        document.getElementById("asset_name").value = "";
        document.getElementById("price_per_share").value = "";
        document.getElementById("fees").value = "0";
        document.getElementById("quantity").value = "1";
        document.querySelector('input[name="type"][value="Buy"]').checked = true;
        // Reset campo ticker override
        let overrideInput = document.getElementById("ticker_override");
        if (overrideInput) { overrideInput.value = ''; }
        let overrideGroup = document.getElementById('ticker-override-group');
        if (overrideGroup) { overrideGroup.style.display = 'none'; }
        let status = document.getElementById('ticker-resolve-status');
        if (status) { status.textContent = ''; }

        document.getElementById('graficoAndamento').style.display = 'none';
        document.getElementById('loading-grafico').style.display = 'block';
        document.getElementById('loading-grafico').innerText = "Scarico dati aggiornati dal mercato...";

        caricaDati();
    } catch (error) { alert("Errore durante il salvataggio."); }
}

// 7. ELIMINAZIONE TRANSAZIONE
async function eliminaTransazione(id) {
    let conferma = confirm("Sei sicuro di voler eliminare questa transazione?");
    if (conferma) {
        try {
            let risposta = await fetch(`/api/transactions/${id}`, { method: 'DELETE' });
            if (risposta.ok) {
                document.getElementById('graficoAndamento').style.display = 'none';
                document.getElementById('loading-grafico').style.display = 'block';
                document.getElementById('loading-grafico').innerText = "Ricalcolo andamento storico...";
                caricaDati();
            }
        } catch (error) { alert("Errore di rete."); }
    }
}

// 7.0 MODIFICA TRANSAZIONE INVESTIMENTI
let _editIsinDebounceTimer = null;
function onEditIsinInput(val) {
    clearTimeout(_editIsinDebounceTimer);
    let isin = val.trim().toUpperCase();
    let status = document.getElementById('edit-inv-ticker-status');
    let overrideInput = document.getElementById('edit-inv-ticker');
    if (!status || !overrideInput) return;

    let isValidIsin = /^[A-Z]{2}[A-Z0-9]{10}$/.test(isin) && !isin.startsWith('IT');
    if (!isValidIsin) {
        status.textContent = '';
        return;
    }
    status.textContent = '⏳ Risoluzione...';
    status.style.color = '#6c757d';

    _editIsinDebounceTimer = setTimeout(async () => {
        try {
            let res = await fetch('/api/resolve_ticker?isin=' + encodeURIComponent(isin));
            if (res.ok) {
                let data = await res.json();
                overrideInput.value = data.ticker;
                if (data.ticker !== isin) {
                    status.textContent = '✅ Trovato';
                    status.style.color = '#28a745';
                } else {
                    status.textContent = '⚠️ Non trovato';
                    status.style.color = '#ffc107';
                }
            }
        } catch (e) {
            status.textContent = '❌ Errore';
            status.style.color = '#dc3545';
        }
    }, 600);
}

function modificaTransazioneInvestimenti(id) {
    let t = transazioniValideInvestimenti.find(item => item.id === id);
    if (!t) return;
    
    document.getElementById('edit-inv-id').value = t.id;
    document.getElementById('edit-inv-asset-name').value = t.asset_name || '';
    document.getElementById('edit-inv-ticker').value = t.ticker || '';
    document.getElementById('edit-inv-asset-type').value = t.asset_type || 'ETF';
    document.getElementById('edit-inv-date').value = t.date || '';
    document.getElementById('edit-inv-price').value = t.price_per_share !== undefined ? t.price_per_share : '';
    document.getElementById('edit-inv-fees').value = t.fees !== undefined ? t.fees : 0;
    document.getElementById('edit-inv-quantity').value = t.quantity !== undefined ? t.quantity : 1;
    
    let tipoOp = t.operation_type;
    let rad = document.querySelector(`input[name="edit_inv_type"][value="${tipoOp}"]`);
    if (rad) rad.checked = true;
    else {
        let defaultRad = document.querySelector('input[name="edit_inv_type"][value="Buy"]');
        if (defaultRad) defaultRad.checked = true;
    }
    
    let status = document.getElementById('edit-inv-ticker-status');
    if (status) status.textContent = '';
    
    let modal = document.getElementById('modal-modifica-transazione-investimenti');
    if (modal) modal.style.display = 'flex';
}

function chiudiModalModificaInvestimenti() {
    let modal = document.getElementById('modal-modifica-transazione-investimenti');
    if (modal) modal.style.display = 'none';
}

async function salvaModificaTransazioneInvestimenti() {
    let id = document.getElementById('edit-inv-id').value;
    let asset_name = document.getElementById('edit-inv-asset-name').value.trim();
    let ticker = document.getElementById('edit-inv-ticker').value.trim();
    let asset_type = document.getElementById('edit-inv-asset-type').value;
    let date = document.getElementById('edit-inv-date').value;
    let price_per_share = parseFloat(document.getElementById('edit-inv-price').value) || 0;
    let fees = parseFloat(document.getElementById('edit-inv-fees').value) || 0;
    let quantity = parseFloat(document.getElementById('edit-inv-quantity').value) || 0;
    let typeEl = document.querySelector('input[name="edit_inv_type"]:checked');
    let operation_type = typeEl ? typeEl.value : 'Buy';
    
    if (!asset_name || !date || !price_per_share || !quantity) {
        alert(window.Translations && window.Translations.fillRequiredFields ? window.Translations.fillRequiredFields : "Compila tutti i campi obbligatori prima di salvare.");
        return;
    }
    
    let total_value = price_per_share * quantity;
    let payload = {
        date: date,
        asset_name: asset_name,
        ticker: ticker,
        operation_type: operation_type,
        price_per_share: price_per_share,
        fees: fees,
        quantity: quantity,
        total_value: total_value,
        asset_type: asset_type
    };
    
    try {
        let res = await fetch(`/api/transactions/${id}`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        
        if (!res.ok) {
            let err = await res.json();
            alert(err.errore || "Errore durante il salvataggio");
            return;
        }
        
        chiudiModalModificaInvestimenti();
        
        document.getElementById('graficoAndamento').style.display = 'none';
        document.getElementById('loading-grafico').style.display = 'block';
        document.getElementById('loading-grafico').innerText = "Scarico dati aggiornati dal mercato...";
        
        caricaDati();
    } catch (error) {
        alert("Errore durante il salvataggio.");
    }
}

// 7.2 AGGIORNA TIPO ASSET MASSIVO
async function aggiornaTipoAsset(ticker, nuovoTipo) {
    try {
        let risposta = await fetch('/api/transactions/asset_type?portfolio_id=' + activePortfolioId, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ ticker: ticker, asset_type: nuovoTipo })
        });

        if (risposta.ok) {
            // Ricaricamento per aggiornare i grafici a ciambella e le tabelle
            caricaDati();
        } else {
            alert("Errore durante l'aggiornamento del tipo asset.");
        }
    } catch (error) { alert("Errore di connessione al server."); }
}

// 7.1 SVUOTA PORTAFOGLIO
async function svuotaPortafoglio() {
    let conferma = confirm("ATTENZIONE! Sei sicuro di voler eliminare TUTTE le transazioni dal portafoglio?\n\nTi suggeriamo vivamente di esportare un file CSV come backup prima di procedere.\n\nVuoi davvero continuare e cancellare tutto?");
    if (conferma) {
        try {
            let risposta = await fetch('/api/transactions/all?portfolio_id=' + activePortfolioId, { method: 'DELETE' });
            if (risposta.ok) {
                alert("Tutte le transazioni sono state eliminate.");
                document.getElementById('graficoAndamento').style.display = 'none';
                document.getElementById('loading-grafico').style.display = 'block';
                document.getElementById('loading-grafico').innerText = "Ricalcolo andamento storico...";
                caricaDati();
            } else {
                alert("Errore durante l'eliminazione.");
            }
        } catch (error) { alert("Errore di rete."); }
    }
}

// 8. ESPORTA CSV
function esportaCSV() {
    window.location.href = '/api/export_csv?portfolio_id=' + activePortfolioId;
}

function esportaDB() {
    window.location.href = '/api/backup_db';
}

let currentCsvFile = null;

function openMappingModal(file, headers, sample) {
    currentCsvFile = file;
    let container = document.getElementById('mapping-fields');
    container.innerHTML = '';

    const dbFields = [
        { id: 'date', label: window.document.documentElement.lang === 'it' ? 'Data' : 'Date', required: true },
        { id: 'asset_name', label: window.document.documentElement.lang === 'it' ? 'Strumento (Ticker/ISIN)' : 'Instrument (Ticker/ISIN)', required: true },
        { id: 'operation_type', label: window.document.documentElement.lang === 'it' ? 'Tipo Operazione (Acquisto/Vendita/Div.)' : 'Operation Type (Buy/Sell/Dividend)', required: false },
        { id: 'price_per_share', label: window.document.documentElement.lang === 'it' ? 'Prezzo per Quota' : 'Price per Share', required: false },
        { id: 'fees', label: window.document.documentElement.lang === 'it' ? 'Commissioni' : 'Fees', required: false },
        { id: 'quantity', label: window.document.documentElement.lang === 'it' ? 'Quantità' : 'Quantity', required: false },
        { id: 'total_value', label: window.document.documentElement.lang === 'it' ? 'Controvalore / Totale' : 'Total Value', required: false }
    ];

    let optionsHtml = '<option value="">-- Ignora / Non presente --</option>';
    headers.forEach((h, i) => {
        let sampleText = sample[i] ? ` (e.g., ${sample[i]})` : '';
        optionsHtml += `<option value="${h}">${h}${sampleText}</option>`;
    });

    dbFields.forEach(field => {
        let row = document.createElement('div');
        row.style.display = 'flex';
        row.style.alignItems = 'center';
        row.style.justifyContent = 'space-between';
        let reqStar = field.required ? '<span style="color:red;">*</span>' : '';
        row.innerHTML = `<label style="margin: 0; width: 45%;">${field.label} ${reqStar}</label><select id="map_${field.id}" style="width: 50%; padding: 8px; border-radius: 6px; border: 1px solid #ced4da;">${optionsHtml}</select>`;
        container.appendChild(row);

        // Auto-matching basato su parole chiave
        let select = row.querySelector('select');
        let bestMatch = '';
        let labelLower = field.id.toLowerCase();
        for (let i = 0; i < headers.length; i++) {
            let hLower = headers[i].toLowerCase();
            if (hLower.includes(labelLower) || labelLower.includes(hLower) ||
                (labelLower === 'date' && (hLower.includes('data') || hLower.includes('date'))) ||
                (labelLower === 'asset_name' && (hLower.includes('isin') || hLower.includes('ticker') || hLower.includes('simbolo') || hLower.includes('strumento'))) ||
                (labelLower === 'operation_type' && (hLower.includes('tipo') || hLower.includes('type') || hLower.includes('operazione'))) ||
                (labelLower === 'price_per_share' && (hLower.includes('prezzo') || hLower.includes('price'))) ||
                (labelLower === 'quantity' && (hLower.includes('quant') || hLower.includes('qty'))) ||
                (labelLower === 'total_value' && (hLower.includes('totale') || hLower.includes('total') || hLower.includes('importo') || hLower.includes('controvalore')))
            ) {
                bestMatch = headers[i];
                break;
            }
        }
        if (bestMatch) select.value = bestMatch;
    });

    document.getElementById('csv-mapping-modal').style.display = 'flex';
}

async function confermaMappingCSV() {
    let mapping = {
        date: document.getElementById('map_date').value,
        asset_name: document.getElementById('map_asset_name').value,
        operation_type: document.getElementById('map_operation_type').value,
        price_per_share: document.getElementById('map_price_per_share').value,
        fees: document.getElementById('map_fees').value,
        quantity: document.getElementById('map_quantity').value,
        total_value: document.getElementById('map_total_value').value
    };

    if (!mapping.date || !mapping.asset_name) {
        alert("Compila tutti i campi obbligatori (*).");
        return;
    }

    document.getElementById('csv-mapping-modal').style.display = 'none';
    document.getElementById('loading-grafico').style.display = 'block';
    document.getElementById('loading-grafico').innerText = "Importazione dati personalizzata in corso...";
    document.getElementById('graficoAndamento').style.display = 'none';

    let formData = new FormData();
    formData.append("file", currentCsvFile);
    formData.append("mapping", JSON.stringify(mapping));

    try {
        let risposta = await fetch('/api/import_custom_csv?portfolio_id=' + activePortfolioId, { method: 'POST', body: formData });
        let result = await risposta.json();
        if (risposta.ok) { alert(result.messaggio); caricaDati(); } else { alert(result.errore || "Errore durante l'importazione."); caricaDati(); }
    } catch (error) { alert("Errore di rete durante l'importazione."); } finally { currentCsvFile = null; event.target.value = ''; }
}

// 9. IMPORTA CSV
async function importaCSV(event) {
    let file = event.target.files[0];
    if (!file) return;

    let fonte = document.getElementById('fonte-csv').value;

    if (fonte === 'Custom') {
        let formData = new FormData();
        formData.append("file", file);
        try {
            let res = await fetch('/api/preview_csv', { method: 'POST', body: formData });
            if (!res.ok) {
                let err = await res.json();
                alert(err.errore || "Errore nella lettura del file");
                event.target.value = '';
                return;
            }
            let data = await res.json();
            openMappingModal(file, data.headers, data.sample);
        } catch (e) { alert("Errore di rete"); event.target.value = ''; }
        return;
    }

    let formData = new FormData();
    formData.append("file", file);
    formData.append("fonte", fonte);

    document.getElementById('loading-grafico').style.display = 'block';
    document.getElementById('loading-grafico').innerText = "Importazione dati in corso...";
    document.getElementById('graficoAndamento').style.display = 'none';

    try {
        let risposta = await fetch('/api/import_csv?portfolio_id=' + activePortfolioId, { method: 'POST', body: formData });
        let result = await risposta.json();

        if (risposta.ok) {
            alert(result.messaggio);
            caricaDati(); // Ricarica tutto con i nuovi dati
        } else {
            alert(result.errore || "Errore durante l'importazione.");
            caricaDati();
        }
    } catch (error) {
        alert("Errore di rete durante l'importazione.");
    } finally {
        event.target.value = ''; // Resetta l'input file
    }
}

function openWalletMappingModal(file, headers, sample) {
    currentCsvFile = file;
    let container = document.getElementById('wallet-mapping-fields');
    container.innerHTML = '';

    const dbFields = [
        { id: 'date', label: window.document.documentElement.lang === 'it' ? 'Data' : 'Date', required: true },
        { id: 'account', label: window.document.documentElement.lang === 'it' ? 'Conto' : 'Account', required: true },
        { id: 'amount', label: window.document.documentElement.lang === 'it' ? 'Importo' : 'Amount', required: true },
        { id: 'category', label: window.document.documentElement.lang === 'it' ? 'Categoria' : 'Category', required: false },
        { id: 'note', label: window.document.documentElement.lang === 'it' ? 'Nota / Causale' : 'Note / Description', required: false },
        { id: 'type', label: window.document.documentElement.lang === 'it' ? 'Tipo Operazione (Entrata/Uscita/Trasfer.)' : 'Operation Type (Income/Expense/Transfer)', required: false }
    ];

    let optionsHtml = '<option value="">-- Ignora / Non presente --</option>';
    headers.forEach((h, i) => {
        let sampleText = sample[i] ? ` (e.g., ${sample[i]})` : '';
        optionsHtml += `<option value="${h}">${h}${sampleText}</option>`;
    });

    dbFields.forEach(field => {
        let row = document.createElement('div');
        row.style.display = 'flex';
        row.style.alignItems = 'center';
        row.style.justifyContent = 'space-between';
        let reqStar = field.required ? '<span style="color:red;">*</span>' : '';
        row.innerHTML = `<label style="margin: 0; width: 45%;">${field.label} ${reqStar}</label><select id="wmap_${field.id}" style="width: 50%; padding: 8px; border-radius: 6px; border: 1px solid #ced4da;">${optionsHtml}</select>`;
        container.appendChild(row);

        let select = row.querySelector('select');
        let bestMatch = '';
        let labelLower = field.id.toLowerCase();
        for (let i = 0; i < headers.length; i++) {
            let hLower = headers[i].toLowerCase();
            if (hLower.includes(labelLower) || labelLower.includes(hLower) ||
                (labelLower === 'date' && (hLower.includes('data') || hLower.includes('date'))) ||
                (labelLower === 'account' && (hLower.includes('conto') || hLower.includes('banca') || hLower.includes('account'))) ||
                (labelLower === 'amount' && (hLower.includes('importo') || hLower.includes('amount') || hLower.includes('valore') || hLower.includes('totale'))) ||
                (labelLower === 'category' && (hLower.includes('categoria') || hLower.includes('category'))) ||
                (labelLower === 'note' && (hLower.includes('nota') || hLower.includes('note') || hLower.includes('descrizione') || hLower.includes('causale'))) ||
                (labelLower === 'type' && (hLower.includes('tipo') || hLower.includes('type') || hLower.includes('operazione')))
            ) {
                bestMatch = headers[i];
                break;
            }
        }
        if (bestMatch) select.value = bestMatch;
    });

    document.getElementById('wallet-csv-mapping-modal').style.display = 'flex';
}

async function confermaMappingWalletCSV() {
    let mapping = {
        date: document.getElementById('wmap_date').value,
        account: document.getElementById('wmap_account').value,
        amount: document.getElementById('wmap_amount').value,
        category: document.getElementById('wmap_category').value,
        note: document.getElementById('wmap_note').value,
        type: document.getElementById('wmap_type').value
    };

    if (!mapping.date || !mapping.account || !mapping.amount) {
        alert("Compila tutti i campi obbligatori (*).");
        return;
    }

    document.getElementById('wallet-csv-mapping-modal').style.display = 'none';
    document.getElementById('reload-button').classList.add('loading');

    let formData = new FormData();
    formData.append("file", currentCsvFile);
    formData.append("mapping", JSON.stringify(mapping));

    try {
        let risposta = await fetch('/api/wallet/import_custom_csv?wallet_id=' + activeWalletId, { method: 'POST', body: formData });
        let result = await risposta.json();
        if (risposta.ok) { alert(result.messaggio); caricaDatiWallet(); } else { alert(result.errore || "Errore durante l'importazione."); }
    } catch (error) { alert("Errore di rete durante l'importazione."); } finally { currentCsvFile = null; document.getElementById('file-wallet-csv').value = ''; document.getElementById('reload-button').classList.remove('loading'); }
}

// --- LOGICA TAB ---
function switchTab(tabId, btnElement) {
    if (document.getElementById(tabId).classList.contains('active')) {
        return;
    }
    document.querySelectorAll('.tab-content').forEach(tab => tab.classList.remove('active'));
    document.querySelectorAll('.tab-button').forEach(btn => btn.classList.remove('active'));
    document.getElementById(tabId).classList.add('active');
    btnElement.classList.add('active');
    localStorage.setItem('activeTab', tabId);

    // Mantieni l'hash allineato
    let currentHashTab = ottieniTabIdDaHash(window.location.hash);
    if (currentHashTab !== tabId) {
        const hashMapping = {
            'tab-investimenti': 'investments',
            'tab-wallet': 'wallet',
            'tab-bollette': 'bills',
            'tab-veicoli': 'vehicles',
            'tab-prestiti': 'loans',
            'tab-stipendi': 'salaries',
            'tab-fondopensione': 'pension',
            'tab-partitaiva': 'vat',
            'tab-panoramica': 'overview',
            'tab-settings': 'settings'
        };
        let cleanHash = hashMapping[tabId] || tabId.replace('tab-', '');
        window.location.hash = cleanHash;
    }

    if (tabId === 'tab-bollette') {
        inizializzaAnniBollette();
        if (typeof disegnaGraficoBollette === 'function') {
            disegnaGraficoBollette();
        }
    } else if (tabId === 'tab-veicoli') {
        if (typeof window.caricaDatiVeicoli === 'function') {
            window.caricaDatiVeicoli();
        }
    } else if (tabId === 'tab-prestiti') {
        if (typeof window.caricaDatiPrestiti === 'function') {
            window.caricaDatiPrestiti();
        }
    } else if (tabId === 'tab-stipendi') {
        if (typeof window.caricaDatiStipendi === 'function') {
            window.caricaDatiStipendi();
        }
    } else if (tabId === 'tab-fondopensione') {
        if (typeof window.caricaDatiFP === 'function') {
            window.caricaDatiFP();
        }
    } else if (tabId === 'tab-partitaiva') {
        if (typeof window.caricaDatiPiva === 'function') {
            window.caricaDatiPiva();
        }
    } else if (tabId === 'tab-panoramica') {
        window.caricaDatiPanoramica();
    } else if (tabId === 'tab-settings') {
        if (typeof window.caricaDatiSettings === 'function') {
            window.caricaDatiSettings();
        }
    } else if (tabId === 'tab-investimenti') {
        ricaricaDatiInvestimenti();
    }
}

function formatNumShort(num) {
    return new Intl.NumberFormat('it-IT', { maximumFractionDigits: 0 }).format(num);
}

// --- WALLET LOGIC ---
let graficoWalletMensileObj = null;
let graficoWalletCategorieObj = null;
let graficoRisparmioPercentualeObj = null;
let transazioniWalletGlobal = [];
let contiWalletGlobal = [];
let activeContiWallet = [];
let saldiInizialiWallet = {};
let escludiSaldiContiWallet = [];

// --- LOGICA FILTRO DATE CUSTOM WALLET ---
let walletFilter = { type: 'year', year: new Date().getFullYear(), month: new Date().getMonth(), customFrom: '', customTo: '' };
let uiMesiYear = new Date().getFullYear();
let uiAnniDecadeStart = Math.floor(new Date().getFullYear() / 10) * 10;

function initFiltroDateWallet() {
    applicaFiltroWalletUI(false);
}

function toggleDateFilter() {
    let pop = document.getElementById('date-filter-popover');
    pop.style.display = pop.style.display === 'none' ? 'block' : 'none';
    if (pop.style.display === 'block') aggiornaUIPopover();
}

document.addEventListener('click', function (event) {
    let pop = document.getElementById('date-filter-popover');
    let display = document.querySelector('.date-filter-display');
    if (pop && pop.style.display === 'block' && !pop.contains(event.target) && !display.contains(event.target)) {
        pop.style.display = 'none';
    }
});

function switchDateTab(tabId) {
    document.querySelectorAll('.date-tab').forEach(el => el.classList.remove('active'));
    document.getElementById('tab-btn-' + tabId).classList.add('active');
    document.querySelectorAll('.date-tab-content').forEach(el => el.style.display = 'none');
    document.getElementById('date-tab-' + tabId).style.display = 'block';
    aggiornaUIPopover();
}

function cambiaAnnoMesi(dir) { uiMesiYear += dir; aggiornaUIPopover(); }
function cambiaDecennio(dir) { uiAnniDecadeStart += dir * 10; aggiornaUIPopover(); }

function selezionaMese(m) {
    walletFilter.type = 'month'; walletFilter.year = uiMesiYear; walletFilter.month = m;
    document.getElementById('date-filter-popover').style.display = 'none';
    applicaFiltroWalletUI(true);
}

function selezionaAnno(y) {
    walletFilter.type = 'year'; walletFilter.year = y;
    document.getElementById('date-filter-popover').style.display = 'none';
    applicaFiltroWalletUI(true);
}

function selezionaFiltroTutto() {
    walletFilter.type = 'all';
    document.getElementById('date-filter-popover').style.display = 'none';
    applicaFiltroWalletUI(true);
}

function selezionaFiltroCustom() {
    let from = document.getElementById('wallet-date-from').value;
    let to = document.getElementById('wallet-date-to').value;
    if (from && to) {
        walletFilter.type = 'custom'; walletFilter.customFrom = from; walletFilter.customTo = to;
        document.getElementById('date-filter-popover').style.display = 'none';
        applicaFiltroWalletUI(true);
    } else { alert("Seleziona entrambe le date."); }
}

function aggiornaUIPopover() {
    document.getElementById('mesi-anno-label').innerText = uiMesiYear;
    let mesiGrid = document.getElementById('grid-mesi');
    let mesiNomi = ["Gen", "Feb", "Mar", "Apr", "Mag", "Giu", "Lug", "Ago", "Set", "Ott", "Nov", "Dic"];
    mesiGrid.innerHTML = '';
    for (let i = 0; i < 12; i++) {
        let div = document.createElement('div');
        let isActive = walletFilter.type === 'month' && walletFilter.year === uiMesiYear && walletFilter.month === i;
        div.className = 'date-grid-btn' + (isActive ? ' active' : '');
        div.innerText = mesiNomi[i];
        div.onclick = () => selezionaMese(i);
        mesiGrid.appendChild(div);
    }
    document.getElementById('anni-decennio-label').innerText = `${uiAnniDecadeStart} – ${uiAnniDecadeStart + 9}`;
    let anniGrid = document.getElementById('grid-anni');
    anniGrid.innerHTML = '';
    for (let i = 0; i < 10; i++) {
        let y = uiAnniDecadeStart + i;
        let div = document.createElement('div');
        let isActive = walletFilter.type === 'year' && walletFilter.year === y;
        div.className = 'date-grid-btn' + (isActive ? ' active' : '');
        div.innerText = y;
        div.onclick = () => selezionaAnno(y);
        anniGrid.appendChild(div);
    }
}

function applicaFiltroWalletUI(triggerUpdate = true) {
    let monthNames = ["Gen", "Feb", "Mar", "Apr", "Mag", "Giu", "Lug", "Ago", "Set", "Ott", "Nov", "Dic"];
    let text = "";
    if (walletFilter.type === 'all') text = "Tutto lo storico";
    else if (walletFilter.type === 'year') text = walletFilter.year.toString();
    else if (walletFilter.type === 'month') text = `${monthNames[walletFilter.month]} ${walletFilter.year}`;
    else if (walletFilter.type === 'custom') {
        let df = walletFilter.customFrom.split('-'); let dt = walletFilter.customTo.split('-');
        text = `${df[2]}/${df[1]}/${df[0].substring(2)} - ${dt[2]}/${dt[1]}/${dt[0].substring(2)}`;
    }
    document.getElementById('date-filter-text').innerText = text;
    let tabs = { 'all': 'all', 'year': 'years', 'month': 'months', 'custom': 'custom' };
    document.querySelectorAll('.date-tab').forEach(el => el.classList.remove('active'));
    document.getElementById('tab-btn-' + tabs[walletFilter.type]).classList.add('active');
    document.querySelectorAll('.date-tab-content').forEach(el => el.style.display = 'none');
    document.getElementById('date-tab-' + tabs[walletFilter.type]).style.display = 'block';
    // Sync secondary table widget text
    aggiornaTableDateUI();
    if (triggerUpdate) aggiornaDashboardWallet();
}

function esportaWalletCSV() {
    if (!activeWalletId) return;
    window.location.href = '/api/wallet/export_csv?wallet_id=' + activeWalletId;
}

async function importaWalletCSV(event) {
    let file = event.target.files[0];
    if (!file) return;
    let fonte = document.getElementById('fonte-wallet-csv').value;

    if (fonte === 'Custom') {
        let formData = new FormData();
        formData.append("file", file);
        document.getElementById('reload-button').classList.add('loading');
        try {
            let res = await fetch('/api/preview_csv', { method: 'POST', body: formData });
            document.getElementById('reload-button').classList.remove('loading');
            if (!res.ok) {
                let err = await res.json();
                alert(err.errore || "Errore nella lettura del file");
                event.target.value = '';
                return;
            }
            let data = await res.json();
            openWalletMappingModal(file, data.headers, data.sample);
        } catch (e) { alert("Errore di rete"); event.target.value = ''; document.getElementById('reload-button').classList.remove('loading'); }
        return;
    }

    let formData = new FormData();
    formData.append("file", file);
    formData.append("fonte", fonte);
    document.getElementById('reload-button').classList.add('loading');
    try {
        let risposta = await fetch('/api/wallet/import_csv?wallet_id=' + activeWalletId, { method: 'POST', body: formData });
        let result = await risposta.json();
        if (risposta.ok) {
            alert(result.messaggio);
            await caricaDatiWallet();
        } else {
            alert(result.errore || window.Translations.importError);
        }
    } catch (error) {
        alert(window.Translations.networkImportError);
    } finally {
        event.target.value = '';
        document.getElementById('reload-button').classList.remove('loading');
    }
}

async function svuotaWallet() {
    if (!activeWalletId) return;
    let conferma = confirm(window.Translations.deleteWalletConfirm);
    if (conferma) {
        try {
            let risposta = await fetch('/api/wallet/transactions/all?wallet_id=' + activeWalletId, { method: 'DELETE' });
            if (risposta.ok) {
                alert(window.Translations.walletDeleted);
                await caricaDatiWallet();
            } else {
                alert(window.Translations.deleteError);
            }
        } catch (error) {
            alert(window.Translations.networkError);
        }
    }
}

async function caricaConfigurazioneContiWallet() {
    try {
        let risposta = await fetch('/api/wallet/account_config?wallet_id=' + activeWalletId);
        if (risposta.ok) {
            let config = await risposta.json();

            // Migrazione da localStorage al Database se il DB è vuoto per questo portafoglio
            if (config.length === 0) {
                let savedSaldi = localStorage.getItem(`saldiIniziali_${activeWalletId}`);
                let savedEsclusioni = localStorage.getItem(`escludiSaldi_${activeWalletId}`);

                if (savedSaldi) { try { saldiInizialiWallet = JSON.parse(savedSaldi); } catch (e) { saldiInizialiWallet = {}; } }
                else { saldiInizialiWallet = {}; }

                if (savedEsclusioni) { try { escludiSaldiContiWallet = JSON.parse(savedEsclusioni); } catch (e) { escludiSaldiContiWallet = []; } }
                else { escludiSaldiContiWallet = []; }

                // Salva in modo asincrono tutto sul DB
                let contiDaSalvare = new Set([...Object.keys(saldiInizialiWallet), ...escludiSaldiContiWallet]);
                contiDaSalvare.forEach(conto => salvaConfigurazioneContoWallet(conto));

                // Rimuovi i dati da localStorage per fare pulizia
                localStorage.removeItem(`saldiIniziali_${activeWalletId}`);
                localStorage.removeItem(`escludiSaldi_${activeWalletId}`);
            } else {
                saldiInizialiWallet = {};
                escludiSaldiContiWallet = [];
                config.forEach(c => {
                    saldiInizialiWallet[c.account] = c.initial_balance;
                    if (c.excluded) { escludiSaldiContiWallet.push(c.account); }
                });
            }
        }
    } catch (e) { console.error("Errore caricamento configurazione conti:", e); }
}

async function salvaConfigurazioneContoWallet(conto) {
    let saldo = saldiInizialiWallet[conto] || 0;
    let escluso = escludiSaldiContiWallet.includes(conto);
    try {
        await fetch('/api/wallet/account_config?wallet_id=' + activeWalletId, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ account: conto, initial_balance: saldo, excluded: escluso })
        });
    } catch (e) { console.error("Errore salvataggio configurazione conto:", e); }
}

function salvaSaldoInizialeWallet(conto, valore) {
    saldiInizialiWallet[conto] = parseFloat(valore) || 0;
    salvaConfigurazioneContoWallet(conto);
    aggiornaDashboardWallet();
}

function toggleEsclusioneSaldoWallet(conto, isChecked) {
    if (isChecked) {
        escludiSaldiContiWallet = escludiSaldiContiWallet.filter(c => c !== conto);
    } else {
        if (!escludiSaldiContiWallet.includes(conto)) {
            escludiSaldiContiWallet.push(conto);
        }
    }
    salvaConfigurazioneContoWallet(conto);
    aggiornaDashboardWallet();
}

window.walletTaxonomy = null;
window.getGroupForCategory = function(cat) {
    if (!cat || !window.walletTaxonomy || !window.walletTaxonomy.categoryToGroup) return null;
    let clean = cat.replace(' (Trasf.)', '').trim();
    return window.walletTaxonomy.categoryToGroup[clean.toLowerCase()] || null;
};
window.getMacroForCategory = function(cat) {
    if (!cat) return 'Altro';
    let clean = cat.replace(' (Trasf.)', '').trim();
    if (window.walletTaxonomy && window.walletTaxonomy.categoryToMacro) {
        return window.walletTaxonomy.categoryToMacro[clean.toLowerCase()] || clean;
    }
    const initialMap = {
        "abbigliamento adulti": "Shopping", "bellezza": "Shopping", "cancelleria, attrezzi": "Shopping",
        "elettronica": "Shopping", "farmacia": "Shopping", "gioielli": "Shopping", "shopping casa": "Shopping",
        "regali uscite": "Shopping", "tempo libero": "Shopping", "animali": "Shopping", "shopping": "Shopping",
        "aerei": "Trasporti", "trasporto pubblico": "Trasporti", "taxi": "Trasporti", "viaggio di lavoro": "Trasporti", "trasporti": "Trasporti",
        "bar": "Cibo", "ristorazione": "Cibo", "spesa": "Cibo", "cibo": "Cibo",
        "assicurazione casa": "Casa", "utenze": "Casa", "manutenzione casa": "Casa", "mutuo": "Casa", "servizi casa": "Casa", "casa": "Casa",
        "bollo": "Veicolo", "carburante": "Veicolo", "assicurazione veicolo": "Veicolo", "manutenzione veicolo": "Veicolo", "parcheggio": "Veicolo", "veicolo": "Veicolo",
        "assistenza sanitaria adulti": "Vita", "cultura ed eventi": "Vita", "hobby": "Vita", "istruzione adulti": "Vita",
        "libri e abbonamenti": "Vita", "lotterie": "Vita", "sport adulti": "Vita", "tv": "Vita", "vacanze": "Vita", "vita": "Vita",
        "internet": "Computer", "software": "Computer", "telefono": "Computer", "servizi postali": "Computer", "computer": "Computer",
        "lavoro elisa": "Spese finanziarie", "lavoro mattia": "Spese finanziarie", "commissioni": "Spese finanziarie", "assicurazioni": "Spese finanziarie",
        "affitto locale": "Spese finanziarie", "attrezzatura locale": "Spese finanziarie", "bollette locale": "Spese finanziarie",
        "tasse attività": "Spese finanziarie", "commercialista attività": "Spese finanziarie", "formazione elisa": "Spese finanziarie",
        "pubblicità": "Spese finanziarie", "lavori locale": "Spese finanziarie",
        "multe": "Spese finanziarie", "prestiti": "Spese finanziarie", "tasse": "Spese finanziarie", "consulenza": "Spese finanziarie", "spese finanziarie": "Spese finanziarie",
        "scuola": "Figli", "salute figli": "Figli", "spesa e utilita figli": "Figli", "sport e svago figli": "Figli", "vestiti e scarpe figli": "Figli", "figli": "Figli",
        "ricariche buoni pasto": "Entrate", "dividendi": "Entrate", "assegno unico": "Entrate", "regali entrate": "Entrate",
        "rimborsi": "Entrate", "stipendio": "Entrate", "personal elisa": "Entrate", "vendita": "Entrate", "entrate": "Entrate",
        "prelievo": "Prelievo", "transfer": "TRANSFER", "trasferisci, preleva": "TRANSFER"
    };
    return initialMap[clean.toLowerCase()] || clean;
};

async function caricaTaxonomyWallet() {
    try {
        let resp = await fetch('/api/wallet/categories');
        if (resp.ok) {
            let data = await resp.json();
            window.walletTaxonomy = data;
            let c2m = {};
            if (data.taxonomy) {
                data.taxonomy.forEach(item => {
                    c2m[item.macro.toLowerCase()] = item.macro;
                    item.subcategories.forEach(sub => {
                        c2m[sub.toLowerCase()] = item.macro;
                        (item.children && item.children[sub] || []).forEach(child => {
                            c2m[child.toLowerCase()] = item.macro;
                        });
                    });
                });
            }
            window.walletTaxonomy.categoryToMacro = c2m;
            if (data.categoryToGroup) {
                let c2g = {};
                Object.keys(data.categoryToGroup).forEach(k => {
                    c2g[k.toLowerCase()] = data.categoryToGroup[k];
                });
                window.walletTaxonomy.categoryToGroup = c2g;
            }
        }
    } catch (e) {
        console.warn("Could not load wallet taxonomy API:", e);
    }
}

async function caricaDatiWallet() {
    if (!activeWalletId) return;
    if (!window.walletTaxonomy) {
        // Attende la tassonomia: il raggruppamento delle categorie dipende da essa
        await caricaTaxonomyWallet();
    }
    try {
        let risposta = await fetch('/api/wallet/transactions?wallet_id=' + activeWalletId);
        if (risposta.ok) {
            transazioniWalletGlobal = await risposta.json();

            // Popola l'elenco dei conti univoci
            let contiSet = new Set();
            transazioniWalletGlobal.forEach(t => {
                contiSet.add(t.account || "Sconosciuto");
            });
            contiWalletGlobal = Array.from(contiSet).sort();

            // Popola datalist suggerimenti per form inserimento manuale
            let dlAddAccounts = document.getElementById('list-add-wallet-accounts');
            if (dlAddAccounts) dlAddAccounts.innerHTML = contiWalletGlobal.map(acc => `<option value="${acc.replace(/"/g, '&quot;')}">`).join('');
            let dlAddCats = document.getElementById('list-add-wallet-categories');
            if (dlAddCats) {
                let catHtml = '';
                if (window.walletTaxonomy && window.walletTaxonomy.taxonomy) {
                    window.walletTaxonomy.taxonomy.forEach(item => {
                        catHtml += `<option value="${item.macro}">📁 ${item.macro} (Macro)</option>`;
                        item.subcategories.forEach(sub => {
                            catHtml += `<option value="${sub}">${sub} — [${item.macro}]</option>`;
                            (item.children && item.children[sub] || []).forEach(child => {
                                catHtml += `<option value="${child}">${child} — [${sub} / ${item.macro}]</option>`;
                            });
                        });
                    });
                } else {
                    let uniqueCats = [...new Set(transazioniWalletGlobal.map(item => (item.category || '').replace(' (Trasf.)', '')).filter(Boolean))].sort();
                    catHtml = uniqueCats.map(cat => `<option value="${cat.replace(/"/g, '&quot;')}">`).join('');
                }
                dlAddCats.innerHTML = catHtml;
            }
            // Imposta data odierna se vuoto
            let addDateInput = document.getElementById('add-wallet-date');
            if (addDateInput && !addDateInput.value) addDateInput.value = new Date().toISOString().slice(0, 10);

            // Inizializza i conti selezionati o mantieni la selezione corrente
            if (activeContiWallet.length === 0 && contiWalletGlobal.length > 0) {
                activeContiWallet = [...contiWalletGlobal];
            } else if (activeContiWallet.length > 0) {
                activeContiWallet = activeContiWallet.filter(c => contiWalletGlobal.includes(c));
                if (activeContiWallet.length === 0 && contiWalletGlobal.length > 0) {
                    activeContiWallet = [...contiWalletGlobal];
                }
            }

            await caricaConfigurazioneContiWallet();
            await caricaWalletEvents();
            initFiltroDateWallet();
            initTableDateFilter();
            disegnaFiltriContiWallet();
            aggiornaDashboardWallet();
            caricaStatoBudgetBakers();
        }
    } catch (error) { console.error("Errore caricamento dati Wallet:", error); }
}

function toggleSelectAllWallet(masterCheckbox) {
    let checkboxes = document.querySelectorAll('.wallet-row-checkbox');
    checkboxes.forEach(cb => cb.checked = masterCheckbox.checked);
    aggiornaStatoEliminaWallet();
}

function aggiornaStatoEliminaWallet() {
    let btn = document.getElementById('btn-elimina-selezionate-wallet');
    if (!btn) return;
    let selezionati = document.querySelectorAll('.wallet-row-checkbox:checked').length;
    btn.style.display = selezionati > 0 ? 'block' : 'none';
}

async function eliminaTransazioniWalletSelezionate() {
    let checkboxes = document.querySelectorAll('.wallet-row-checkbox:checked');
    if (checkboxes.length === 0) return;
    
    let ids = Array.from(checkboxes).map(cb => parseInt(cb.value));
    
    let isIt = document.documentElement.lang === 'it';
    let msg = isIt ? `Sei sicuro di voler eliminare le ${ids.length} transazioni selezionate?` : `Are you sure you want to delete the ${ids.length} selected transactions?`;
    
    if (!confirm(msg)) return;
    
    try {
        let risposta = await fetch('/api/wallet/transactions/bulk?wallet_id=' + activeWalletId, {
            method: 'DELETE',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ ids: ids })
        });
        
        if (risposta.ok) {
            caricaDatiWallet(); // Ricarica tutto e aggiorna la UI
        } else {
            let errorData = await risposta.json();
            alert("Errore durante l'eliminazione: " + (errorData.errore || ""));
        }
    } catch (e) {
        alert("Errore di rete durante l'eliminazione.");
    }
}

async function aggiornaCategoriaWallet(transactionId, nuovaCategoria) {
    try {
        let risposta = await fetch('/api/wallet/transactions/' + transactionId + '/category', {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ category: nuovaCategoria })
        });
        
        if (risposta.ok) {
            caricaDatiWallet(); // Ricarica i dati per aggiornare grafici e tabelle
        } else {
            let errorData = await risposta.json();
            alert("Errore durante l'aggiornamento della categoria: " + (errorData.errore || ""));
        }
    } catch (e) {
        alert("Errore di rete durante l'aggiornamento.");
    }
}

// --- MODIFICA TRANSAZIONE WALLET ---
function modificaTransazioneWallet(id) {
    let t = transazioniWalletGlobal.find(item => item.id === id);
    if (!t) return;
    
    document.getElementById('edit-wallet-id').value = t.id;
    
    let dataVal = t.date || t.data_operazione || '';
    document.getElementById('edit-wallet-date').value = dataVal;
    
    let contoVal = t.account || t.conto || '';
    document.getElementById('edit-wallet-account').value = contoVal;
    
    let catVal = (t.category || t.cat || '').replace(' (Trasf.)', '');
    document.getElementById('edit-wallet-category').value = catVal;
    
    let importoVal = t.amount !== undefined ? t.amount : t.importo;
    let tipoVal = t.type || (importoVal < 0 ? 'Expense' : 'Income');
    if (tipoVal !== 'Expense' && tipoVal !== 'Income' && tipoVal !== 'Transfer') {
        let low = tipoVal.toLowerCase();
        if (low.includes('exp') || low.includes('spes')) tipoVal = 'Expense';
        else if (low.includes('inc') || low.includes('entr')) tipoVal = 'Income';
        else if (low.includes('trans') || low.includes('trasf')) tipoVal = 'Transfer';
        else tipoVal = importoVal < 0 ? 'Expense' : 'Income';
    }
    
    let typeSelect = document.getElementById('edit-wallet-type');
    if (typeSelect) typeSelect.value = tipoVal;
    
    document.getElementById('edit-wallet-amount').value = Math.abs(parseFloat(importoVal) || 0);
    document.getElementById('edit-wallet-note').value = t.note || '';
    
    // Popola datalist per suggerimenti
    let dlAccounts = document.getElementById('list-wallet-accounts');
    if (dlAccounts) {
        let uniqueAccounts = [...new Set(transazioniWalletGlobal.map(item => item.account || item.conto).filter(Boolean))].sort();
        dlAccounts.innerHTML = uniqueAccounts.map(acc => `<option value="${acc.replace(/"/g, '&quot;')}">`).join('');
    }
    
    let dlCategories = document.getElementById('list-wallet-categories');
    if (dlCategories) {
        let optionsHtml = '';
        if (window.walletTaxonomy && window.walletTaxonomy.taxonomy) {
            window.walletTaxonomy.taxonomy.forEach(item => {
                optionsHtml += `<option value="${item.macro}">📁 ${item.macro} (Macro)</option>`;
                item.subcategories.forEach(sub => {
                    optionsHtml += `<option value="${sub}">${sub} — [${item.macro}]</option>`;
                    (item.children && item.children[sub] || []).forEach(child => {
                        optionsHtml += `<option value="${child}">${child} — [${sub} / ${item.macro}]</option>`;
                    });
                });
            });
        } else {
            let uniqueCats = [...new Set(transazioniWalletGlobal.map(item => (item.category || item.cat || '').replace(' (Trasf.)', '')).filter(Boolean))].sort();
            optionsHtml = uniqueCats.map(cat => `<option value="${cat.replace(/"/g, '&quot;')}">`).join('');
        }
        dlCategories.innerHTML = optionsHtml;
    }
    
    let modal = document.getElementById('modal-modifica-transazione-wallet');
    if (modal) modal.style.display = 'flex';
}

function chiudiModalModificaWallet() {
    let modal = document.getElementById('modal-modifica-transazione-wallet');
    if (modal) modal.style.display = 'none';
}

async function salvaModificaTransazioneWallet() {
    let id = document.getElementById('edit-wallet-id').value;
    let date = document.getElementById('edit-wallet-date').value;
    let account = document.getElementById('edit-wallet-account').value.trim();
    let category = document.getElementById('edit-wallet-category').value.trim();
    let type = document.getElementById('edit-wallet-type').value;
    let amount = parseFloat(document.getElementById('edit-wallet-amount').value) || 0;
    let note = document.getElementById('edit-wallet-note').value.trim();
    
    if (!date || !account || !category) {
        alert(window.Translations && window.Translations.fillRequiredFields ? window.Translations.fillRequiredFields : "Compila tutti i campi obbligatori (Data, Conto, Categoria).");
        return;
    }
    
    let payload = {
        date: date,
        account: account,
        category: category,
        currency: 'EUR',
        type: type,
        amount: amount,
        note: note
    };
    
    try {
        let res = await fetch(`/api/wallet/transactions/${id}`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        
        if (!res.ok) {
            let err = await res.json();
            alert(err.errore || "Errore durante il salvataggio");
            return;
        }
        
        chiudiModalModificaWallet();
        caricaDatiWallet();
    } catch (error) {
        alert("Errore durante il salvataggio della transazione wallet.");
    }
}

async function aggiungiTransazioneWallet() {
    let date = document.getElementById('add-wallet-date').value;
    let account = document.getElementById('add-wallet-account').value.trim();
    let category = document.getElementById('add-wallet-category').value.trim();
    let type = document.getElementById('add-wallet-type').value;
    let amount = parseFloat(document.getElementById('add-wallet-amount').value) || 0;
    let note = document.getElementById('add-wallet-note').value.trim();

    if (!date || !account || !category || amount === 0) {
        alert(window.Translations && window.Translations.fillRequiredFields ? window.Translations.fillRequiredFields : "Compila tutti i campi obbligatori (Data, Conto, Categoria, Importo).");
        return;
    }

    try {
        let res = await fetch(`/api/wallet/transactions?wallet_id=${activeWalletId}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ date, account, category, currency: 'EUR', type, amount, note })
        });

        if (!res.ok) {
            let err = await res.json();
            alert(err.errore || "Errore durante il salvataggio");
            return;
        }

        // Reset form keeping account for quick consecutive entries
        document.getElementById('add-wallet-amount').value = '';
        document.getElementById('add-wallet-note').value = '';
        document.getElementById('add-wallet-category').value = '';
        caricaDatiWallet();
    } catch (error) {
        alert("Errore durante l'aggiunta della transazione.");
    }
}

function disegnaFiltriContiWallet() {
    // I bottoni a pillola originali sono stati sostituiti dalle Card.
    // Questa funzione resta vuota per retrocompatibilità. Il rendering
    // delle card avviene alla fine di aggiornaDashboardWallet.
}

function disegnaCardsContiWallet(saldiContiMap) {
    let container = document.getElementById('wallet-accounts-grid');
    if (!container) return;
    container.innerHTML = '';

    let colors = ['#16528e', '#0d6efd', '#e83e8c', '#212529', '#dc3545', '#17a2b8', '#fd7e14', '#0dcaf0'];

    contiWalletGlobal.forEach((conto, i) => {
        let isActive = activeContiWallet.includes(conto);
        let saldo = saldiContiMap[conto] || 0;

        let btn = document.createElement('button');
        btn.className = 'wallet-card' + (!isActive ? ' inactive' : '');
        btn.style.backgroundColor = colors[i % colors.length];

        btn.innerHTML = `
                    <div class="card-icon">🏦</div>
                    <div class="card-title">${conto}</div>
                    <div class="card-amount">${formatEuro(saldo)}</div>
                `;

        btn.onclick = () => {
            if (isActive) {
                activeContiWallet = activeContiWallet.filter(c => c !== conto);
            } else {
                activeContiWallet.push(conto);
            }
            if (activeContiWallet.length === 0) {
                activeContiWallet.push(conto);
                alert("Devi mantenere almeno un conto selezionato.");
                return;
            }
            aggiornaDashboardWallet();
        };
        container.appendChild(btn);
    });

    let addBtn = document.createElement('button');
    addBtn.className = 'wallet-add-card';
    addBtn.innerText = '+ Aggiungi conto';
    addBtn.onclick = () => { alert('Per aggiungere un conto, importa un file CSV contenente transazioni per quel nuovo conto.'); };
    container.appendChild(addBtn);
}

function spostaPeriodoFiltro(dir) {
    if (walletFilter.type === 'year') {
        walletFilter.year += dir;
        uiMesiYear = walletFilter.year;
        uiAnniDecadeStart = Math.floor(walletFilter.year / 10) * 10;
    } else if (walletFilter.type === 'month') {
        walletFilter.month += dir;
        if (walletFilter.month > 11) { walletFilter.month = 0; walletFilter.year += 1; }
        else if (walletFilter.month < 0) { walletFilter.month = 11; walletFilter.year -= 1; }
        uiMesiYear = walletFilter.year;
    } else if (walletFilter.type === 'all' || walletFilter.type === 'custom') {
        return; // Navigation not applicable for these filters
    }
    applicaFiltroWalletUI(true);
}

function calcolaPeriodiWallet() {
    let startCur, endCur, startPrev, endPrev;
    const oggi = new Date();
    oggi.setHours(23, 59, 59, 999);

    if (walletFilter.type === 'all') {
        startCur = new Date(0); endCur = oggi; startPrev = new Date(0); endPrev = new Date(0);
    } else if (walletFilter.type === 'year') {
        startCur = new Date(walletFilter.year, 0, 1); endCur = new Date(walletFilter.year, 11, 31, 23, 59, 59);
        startPrev = new Date(walletFilter.year - 1, 0, 1); endPrev = new Date(walletFilter.year - 1, 11, 31, 23, 59, 59);
    } else if (walletFilter.type === 'month') {
        startCur = new Date(walletFilter.year, walletFilter.month, 1); endCur = new Date(walletFilter.year, walletFilter.month + 1, 0, 23, 59, 59);
        startPrev = new Date(walletFilter.year, walletFilter.month - 1, 1); endPrev = new Date(walletFilter.year, walletFilter.month, 0, 23, 59, 59);
    } else if (walletFilter.type === 'custom') {
        if (walletFilter.customFrom && walletFilter.customTo) {
            startCur = new Date(walletFilter.customFrom);
            endCur = new Date(walletFilter.customTo);
            endCur.setHours(23, 59, 59, 999);
            const duration = endCur.getTime() - startCur.getTime();
            endPrev = new Date(startCur.getTime() - 1);
            startPrev = new Date(endPrev.getTime() - duration);
        } else {
            startCur = new Date(0); endCur = oggi; startPrev = new Date(0); endPrev = new Date(0);
        }
    }
    return { startCur, endCur, startPrev, endPrev, label: "" };
}

function toggleWalletChartVista(vista) {
    walletChartVista = vista;
    if (typeof aggiornaDashboardWallet === 'function') aggiornaDashboardWallet();
}

function aggiornaBottoniVistaGraficoWallet() {
    let btnMacro = document.getElementById('btn-wallet-chart-macro');
    let btnGruppo = document.getElementById('btn-wallet-chart-gruppo');
    let btnDettaglio = document.getElementById('btn-wallet-chart-dettaglio');
    if (btnMacro) btnMacro.className = walletChartVista === 'macro' ? 'btn btn-sm btn-primary' : 'btn btn-sm btn-outline-secondary';
    if (btnGruppo) btnGruppo.className = walletChartVista === 'gruppo' ? 'btn btn-sm btn-primary' : 'btn btn-sm btn-outline-secondary';
    if (btnDettaglio) btnDettaglio.className = walletChartVista === 'dettaglio' ? 'btn btn-sm btn-primary' : 'btn btn-sm btn-outline-secondary';
}

function renderLegendaWalletCategorie(catOrdinate, datiChartPrev, totaleChart, hasPrevPeriod, isIt) {
    let container = document.getElementById('legendaWalletCategorie');
    if (!container) return;

    if (!catOrdinate.length) {
        container.innerHTML = '';
        return;
    }

    let baseColors = ['#dc3545', '#fd7e14', '#ffc107', '#20c997', '#17a2b8', '#0d6efd', '#6f42c1', '#e83e8c', '#6610f2', '#adb5bd', '#6c757d'];

    let html = '';
    catOrdinate.forEach((c, i) => {
        let nome = c[0];
        let colore = baseColors[i % baseColors.length];
        let pct = totaleChart > 0 ? ((c[1] / totaleChart) * 100).toFixed(1) : '0.0';
        let prev = datiChartPrev[nome] || 0;
        let nascosta = walletChartVociNascoste.has(nome);

        let variazHtml = '';
        if (prev > 0) {
            let delta = ((c[1] - prev) / prev) * 100;
            let coloreVar = delta > 0 ? '#dc3545' : (delta < 0 ? '#28a745' : '#6c757d');
            let segno = delta > 0 ? '+' : '';
            variazHtml = ` <span style="color: ${coloreVar}; font-weight: 600;" title="${isIt ? 'Variazione vs periodo precedente' : 'Change vs previous period'}">${segno}${delta.toFixed(1)}%</span>`;
        } else if (hasPrevPeriod && c[1] > 0) {
            variazHtml = ` <span style="color: #6c757d;">(${isIt ? 'nuovo' : 'new'})</span>`;
        }

        let barrato = nascosta ? 'text-decoration: line-through; opacity: 0.5;' : '';
        html += `<div onclick="toggleVoceLegendaWallet('${nome.replace(/'/g, "\\'")}')" style="display: flex; align-items: center; gap: 6px; cursor: pointer; user-select: none; ${barrato}">
            <span style="flex: 0 0 auto; width: 10px; height: 10px; border-radius: 2px; background: ${colore};"></span>
            <span style="flex: 1 1 auto; color: #333;">${nome} <span style="color: #6c757d;">(${pct}%)</span>${variazHtml}</span>
        </div>`;
    });
    container.innerHTML = html;
}

function toggleVoceLegendaWallet(nome) {
    if (walletChartVociNascoste.has(nome)) walletChartVociNascoste.delete(nome);
    else walletChartVociNascoste.add(nome);
    if (!graficoWalletCategorieObj || !walletChartUltimoContesto) return;
    let { catOrdinate, datiChartPrev, totaleChart, hasPrevPeriod, isIt } = walletChartUltimoContesto;
    catOrdinate.forEach((c, i) => {
        graficoWalletCategorieObj.getDatasetMeta(0).data[i].hidden = walletChartVociNascoste.has(c[0]);
    });
    graficoWalletCategorieObj.update();
    renderLegendaWalletCategorie(catOrdinate, datiChartPrev, totaleChart, hasPrevPeriod, isIt);
}

function aggiornaDashboardWallet() {
    let transazioni = transazioniWalletGlobal;
    if (!transazioni) return;

    const { startCur, endCur, startPrev, endPrev, label } = calcolaPeriodiWallet();

    let entrateCur = 0, speseCur = 0;
    let entratePrev = 0, spesePrev = 0;

    let entrateMensili = {}, speseMensili = {}, spesePerCategoria = {}, spesePerMacro = {}, spesePerGruppo = {};
    let spesePrevPerCategoria = {}, spesePrevPerMacro = {}, spesePrevPerGruppo = {};
    let entratePerConto = {}, spesePerConto = {}, trasferimentiPerConto = {};
    let entratePreConto = {}, spesePreConto = {}, trasferimentiPreConto = {};
    let nettoMensileCur = {};
    
    // Azzera l'array delle transazioni filtrate prima di ripopolarlo
    transazioniValideWallet = [];
    currentPageWallet = 1;

    // Azzera anche i filtri aggiuntivi se presenti
    currentFiltertestoWallet = "";
    currentFilterContoWallet = [];
    currentFilterCategoriaWallet = [];
    currentFilterMacroWallet = [];
    
    const filtroTestoDOM = document.getElementById('filtroWalletTesto');
    if (filtroTestoDOM) filtroTestoDOM.value = "";
    
    if (typeof renderFiltroPills === "function") {
        renderFiltroPills('conto');
        renderFiltroPills('categoria');
        renderFiltroPills('macro');
    }



    transazioni.forEach(t => {
        let conto = t.account || "Sconosciuto";
        if (activeContiWallet.length > 0 && !activeContiWallet.includes(conto)) return;

        let dataStr = t.data_operazione;
        if (!dataStr) dataStr = t.date;
        if (!dataStr) return;
        let tDate = new Date(dataStr);
        let importo = parseFloat(t.amount) || 0;
        let mese = dataStr.substring(0, 7);
        let cat = t.category || "Altro";
        let macroCat = t.macro_category || getMacroForCategory(cat);
        let gruppoCat = getGroupForCategory(cat) || cat;

        let isTransfer = t.type === 'Transfer' ||
            (t.type && t.type.toLowerCase().match(/(transfer|trasferiment|trasferisci|preleva|giroconto)/)) ||
            cat.toLowerCase().match(/(transfer|trasferiment|trasferisci|preleva|giroconto)/);

        let isCur = tDate >= startCur && tDate <= endCur;

        let isPrev = tDate >= startPrev && tDate <= endPrev;
        let isBeforeCur = tDate < startCur;

        if (isBeforeCur) {
            if (isTransfer) {
                trasferimentiPreConto[conto] = (trasferimentiPreConto[conto] || 0) + importo;
            } else {
                if (t.type === 'Income') entratePreConto[conto] = (entratePreConto[conto] || 0) + importo;
                else if (t.type === 'Expense') spesePreConto[conto] = (spesePreConto[conto] || 0) + Math.abs(importo);
            }
        }

        if (isTransfer) {
            if (isCur) {
                trasferimentiPerConto[conto] = (trasferimentiPerConto[conto] || 0) + importo;
                nettoMensileCur[mese] = (nettoMensileCur[mese] || 0) + importo;
                transazioniValideWallet.push({
                    id: t.id,
                    dataStr: dataStr,
                    conto: conto,
                    cat: cat + ' (Trasf.)',
                    macro: macroCat,
                    note: t.note,
                    importo: importo,
                    isTransfer: true
                });
            }
        } else {
            if (isCur) {
                if (t.type === 'Income') {
                    entrateCur += importo;
                    entrateMensili[mese] = (entrateMensili[mese] || 0) + importo;
                    entratePerConto[conto] = (entratePerConto[conto] || 0) + importo;
                    nettoMensileCur[mese] = (nettoMensileCur[mese] || 0) + importo;
                } else if (t.type === 'Expense') {
                    let spesaAssoluta = Math.abs(importo);
                    speseCur += spesaAssoluta;
                    speseMensili[mese] = (speseMensili[mese] || 0) + spesaAssoluta;
                    spesePerCategoria[cat] = (spesePerCategoria[cat] || 0) + spesaAssoluta;
                    spesePerMacro[macroCat] = (spesePerMacro[macroCat] || 0) + spesaAssoluta;
                    spesePerGruppo[gruppoCat] = (spesePerGruppo[gruppoCat] || 0) + spesaAssoluta;
                    spesePerConto[conto] = (spesePerConto[conto] || 0) + spesaAssoluta;
                    nettoMensileCur[mese] = (nettoMensileCur[mese] || 0) - spesaAssoluta;
                }

                transazioniValideWallet.push({
                    id: t.id,
                    dataStr: dataStr,
                    conto: conto,
                    cat: cat,
                    macro: macroCat,
                    note: t.note,
                    importo: importo,
                    isTransfer: false
                });
            }

            if (isPrev) {
                if (t.type === 'Income') {
                    entratePrev += importo;
                } else if (t.type === 'Expense') {
                    let spesaPrevAssoluta = Math.abs(importo);
                    spesePrev += spesaPrevAssoluta;
                    spesePrevPerCategoria[cat] = (spesePrevPerCategoria[cat] || 0) + spesaPrevAssoluta;
                    spesePrevPerMacro[macroCat] = (spesePrevPerMacro[macroCat] || 0) + spesaPrevAssoluta;
                    spesePrevPerGruppo[gruppoCat] = (spesePrevPerGruppo[gruppoCat] || 0) + spesaPrevAssoluta;
                }
            }
        }
    });

    let nettoCur = entrateCur - speseCur;
    let nettoPrev = entratePrev - spesePrev;

    // Ordina dalla più recente alla meno recente
    transazioniValideWallet.sort((a, b) => new Date(b.dataStr) - new Date(a.dataStr));
    
    // Popola i dropdown dei filtri
    let contiUnici = new Set(transazioniValideWallet.map(t => t.conto));
    let categorieUniche = new Set(transazioniValideWallet.map(t => t.cat));
    let macroUniche = new Set(transazioniValideWallet.filter(t => !t.isTransfer).map(t => t.macro).filter(Boolean));
    
    if (typeof popolaFiltroPills === "function") {
        popolaFiltroPills('conto', Array.from(contiUnici).sort());
        popolaFiltroPills('macro', Array.from(macroUniche).sort());
        popolaFiltroPills('categoria', Array.from(categorieUniche).sort());
    }
    renderTabellaWallet();

    let mesi = Array.from(new Set([...Object.keys(entrateMensili), ...Object.keys(speseMensili)])).sort();
    let datiEntrate = mesi.map(m => entrateMensili[m] || 0);
    let datiSpeseChart = mesi.map(m => -(speseMensili[m] || 0)); // Usiamo valori negativi per il rendering giù dall'asse
    let datiNetto = mesi.map(m => (entrateMensili[m] || 0) - (speseMensili[m] || 0));

    const ctxMensile = document.getElementById('graficoWalletMensile').getContext('2d');
    if (graficoWalletMensileObj !== null) graficoWalletMensileObj.destroy();
    graficoWalletMensileObj = new Chart(ctxMensile, {
        type: 'bar',
        data: {
            labels: mesi,
            datasets: [
                { label: 'Flusso Netto', data: datiNetto, type: 'line', borderColor: '#0d6efd', backgroundColor: 'transparent', borderWidth: 2, tension: 0.3, pointRadius: 4, pointBackgroundColor: '#0d6efd' },
                { label: 'Entrate', data: datiEntrate, backgroundColor: 'rgba(40, 167, 69, 0.8)', borderRadius: 4 },
                { label: 'Uscite', data: datiSpeseChart, backgroundColor: 'rgba(220, 53, 69, 0.8)', borderRadius: 4 }
            ]
        },
        options: {
            responsive: true, maintainAspectRatio: false,
            interaction: { mode: 'index', intersect: false },
            scales: {
                x: { stacked: true, grid: { display: false } },
                y: { stacked: true, ticks: { callback: function (v) { return '€' + Math.abs(v); } }, grid: { borderDash: [5, 5] } }
            },
            plugins: {
                tooltip: {
                    callbacks: { label: function (ctx) { return ctx.dataset.label + ': ' + formatEuro(Math.abs(ctx.raw)); } }
                }
            }
        }
    });

    // Ordiniamo le voci per importo speso decrescente (vista Macro, Gruppo o Dettaglio)
    let datiChart = walletChartVista === 'macro' ? spesePerMacro
                  : walletChartVista === 'gruppo' ? spesePerGruppo
                  : spesePerCategoria;
    let datiChartPrev = walletChartVista === 'macro' ? spesePrevPerMacro
                      : walletChartVista === 'gruppo' ? spesePrevPerGruppo
                      : spesePrevPerCategoria;
    let catOrdinate = Object.entries(datiChart).sort((a, b) => b[1] - a[1]);
    let totaleChart = catOrdinate.reduce((acc, c) => acc + c[1], 0);
    let hasPrevPeriod = endPrev > startPrev;
    let isIt = document.documentElement.lang === 'it';

    let baseColors = ['#dc3545', '#fd7e14', '#ffc107', '#20c997', '#17a2b8', '#0d6efd', '#6f42c1', '#e83e8c', '#6610f2', '#adb5bd', '#6c757d'];
    let bgColors = catOrdinate.map((_, i) => baseColors[i % baseColors.length]);

    // Etichette pulite: percentuale e variazione sono mostrate nella legenda HTML
    let labelsChart = catOrdinate.map(c => c[0]);
    let valoriChart = catOrdinate.map(c => c[1]);

    const ctxCat = document.getElementById('graficoWalletCategorie').getContext('2d');
    if (graficoWalletCategorieObj !== null) graficoWalletCategorieObj.destroy();
    graficoWalletCategorieObj = new Chart(ctxCat, {
        type: 'doughnut',
        data: {
            labels: labelsChart,
            datasets: [{ data: valoriChart, backgroundColor: bgColors }]
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            plugins: {
                legend: { display: false },
                tooltip: {
                    callbacks: {
                        label: function (ctx) {
                            let pct = totaleChart > 0 ? ((ctx.raw / totaleChart) * 100).toFixed(1) : '0.0';
                            let nome = catOrdinate[ctx.dataIndex][0];
                            let prev = datiChartPrev[nome] || 0;
                            let riga = `${nome}: ${formatEuro(ctx.raw)} (${pct}%)`;
                            if (prev > 0) {
                                let delta = ((ctx.raw - prev) / prev) * 100;
                                riga += ` — ${delta >= 0 ? '+' : ''}${delta.toFixed(1)}% vs prec. (${formatEuro(prev)})`;
                            }
                            let righe = [riga];
                            if (walletChartVista === 'gruppo') {
                                let figli = Object.entries(spesePerCategoria)
                                    .filter(([c]) => getGroupForCategory(c) === nome)
                                    .sort((a, b) => b[1] - a[1]);
                                figli.forEach(([c, v]) => righe.push(`   ↳ ${c}: ${formatEuro(v)}`));
                            }
                            return righe;
                        }
                    }
                }
            }
        }
    });
    catOrdinate.forEach((c, i) => {
        if (walletChartVociNascoste.has(c[0])) {
            graficoWalletCategorieObj.getDatasetMeta(0).data[i].hidden = true;
        }
    });
    graficoWalletCategorieObj.update();
    walletChartUltimoContesto = { catOrdinate, datiChartPrev, totaleChart, hasPrevPeriod, isIt };
    renderLegendaWalletCategorie(catOrdinate, datiChartPrev, totaleChart, hasPrevPeriod, isIt);
    aggiornaBottoniVistaGraficoWallet();

    // Disegna tabella saldi conti
    let htmlSaldiConti = "";
    let totaleSaldoIniziale = 0;
    let totaleSaldoInizioPeriodo = 0;
    let totaleEntrateConti = 0;
    let totaleSpeseConti = 0;
    let totaleTrasferimentiConti = 0;
    let totaleNettoConti = 0;
    let totaleSaldoFinale = 0;

    let saldiContiMap = {};

    contiWalletGlobal.forEach(conto => {
        if (activeContiWallet.length > 0 && !activeContiWallet.includes(conto)) return;

        let isIncluded = !escludiSaldiContiWallet.includes(conto);

        let saldoIniz = saldiInizialiWallet[conto] || 0;
        let nettoPre = (entratePreConto[conto] || 0) - (spesePreConto[conto] || 0) + (trasferimentiPreConto[conto] || 0);
        let saldoInizioPeriodo = saldoIniz + nettoPre;

        let entrate = entratePerConto[conto] || 0;
        let spese = spesePerConto[conto] || 0;
        let trasferimenti = trasferimentiPerConto[conto] || 0;
        let netto = entrate - spese + trasferimenti;
        let saldoFin = saldoInizioPeriodo + netto;

        if (isIncluded) {
            totaleSaldoIniziale += saldoIniz;
            totaleSaldoInizioPeriodo += saldoInizioPeriodo;
            totaleEntrateConti += entrate;
            totaleSpeseConti += spese;
            totaleTrasferimentiConti += trasferimenti;
            totaleNettoConti += netto;
            totaleSaldoFinale += saldoFin;
        }

        saldiContiMap[conto] = saldoFin;

        htmlSaldiConti += `<tr style="${!isIncluded ? 'opacity: 0.5;' : ''}"><td style="text-align: center;"><input type="checkbox" ${isIncluded ? 'checked' : ''} onchange="toggleEsclusioneSaldoWallet('${conto}', this.checked)" title="Includi nei totali"></td><td><strong>${conto}</strong></td><td><input type="number" step="0.01" value="${saldoIniz}" onchange="salvaSaldoInizialeWallet('${conto}', this.value)" style="width: 110px; padding: 6px; border: 1px solid #ced4da; border-radius: 4px; font-size: 0.9em; text-align: right;" ${!isIncluded ? 'disabled' : ''}></td><td style="color: #495057;">${formatEuro(saldoInizioPeriodo)}</td><td style="color: #28a745;">${formatEuro(entrate)}</td><td style="color: #dc3545;">${formatEuro(spese)}</td><td style="color: ${trasferimenti >= 0 ? '#0d6efd' : '#6f42c1'};">${formatEuro(trasferimenti)}</td><td style="color: ${netto >= 0 ? '#28a745' : '#dc3545'}; font-weight: bold;">${formatEuro(netto)}</td><td style="font-weight: bold; color: #0d6efd;">${formatEuro(saldoFin)}</td></tr>`;
    });

    let tabellaSaldi = document.getElementById('corpo-tabella-saldi-conti');
    if (tabellaSaldi) {
        htmlSaldiConti += `<tr style="background-color: #f8f9fa; border-top: 2px solid #dee2e6;"><td></td><td><strong>TOTALE</strong></td><td><strong>${formatEuro(totaleSaldoIniziale)}</strong></td><td><strong>${formatEuro(totaleSaldoInizioPeriodo)}</strong></td><td style="color: #28a745; font-weight: bold;">${formatEuro(totaleEntrateConti)}</td><td style="color: #dc3545; font-weight: bold;">${formatEuro(totaleSpeseConti)}</td><td style="color: ${totaleTrasferimentiConti >= 0 ? '#0d6efd' : '#6f42c1'}; font-weight: bold;">${formatEuro(totaleTrasferimentiConti)}</td><td style="color: ${totaleNettoConti >= 0 ? '#28a745' : '#dc3545'}; font-weight: bold;">${formatEuro(totaleNettoConti)}</td><td style="font-weight: bold; font-size: 1.1em; color: #0d6efd;">${formatEuro(totaleSaldoFinale)}</td></tr>`;
        tabellaSaldi.innerHTML = htmlSaldiConti;
    }

    // 1. Renderizzazione Card Account Top
    disegnaCardsContiWallet(saldiContiMap);

    // 2. Renderizzazione Flusso di Cassa & Trend sub-labels
    document.getElementById('flusso-kpi-netto').innerText = formatEuro(nettoCur);
    document.getElementById('flusso-kpi-entrate').innerText = formatEuro(entrateCur);
    document.getElementById('flusso-kpi-uscite').innerText = formatEuro(speseCur);

    let maxFlusso = Math.max(entrateCur, speseCur);
    let pctEntrate = maxFlusso > 0 ? (entrateCur / maxFlusso) * 100 : 0;
    let pctUscite = maxFlusso > 0 ? (speseCur / maxFlusso) * 100 : 0;

    document.getElementById('bar-entrate').style.width = pctEntrate + '%';
    document.getElementById('bar-uscite').style.width = pctUscite + '%';

    const formatDiff = (cur, prev, isExpense) => {
        if (walletFilter.type === 'all') return "";
        let diff = cur - prev;
        if (diff === 0 && prev === 0) return "";
        let pct = prev !== 0 ? (diff / Math.abs(prev)) * 100 : 0;
        let arrow = diff >= 0 ? '▲' : '▼';
        let color = diff >= 0 ? (isExpense ? '#dc3545' : '#28a745') : (isExpense ? '#28a745' : '#dc3545');
        return `<span style="color: ${color}; background: ${color}20; padding: 2px 8px; border-radius: 12px;">${arrow} ${Math.abs(pct).toFixed(0)}%</span> <span style="color: #6c757d; font-weight: normal;">vs prec.</span>`;
    };

    document.getElementById('flusso-netto-sub').innerHTML = formatDiff(nettoCur, nettoPrev, false);
    // Usiamo il netto generato nel periodo come approssimazione del trend del saldo rispetto al periodo precedente
    document.getElementById('trend-saldo-sub').innerHTML = formatDiff(nettoCur, nettoPrev, false);

    // 3. Renderizzazione Gauges Tachimetro Panoramica
    if (gaugeSaldoObj) gaugeSaldoObj.destroy();
    if (gaugeFlussoObj) gaugeFlussoObj.destroy();
    if (gaugeSpeseObj) gaugeSpeseObj.destroy();

    const createGauge = (id, color, pct) => {
        if (pct < 0) pct = 0; if (pct > 100) pct = 100;
        let ctx = document.getElementById(id).getContext('2d');
        return new Chart(ctx, {
            type: 'doughnut',
            data: { datasets: [{ data: [pct, 100 - pct], backgroundColor: [color, '#f1f3f5'], borderWidth: 0 }] },
            options: { responsive: true, maintainAspectRatio: false, circumference: 180, rotation: 270, cutout: '80%', plugins: { tooltip: { enabled: false } } }
        });
    };

    // Creiamo un effetto visuale "pieno" basandoci su proporzioni visive gradevoli
    gaugeSaldoObj = createGauge('gaugeSaldo', '#fd7e14', totaleSaldoFinale > 0 ? 80 : 0);
    gaugeFlussoObj = createGauge('gaugeFlusso', '#20c997', entrateCur > 0 ? 75 : 0);
    gaugeSpeseObj = createGauge('gaugeSpese', '#dc3545', speseCur > 0 ? 60 : 0);

    document.getElementById('gauge-val-saldo').innerText = formatNumShort(totaleSaldoFinale);
    document.getElementById('gauge-val-flusso').innerText = formatNumShort(nettoCur);
    document.getElementById('gauge-val-spese').innerText = formatNumShort(speseCur);

    // 4. Renderizzazione Grafico Trend Saldo Cumulativo
    let mesiCumulativi = Object.keys(nettoMensileCur).sort();
    let trendLabels = [];
    let trendData = [];
    let runningBalance = totaleSaldoInizioPeriodo;

    if (mesiCumulativi.length === 0) {
        trendLabels = [(startCur.getFullYear() > 1970 ? startCur : new Date()).toISOString().split('T')[0]];
        trendData = [runningBalance];
    } else {
        mesiCumulativi.forEach(m => {
            trendLabels.push(m);
            runningBalance += nettoMensileCur[m];
            trendData.push(runningBalance);
        });
    }

    trendSaldoLabels = trendLabels;
    trendSaldoData = trendData;

    const ctxTrend = document.getElementById('graficoTrendSaldo').getContext('2d');
    if (trendSaldoObj !== null) trendSaldoObj.destroy();
    trendSaldoObj = new Chart(ctxTrend, buildTrendSaldoChartConfig(trendLabels, trendData, true));

    document.getElementById('trend-saldo-kpi').innerText = formatEuro(totaleSaldoFinale);

    // ── CALCOLO MEDIE E RISPARMIO ULTIMI 12 MESI ──────────────────────────────
    const last12Months = [];
    const today = new Date();
    for (let i = 11; i >= 0; i--) {
        const temp = new Date(today.getFullYear(), today.getMonth() - i, 1);
        const yyyy = temp.getFullYear();
        const mm = String(temp.getMonth() + 1).padStart(2, '0');
        last12Months.push(`${yyyy}-${mm}`);
    }

    const l12Data = {};
    last12Months.forEach(m => {
        l12Data[m] = { income: 0, expense: 0 };
    });

    transazioni.forEach(t => {
        let conto = t.account || "Sconosciuto";
        if (activeContiWallet.length > 0 && !activeContiWallet.includes(conto)) return;

        let dataStr = t.data_operazione || t.date;
        if (!dataStr) return;
        let mese = dataStr.substring(0, 7);
        
        if (l12Data[mese] !== undefined) {
            let importo = parseFloat(t.amount) || 0;
            let isTransfer = t.type === 'Transfer' ||
                (t.type && t.type.toLowerCase().match(/(transfer|trasferiment|trasferisci|preleva|giroconto)/)) ||
                (t.category && t.category.toLowerCase().match(/(transfer|trasferiment|trasferisci|preleva|giroconto)/));

            if (!isTransfer) {
                if (t.type === 'Income') {
                    l12Data[mese].income += importo;
                } else if (t.type === 'Expense') {
                    l12Data[mese].expense += Math.abs(importo);
                }
            }
        }
    });

    let l12TotalIncome = 0;
    let l12TotalExpense = 0;
    let l12SavingsPct = [];

    last12Months.forEach(m => {
        const inc = l12Data[m].income;
        const exp = l12Data[m].expense;
        const sav = inc - exp;
        l12TotalIncome += inc;
        l12TotalExpense += exp;
        
        const pct = inc > 0 ? (sav / inc) * 100 : (sav < 0 ? -100 : 0);
        l12SavingsPct.push(pct);
    });

    const l12AvgIncome = l12TotalIncome / 12;
    const l12AvgExpense = l12TotalExpense / 12;
    const l12AvgSavings = (l12TotalIncome - l12TotalExpense) / 12;

    const avgEntrateEl = document.getElementById('wallet-avg-entrate');
    const avgUsciteEl = document.getElementById('wallet-avg-uscite');
    const avgRisparmioEl = document.getElementById('wallet-avg-risparmio');
    const savingsPctKpiEl = document.getElementById('risparmio-pct-kpi');

    if (avgEntrateEl) avgEntrateEl.innerText = formatEuro(l12AvgIncome);
    if (avgUsciteEl) avgUsciteEl.innerText = formatEuro(l12AvgExpense);
    if (avgRisparmioEl) avgRisparmioEl.innerText = formatEuro(l12AvgSavings);
    
    const overall12mPct = l12TotalIncome > 0 ? ((l12TotalIncome - l12TotalExpense) / l12TotalIncome) * 100 : 0;
    if (savingsPctKpiEl) savingsPctKpiEl.innerText = overall12mPct.toFixed(1) + '%';

    const ctxRisparmio = document.getElementById('graficoRisparmioPercentuale');
    if (ctxRisparmio) {
        if (graficoRisparmioPercentualeObj !== null) graficoRisparmioPercentualeObj.destroy();
        graficoRisparmioPercentualeObj = new Chart(ctxRisparmio.getContext('2d'), {
            type: 'line',
            data: {
                labels: last12Months,
                datasets: [{
                    label: 'Risparmio %',
                    data: l12SavingsPct,
                    borderColor: '#20c997',
                    backgroundColor: 'rgba(32, 201, 151, 0.1)',
                    borderWidth: 2,
                    fill: true,
                    tension: 0.4,
                    pointRadius: 3,
                    pointBackgroundColor: '#20c997'
                }]
            },
            options: {
                responsive: true, maintainAspectRatio: false,
                plugins: {
                    legend: { display: false },
                    tooltip: {
                        callbacks: {
                            label: function(ctx) {
                                return 'Risparmio: ' + ctx.raw.toFixed(1) + '%';
                            }
                        }
                    }
                },
                scales: {
                    x: { display: true, grid: { display: false }, ticks: { maxTicksLimit: 6, color: '#64748b', font: { size: 10 } } },
                    y: {
                        display: true,
                        ticks: {
                            callback: function(v) { return v.toFixed(0) + '%'; },
                            color: '#64748b',
                            font: { size: 10 }
                        },
                        grid: { borderDash: [5, 5], color: 'rgba(0,0,0,0.05)' }
                    }
                }
            }
        });
    }
}

// Configurazione condivisa per il grafico "Tendenza del saldo" (widget compatto e vista a schermo intero).
function buildTrendSaldoChartConfig(labels, data, compatto) {
    const minVal = data.length ? Math.min(...data) : 0;
    const maxVal = data.length ? Math.max(...data) : 0;
    // Margine del 10% solo sul minimo, per non schiacciare la linea in basso.
    const minScala = minVal < 0 ? minVal * 1.1 : minVal * 0.9;

    return {
        type: 'line',
        plugins: [createWalletEventsChartPlugin(walletEvents, labels)],
        data: {
            labels: labels,
            datasets: [{
                label: 'Saldo',
                data: data,
                borderColor: '#0d6efd',
                backgroundColor: 'rgba(13, 110, 253, 0.1)',
                borderWidth: 2,
                fill: true,
                tension: 0.4,
                pointRadius: compatto ? 0 : 3,
                pointBackgroundColor: '#0d6efd',
                pointHitRadius: 10
            }]
        },
        options: {
            responsive: true, maintainAspectRatio: false,
            plugins: {
                legend: { display: false },
                tooltip: {
                    callbacks: {
                        label: function (ctx) { return formatEuro(ctx.raw); },
                        afterBody: function (tooltipItems) {
                            if (!tooltipItems || !tooltipItems.length || !walletEvents.length) return '';
                            const label = tooltipItems[0].label;
                            const month = (label || '').substring(0, 7);
                            const evts = walletEvents.filter(e => (e.event_date || '').substring(0, 7) === month);
                            if (!evts.length) return '';
                            return '\n📌 ' + evts.map(e => e.title + (e.notes ? ` (${e.notes})` : '')).join('\n📌 ');
                        }
                    }
                }
            },
            scales: {
                x: {
                    display: true,
                    grid: { display: false },
                    ticks: { maxTicksLimit: compatto ? 6 : 12, color: '#64748b', font: { size: compatto ? 10 : 11 } }
                },
                y: {
                    display: true,
                    min: minScala,
                    max: maxVal === minVal ? undefined : maxVal * 1.02,
                    ticks: {
                        callback: function (v) { return formatEuro(v); },
                        color: '#64748b',
                        font: { size: compatto ? 10 : 11 },
                        maxTicksLimit: compatto ? 4 : 8
                    },
                    grid: { borderDash: [5, 5], color: 'rgba(0,0,0,0.05)' }
                }
            }
        }
    };
}

// Apre il grafico della tendenza del saldo in una vista interna a schermo intero,
// riutilizzando i dati già calcolati da aggiornaDashboardWallet().
function apriTrendSaldoFullscreen() {
    const modal = document.getElementById('modal-trend-saldo-fullscreen');
    const canvas = document.getElementById('graficoTrendSaldoFullscreen');
    if (!modal || !canvas) return;

    modal.style.display = 'flex';

    if (trendSaldoObjFullscreen !== null) {
        trendSaldoObjFullscreen.destroy();
        trendSaldoObjFullscreen = null;
    }
    trendSaldoObjFullscreen = new Chart(canvas.getContext('2d'), buildTrendSaldoChartConfig(trendSaldoLabels, trendSaldoData, false));
}

function chiudiTrendSaldoFullscreen() {
    const modal = document.getElementById('modal-trend-saldo-fullscreen');
    if (modal) modal.style.display = 'none';
    if (trendSaldoObjFullscreen !== null) {
        trendSaldoObjFullscreen.destroy();
        trendSaldoObjFullscreen = null;
    }
}

function openPdfMappingModal(text) {
    document.getElementById('pdf-preview-content').innerText = text;
    document.getElementById('pdf_map_date').value = '';
    document.getElementById('pdf_map_asset_name').value = '';
    document.getElementById('pdf_map_operation_type').value = 'Buy';
    document.getElementById('pdf_map_price_per_share').value = '';
    document.getElementById('pdf_map_fees').value = '0';
    document.getElementById('pdf_map_quantity').value = '';
    document.getElementById('pdf_map_total_value').value = '';

    document.getElementById('pdf-mapping-modal').style.display = 'flex';
}

function assignSelectedTextToInput(inputId) {
    let selection = window.getSelection().toString().trim();
    if (selection) {
        document.getElementById(inputId).value = selection;
    } else {
        alert("Seleziona prima del testo nell'anteprima del PDF.");
    }
}

function parseLocalizedNumber(str) {
    if (!str) return 0;
    str = str.replace(/[€$\s+]/g, '');
    if (str.includes(',') && str.includes('.')) {
        if (str.lastIndexOf(',') > str.lastIndexOf('.')) {
            str = str.replace(/\./g, '').replace(',', '.');
        } else {
            str = str.replace(/,/g, '');
        }
    } else {
        str = str.replace(',', '.');
    }
    return parseFloat(str) || 0;
}

async function confermaPdfMapping() {
    let asset_name = document.getElementById('pdf_map_asset_name').value.trim();
    let date = document.getElementById('pdf_map_date').value.trim();
    let operation_type = document.getElementById('pdf_map_operation_type').value;
    let price_per_share = parseLocalizedNumber(document.getElementById('pdf_map_price_per_share').value);
    let fees = parseLocalizedNumber(document.getElementById('pdf_map_fees').value);
    let quantity = parseLocalizedNumber(document.getElementById('pdf_map_quantity').value);
    let total_value = parseLocalizedNumber(document.getElementById('pdf_map_total_value').value);
    let asset_type = 'ETF';

    if (!asset_name || !date || !price_per_share || !quantity) {
        alert("Compila tutti i campi obbligatori (Data, Strumento, Prezzo, Quantità).");
        return;
    }

    if (total_value === 0) {
        total_value = (price_per_share * quantity) + (operation_type === 'Buy' ? fees : -fees);
    }

    let formattedDate = date;
    if (date.includes('/')) {
        let parts = date.split('/');
        if (parts.length === 3) formattedDate = `${parts[2]}-${parts[1]}-${parts[0]}`;
    } else if (date.includes('.')) {
        let parts = date.split('.');
        if (parts.length === 3) formattedDate = `${parts[2]}-${parts[1]}-${parts[0]}`;
    }

    let nuovaTransazione = {
        date: formattedDate, asset_name: asset_name, operation_type: operation_type,
        price_per_share: price_per_share, fees: fees, quantity: quantity, total_value: total_value, asset_type: asset_type
    };

    try {
        let risposta = await fetch('/api/transactions?portfolio_id=' + activePortfolioId, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(nuovaTransazione)
        });

        if (risposta.ok) {
            alert("Transazione importata con successo!");
            document.getElementById('pdf-mapping-modal').style.display = 'none';
            document.getElementById('file-pdf').value = '';
            document.getElementById('loading-grafico').style.display = 'block';
            document.getElementById('loading-grafico').innerText = "Aggiornamento dati...";
            caricaDati();
        } else {
            let res = await risposta.json();
            alert("Errore: " + (res.errore || "Impossibile salvare la transazione."));
        }
    } catch (e) { alert("Errore di rete."); }
}

// 9.1 IMPORTA SINGOLA TRANSAZIONE DA PDF
async function importaPDF(event) {
    let file = event.target.files[0];
    if (!file) return;

    let fonte = document.getElementById('fonte-pdf').value;

    if (fonte === 'Custom') {
        let formData = new FormData();
        formData.append("file", file);
        document.getElementById('loading-grafico').style.display = 'block';
        document.getElementById('loading-grafico').innerText = "Estrazione testo dal PDF in corso...";
        try {
            let res = await fetch('/api/preview_pdf', { method: 'POST', body: formData });
            document.getElementById('loading-grafico').style.display = 'none';
            if (!res.ok) {
                let err = await res.json();
                alert(err.errore || "Errore nella lettura del file");
                event.target.value = '';
                return;
            }
            let data = await res.json();
            openPdfMappingModal(data.text);
        } catch (e) { alert("Errore di rete"); event.target.value = ''; document.getElementById('loading-grafico').style.display = 'none'; }
        return;
    }

    let formData = new FormData();
    formData.append("file", file);
    formData.append("fonte", fonte);

    document.getElementById('loading-grafico').style.display = 'block';
    document.getElementById('loading-grafico').innerText = "Analisi del PDF in corso...";
    document.getElementById('graficoAndamento').style.display = 'none';

    try {
        let risposta = await fetch('/api/import_pdf?portfolio_id=' + activePortfolioId, { method: 'POST', body: formData });
        let result = await risposta.json();

        if (risposta.ok) {
            alert(result.messaggio);
            caricaDati();
        } else {
            alert(result.errore || "Errore durante l'importazione.");
            caricaDati();
        }
    } catch (error) {
        alert("Errore di rete durante l'importazione del PDF.");
    } finally {
        event.target.value = ''; // Resetta l'input per permettere nuovi caricamenti
    }
}

// --- 10. FUNZIONI WALLET BUDGETBAKERS ---
/*
async function caricaTokenWallet() {
    try {
        let risposta = await fetch('/api/config/wallet_token');
        let data = await risposta.json();
        if (data.token) {
            document.getElementById('wallet-token').value = data.token;
        }
    } catch (e) {
        console.error("Errore caricamento token:", e);
    }
}

async function salvaTokenWallet() {
    let token = document.getElementById('wallet-token').value.trim();
    if (!token) {
        alert("Inserisci un token valido.");
        return;
    }
    try {
        let risposta = await fetch('/api/config/wallet_token', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ token: token })
        });
        if (risposta.ok) {
            alert("Token salvato con successo!");
        }
    } catch (e) {
        alert("Errore nel salvataggio del token.");
    }
}

async function syncWallet() {
    let token = document.getElementById('wallet-token').value.trim();
    if (!token) {
        alert("Salva prima un token API valido.");
        return;
    }
    
    document.getElementById('loading-wallet').style.display = 'block';
    
    try {
        let risposta = await fetch('/api/wallet/sync', { method: 'POST' });
        let data = await risposta.json();
        if (risposta.ok) {
            await caricaSaldiWallet();
        } else {
            alert(data.errore || "Errore durante la sincronizzazione.");
        }
    } catch (e) {
        alert("Errore di rete durante la sincronizzazione.");
    } finally {
        document.getElementById('loading-wallet').style.display = 'none';
    }
}

async function caricaSaldiWallet() {
    try {
        let risposta = await fetch('/api/wallet/saldi');
        let datiSaldi = await risposta.json();
        
        if (datiSaldi.length === 0) {
            let ndw = document.getElementById('no-data-wallet');
            if (ndw) ndw.style.display = 'block';
            if (graficoSaldiObj !== null) {
                graficoSaldiObj.destroy();
                graficoSaldiObj = null;
            }
            return;
        }
        
        let ndw = document.getElementById('no-data-wallet');
        if (ndw) ndw.style.display = 'none';
        
        let dateSet = new Set();
        let accountNames = new Set();
        datiSaldi.forEach(r => {
            dateSet.add(r.data);
            accountNames.add(r.account_name);
        });

        let dates = Array.from(dateSet).sort();
        let datasets = [];
        let accountList = Array.from(accountNames);
        let colors = ['#0d6efd', '#28a745', '#ffc107', '#dc3545', '#6f42c1', '#17a2b8', '#fd7e14', '#20c997', '#e83e8c', '#6610f2'];

        accountList.forEach((accName, index) => {
            let dataForAcc = [];
            let lastBalance = 0;
            dates.forEach(d => {
                let record = datiSaldi.find(r => r.data === d && r.account_name === accName);
                if (record) lastBalance = record.saldo; // Mantiene il saldo precedente se non è stato letto un aggiornamento quel giorno
                dataForAcc.push(lastBalance);
            });
            
            datasets.push({
                label: accName,
                data: dataForAcc,
                backgroundColor: colors[index % colors.length] + '40',
                borderColor: colors[index % colors.length],
                fill: true,
                borderWidth: 2,
                tension: 0.1,
                pointRadius: 3
            });
        });

        if (graficoSaldiObj !== null) graficoSaldiObj.destroy();
        const ctx = document.getElementById('graficoSaldiWallet').getContext('2d');
        graficoSaldiObj = new Chart(ctx, {
            type: 'line',
            data: { labels: dates, datasets: datasets },
            options: {
                responsive: true, maintainAspectRatio: false,
                interaction: { mode: 'index', intersect: false },
                plugins: {
                    legend: { position: 'top', labels: { usePointStyle: true, boxWidth: 10 } },
                    tooltip: {
                        callbacks: {
                            label: function(context) { return context.dataset.label + ': ' + formatEuro(context.raw); },
                            footer: function(tooltipItems) {
                                let total = 0;
                                tooltipItems.forEach(function(ti) { total += ti.parsed.y; });
                                return 'Totale Liquido: ' + formatEuro(total);
                            }
                        }
                    }
                },
                scales: {
                    x: { grid: { display: false } },
                    y: { 
                        stacked: true, grid: { color: '#f1f3f5' },
                        ticks: { callback: function(value) { return '€' + value.toLocaleString('it-IT'); } }
                    }
                }
            }
        });
    } catch (e) {
        console.error("Errore nel caricamento del grafico saldi:", e);
    }
}
*/

// --- 11. AGGIORNAMENTO AUTOMATICO UI (ORE 17:00) ---
function scheduleDailyUpdate() {
    let now = new Date();
    // Impostiamo l'aggiornamento UI alle 17:00:10 (10 secondi dopo l'avvio del task backend)
    let targetTime = new Date(now.getFullYear(), now.getMonth(), now.getDate(), 17, 0, 10, 0);
    let millisTillTarget = targetTime - now;

    if (millisTillTarget < 0) {
        millisTillTarget += 86400000; // Se sono già passate le 17:00:10, schedula per domani (+24h in ms)
    }

    setTimeout(function () {
        console.log("Esecuzione aggiornamento automatico della dashboard (17:00:10)");
        handleReload();
        scheduleDailyUpdate(); // Riprogramma per il giorno successivo
    }, millisTillTarget);
}

// --- FILTRI TABELLE ---
function filtraTabella(tbodyId, query) {
    let tbody = document.getElementById(tbodyId);
    if (!tbody) return;
    let trs = tbody.getElementsByTagName('tr');
    let filtro = query.toLowerCase();
    for (let i = 0; i < trs.length; i++) {
        let textVal = trs[i].textContent || trs[i].innerText;
        if (textVal.toLowerCase().indexOf(filtro) > -1) {
            trs[i].style.display = "";
        } else {
            trs[i].style.display = "none";
        }
    }
}

// --- PAGINAZIONE WALLET ---
let currentPageWallet = 1;
let itemsPerPageWallet = 20;
let currentFiltertestoWallet = "";
let currentFilterContoWallet = [];
let currentFilterCategoriaWallet = [];
let currentFilterMacroWallet = [];
let transazioniValideWallet = [];
let walletChartVista = 'dettaglio';
let walletChartVociNascoste = new Set();
let walletChartUltimoContesto = null;

// --- TABLE DATE WIDGET (shared with walletFilter) ---
let tdfUiMesiYear = new Date().getFullYear();
let tdfUiDecadeStart = Math.floor(new Date().getFullYear() / 10) * 10;

function initTableDateFilter() {
    aggiornaTableDateUI();
    document.addEventListener('click', (e) => {
        const wrapper = document.getElementById('table-date-filter-wrapper');
        const popover = document.getElementById('table-date-filter-popover');
        if (wrapper && popover && !wrapper.contains(e.target)) {
            popover.style.display = 'none';
        }
    }, true);
}

function toggleTableDateFilter() {
    const pop = document.getElementById('table-date-filter-popover');
    if (!pop) return;
    const isVisible = pop.style.display !== 'none';
    pop.style.display = isVisible ? 'none' : 'block';
    if (!isVisible) {
        const tab = walletFilter.type === 'all' ? 'all' : (walletFilter.type === 'month' ? 'months' : walletFilter.type === 'custom' ? 'custom' : 'years');
        switchTableDateTab(tab);
    }
}

function switchTableDateTab(tab) {
    ['custom','months','years','all'].forEach(t => {
        const btn = document.getElementById('tdf-btn-' + t);
        const content = document.getElementById('tdf-tab-' + t);
        if (btn) btn.classList.remove('active');
        if (content) content.style.display = 'none';
    });
    const activeBtn = document.getElementById('tdf-btn-' + tab);
    const activeContent = document.getElementById('tdf-tab-' + tab);
    if (activeBtn) activeBtn.classList.add('active');
    if (activeContent) activeContent.style.display = '';
    if (tab === 'months') renderTableGridMesi();
    if (tab === 'years') renderTableGridAnni();
}

function renderTableGridMesi() {
    const label = document.getElementById('tdf-mesi-anno-label');
    if (label) label.textContent = tdfUiMesiYear;
    const grid = document.getElementById('tdf-grid-mesi');
    if (!grid) return;
    const nomi = ['Gen','Feb','Mar','Apr','Mag','Giu','Lug','Ago','Set','Ott','Nov','Dic'];
    grid.innerHTML = nomi.map((m, i) => {
        const isActive = walletFilter.type === 'month' && walletFilter.month === i && walletFilter.year === tdfUiMesiYear;
        return `<div class="date-grid-btn ${isActive ? 'active' : ''}" onclick="selezionaTableMese(${tdfUiMesiYear}, ${i})">${m}</div>`;
    }).join('');
}

function renderTableGridAnni() {
    const label = document.getElementById('tdf-anni-decennio-label');
    if (label) label.textContent = tdfUiDecadeStart + ' – ' + (tdfUiDecadeStart + 9);
    const grid = document.getElementById('tdf-grid-anni');
    if (!grid) return;
    let html = '';
    for (let y = tdfUiDecadeStart; y < tdfUiDecadeStart + 10; y++) {
        const isActive = walletFilter.type === 'year' && walletFilter.year === y;
        html += `<div class="date-grid-btn ${isActive ? 'active' : ''}" onclick="selezionaTableAnno(${y})">${y}</div>`;
    }
    grid.innerHTML = html;
}

function cambiaTableAnnoMesi(dir) { tdfUiMesiYear += dir; renderTableGridMesi(); }
function cambiaTableDecennio(dir) { tdfUiDecadeStart += dir * 10; renderTableGridAnni(); }

function selezionaTableMese(year, month) {
    walletFilter.type = 'month'; walletFilter.year = year; walletFilter.month = month;
    uiMesiYear = year;
    document.getElementById('table-date-filter-popover').style.display = 'none';
    applicaFiltroWalletUI(true);
}

function selezionaTableAnno(year) {
    walletFilter.type = 'year'; walletFilter.year = year;
    uiAnniDecadeStart = Math.floor(year / 10) * 10;
    document.getElementById('table-date-filter-popover').style.display = 'none';
    applicaFiltroWalletUI(true);
}

function applicaTableFiltroCustom() {
    const from = document.getElementById('tdf-date-from')?.value;
    const to = document.getElementById('tdf-date-to')?.value;
    if (!from || !to) return;
    walletFilter.type = 'custom'; walletFilter.customFrom = from; walletFilter.customTo = to;
    document.getElementById('table-date-filter-popover').style.display = 'none';
    applicaFiltroWalletUI(true);
}

function resetTableFilter() {
    walletFilter.type = 'all';
    const pop = document.getElementById('table-date-filter-popover');
    if (pop) pop.style.display = 'none';
    applicaFiltroWalletUI(true);
}

function spostaTableFiltro(dir) {
    spostaPeriodoFiltro(dir);
}

function aggiornaTableDateUI() {
    const el = document.getElementById('table-date-filter-text');
    if (!el) return;
    const nomi = ['Gen','Feb','Mar','Apr','Mag','Giu','Lug','Ago','Set','Ott','Nov','Dic'];
    if (walletFilter.type === 'all') el.textContent = 'Tutto lo storico';
    else if (walletFilter.type === 'year') el.textContent = walletFilter.year;
    else if (walletFilter.type === 'month') el.textContent = nomi[walletFilter.month] + ' ' + walletFilter.year;
    else if (walletFilter.type === 'custom') {
        let df = walletFilter.customFrom.split('-'); let dt = walletFilter.customTo.split('-');
        el.textContent = `${df[2]}/${df[1]}/${df[0].substring(2)} - ${dt[2]}/${dt[1]}/${dt[0].substring(2)}`;
    }
}


function applicaFiltriWallet() {
    const tDOM = document.getElementById('filtroWalletTesto');
    currentFiltertestoWallet = tDOM ? tDOM.value.toLowerCase() : "";
    currentPageWallet = 1;
    renderTabellaWallet();
}

function toggleFiltroPill(tipo, valore) {
    let arr = tipo === 'conto' ? currentFilterContoWallet
            : tipo === 'macro' ? currentFilterMacroWallet
            : currentFilterCategoriaWallet;
    
    if (valore === "") {
        arr.length = 0; 
    } else {
        const index = arr.indexOf(valore);
        if (index > -1) {
            arr.splice(index, 1);
        } else {
            arr.push(valore);
        }
    }
    
    renderFiltroPills(tipo);
    applicaFiltriWallet();
}

function renderFiltroPills(tipo) {
    const arr = tipo === 'conto' ? currentFilterContoWallet
              : tipo === 'macro' ? currentFilterMacroWallet
              : currentFilterCategoriaWallet;
    const containerId = tipo === 'conto' ? 'filtroWalletConto'
                      : tipo === 'macro' ? 'filtroWalletMacro'
                      : 'filtroWalletCategoria';
    const container = document.getElementById(containerId);
    if (!container) return;
    
    Array.from(container.children).forEach(pill => {
        let val = pill.getAttribute('data-value');
        if ((val === "" && arr.length === 0) || (val !== "" && arr.includes(val))) {
            pill.style.background = '#0d6efd';
            pill.style.color = 'white';
            pill.style.borderColor = '#0d6efd';
        } else {
            pill.style.background = '#f8f9fa';
            pill.style.color = '#333';
            pill.style.borderColor = '#ced4da';
        }
    });
}

function popolaFiltroPills(tipo, opzioni) {
    const containerId = tipo === 'conto' ? 'filtroWalletConto'
                      : tipo === 'macro' ? 'filtroWalletMacro'
                      : 'filtroWalletCategoria';
    const container = document.getElementById(containerId);
    if (!container) return;
    
    let labelTutti;
    if (tipo === 'conto') labelTutti = document.documentElement.lang === 'it' ? 'Tutti i Conti' : 'All Accounts';
    else if (tipo === 'macro') labelTutti = document.documentElement.lang === 'it' ? 'Tutte le Macro' : 'All Macros';
    else labelTutti = document.documentElement.lang === 'it' ? 'Tutte le Categorie' : 'All Categories';
    
    let html = `<div onclick="toggleFiltroPill('${tipo}', '')" data-value="" style="padding: 4px 10px; border-radius: 12px; border: 1px solid #ced4da; font-size: 0.85em; cursor: pointer; user-select: none; transition: 0.2s;">${labelTutti}</div>`;

    const pillStyle = 'padding: 4px 10px; border-radius: 12px; border: 1px solid #ced4da; cursor: pointer; user-select: none; transition: 0.2s;';
    const pill = (val, label, extra, title) =>
        `<div onclick="toggleFiltroPill('${tipo}', this.dataset.value)" data-value="${escapeHtml(val)}"${title ? ` title="${escapeHtml(title)}"` : ''} style="${pillStyle} ${extra || ''}">${label}</div>`;

    if (tipo !== 'categoria') {
        opzioni.forEach(opt => { html += pill(opt, escapeHtml(opt)); });
        container.innerHTML = html;
        renderFiltroPills(tipo);
        return;
    }

    // Categoria: le sottocategorie di secondo livello vengono raggruppate sotto il padre
    let gruppi = {}, libere = [];
    opzioni.forEach(opt => {
        let padre = getGroupForCategory(opt);
        if (padre) {
            if (!gruppi[padre]) gruppi[padre] = [];
            gruppi[padre].push(opt);
        } else {
            libere.push(opt);
        }
    });
    // Un padre che ha anche transazioni proprie compare come primo chip del suo gruppo
    libere = libere.filter(opt => {
        if (!gruppi[opt]) return true;
        gruppi[opt].unshift(opt);
        return false;
    });

    const titoloPadre = document.documentElement.lang === 'it' ? 'Include le sottocategorie' : 'Includes subcategories';
    Object.keys(gruppi).sort((a, b) => a.localeCompare(b, 'it')).forEach(padre => {
        let figli = gruppi[padre];
        let nFigli = figli.filter(f => f !== padre).length;
        html += pill(padre, `▾ ${escapeHtml(padre)}`, 'font-size: 0.85em;', `${titoloPadre} (${nFigli})`);
        figli.forEach(f => {
            if (f === padre) return;
            html += pill(f, escapeHtml(f), 'font-size: 0.8em; margin-left: 10px;');
        });
    });
    libere.sort((a, b) => a.localeCompare(b, 'it')).forEach(opt => {
        html += pill(opt, escapeHtml(opt), 'font-size: 0.85em;');
    });
    container.innerHTML = html;
    renderFiltroPills(tipo);
}


function cambiaPaginaWallet(delta) {
    currentPageWallet += delta;
    renderTabellaWallet();
}

function renderTabellaWallet() {
    let filtrate = transazioniValideWallet;
    if (currentFiltertestoWallet) {
        filtrate = filtrate.filter(t => {
            let dParts = t.dataStr.split('-');
            let dataVis = dParts.length === 3 ? `${dParts[2]}/${dParts[1]}/${dParts[0]}` : t.dataStr;
            let gruppoT = getGroupForCategory(t.cat.replace(' (Trasf.)', '')) || '';
            let macroT = t.macro || getMacroForCategory(t.cat.replace(' (Trasf.)', ''));
            let fullText = `${dataVis} ${t.conto} ${t.cat} ${gruppoT} ${macroT} ${t.note || ''} ${t.importo}`.toLowerCase();
            return fullText.includes(currentFiltertestoWallet);
        });
    }
    if (currentFilterContoWallet && currentFilterContoWallet.length > 0) {
        filtrate = filtrate.filter(t => currentFilterContoWallet.includes(t.conto));
    }
    if (currentFilterMacroWallet && currentFilterMacroWallet.length > 0) {
        filtrate = filtrate.filter(t => currentFilterMacroWallet.includes(t.macro || getMacroForCategory(t.cat.replace(' (Trasf.)', ''))));
    }
    if (currentFilterCategoriaWallet && currentFilterCategoriaWallet.length > 0) {
        filtrate = filtrate.filter(t => {
            let cat = t.cat.replace(' (Trasf.)', '');
            return currentFilterCategoriaWallet.some(sel => sel === cat || getGroupForCategory(cat) === sel);
        });
    }


    let totaleFiltrato = 0;
    filtrate.forEach(t => {
        if (!t.isTransfer) {
            totaleFiltrato += (t.importo || 0);
        }
    });

    let totalePagine = Math.ceil(filtrate.length / itemsPerPageWallet) || 1;
    if (currentPageWallet < 1) currentPageWallet = 1;
    if (currentPageWallet > totalePagine) currentPageWallet = totalePagine;

    let start = (currentPageWallet - 1) * itemsPerPageWallet;
    let end = start + itemsPerPageWallet;
    let paginated = filtrate.slice(start, end);

    // Unione delle categorie presenti nei dati e di tutta la tassonomia (così le
    // sottocategorie ancora vuote restano selezionabili dalla tabella)
    let catSet = new Set(transazioniWalletGlobal.map(tg => tg.category || "Altro"));
    if (window.walletTaxonomy && window.walletTaxonomy.taxonomy) {
        window.walletTaxonomy.taxonomy.forEach(item => {
            item.subcategories.forEach(sub => {
                catSet.add(sub);
                (item.children && item.children[sub] || []).forEach(child => catSet.add(child));
            });
        });
    }
    let tutteCategorie = Array.from(catSet).sort();

    let isIt = document.documentElement.lang === 'it';
    let htmlRighe = "";
    paginated.forEach(t => {
        let dParts = t.dataStr.split('-');
        let dataVis = dParts.length === 3 ? `${dParts[2]}/${dParts[1]}/${dParts[0]}` : t.dataStr;
        let coloreImporto = '#212529';
        if (t.isTransfer) {
            coloreImporto = t.importo > 0 ? '#0d6efd' : (t.importo < 0 ? '#6f42c1' : '#212529');
        } else {
            coloreImporto = t.importo > 0 ? '#28a745' : (t.importo < 0 ? '#dc3545' : '#212529');
        }
        
        let selectCat = `<select onchange="aggiornaCategoriaWallet(${t.id}, this.value)" style="border: 1px solid #ced4da; border-radius: 4px; padding: 4px; font-size: 0.9em; cursor: pointer; max-width: 150px;">`;
        let catAttuale = t.cat.replace(' (Trasf.)', '');
        let optionTrovata = false;
        // Raggruppa le opzioni per macro (optgroup) e, dove esiste, per livello intermedio
        let perMacro = {};
        tutteCategorie.forEach(c => {
            let m = getMacroForCategory(c);
            if (!perMacro[m]) perMacro[m] = [];
            perMacro[m].push(c);
        });
        Object.keys(perMacro).sort((a, b) => a.localeCompare(b, 'it')).forEach(macro => {
            selectCat += `<optgroup label="${macro.replace(/"/g, '&quot;')}">`;
            perMacro[macro].sort((a, b) => a.localeCompare(b, 'it')).forEach(c => {
                let selected = (c === catAttuale) ? 'selected' : '';
                if (c === catAttuale) optionTrovata = true;
                selectCat += `<option value="${c.replace(/"/g, '&quot;')}" ${selected}>${c}</option>`;
            });
            selectCat += `</optgroup>`;
        });
        if (!optionTrovata) {
            selectCat += `<option value="${catAttuale.replace(/"/g, '&quot;')}" selected>${catAttuale}</option>`;
        }
        selectCat += `</select>`;
        if (t.isTransfer) {
            selectCat += ' <span style="font-size:0.8em; color:#6c757d;">(Trasf.)</span>';
        } else {
            let macroLabel = t.macro || getMacroForCategory(catAttuale);
            let groupLabel = getGroupForCategory(catAttuale);
            if (groupLabel && groupLabel !== catAttuale) {
                selectCat += ` <span title="${isIt ? 'Sottocategoria di' : 'Subcategory of'}: ${groupLabel}" style="display:inline-block; font-size:0.72em; color:#0b5ed7; background:#cfe2ff; border-radius:10px; padding:1px 7px; margin-left:4px; vertical-align:middle;">${groupLabel}</span>`;
            } else if (macroLabel && macroLabel !== catAttuale) {
                selectCat += ` <span title="${isIt ? 'Macro-categoria' : 'Macro-category'}: ${macroLabel}" style="display:inline-block; font-size:0.72em; color:#495057; background:#e9ecef; border-radius:10px; padding:1px 7px; margin-left:4px; vertical-align:middle;">${macroLabel}</span>`;
            }
        }

        htmlRighe += `<tr>
            <td style="text-align: center;"><input type="checkbox" class="wallet-row-checkbox" value="${t.id}" onchange="aggiornaStatoEliminaWallet()"></td>
            <td style="text-align: center;">
                <button class="btn-elimina" style="color: #198754; padding: 2px 4px; font-size: 1.1em;" onclick="modificaTransazioneWallet(${t.id})" title="${isIt ? 'Modifica transazione' : 'Edit transaction'}">✏️</button>
            </td>
            <td>${dataVis}</td>
            <td>${t.conto}</td>
            <td>${selectCat}</td>
            <td>${t.note || ''}</td>
            <td style="color: ${coloreImporto}; font-weight: bold;">${formatEuro(t.importo)}</td>
        </tr>`;
    });

    if (filtrate.length === 0) {
        htmlRighe = `<tr><td colspan="7" style="text-align: center; color: var(--text-muted); padding: 20px;">${window.Translations.noTransactionsFound || 'No transactions found.'}</td></tr>`;
    }
    document.getElementById("corpo-tabella-wallet").innerHTML = htmlRighe;
    
    // Resetta master checkbox
    let masterCb = document.getElementById('selectAllWallet');
    if (masterCb) masterCb.checked = false;
    aggiornaStatoEliminaWallet();

    let btnPrev = `<button onclick="cambiaPaginaWallet(-1)" ${currentPageWallet === 1 ? 'disabled' : ''} style="padding: 5px 10px; margin-right: 5px; cursor: ${currentPageWallet === 1 ? 'not-allowed' : 'pointer'}; border: 1px solid #ced4da; background-color: #f8f9fa; border-radius: 4px;">&laquo; Precedente</button>`;
    let btnNext = `<button onclick="cambiaPaginaWallet(1)" ${currentPageWallet === totalePagine ? 'disabled' : ''} style="padding: 5px 10px; margin-left: 5px; cursor: ${currentPageWallet === totalePagine ? 'not-allowed' : 'pointer'}; border: 1px solid #ced4da; background-color: #f8f9fa; border-radius: 4px;">Successivo &raquo;</button>`;
    
    let labelTotale = document.documentElement.lang === 'it' ? 'Totale transazioni' : 'Total transactions';
    let pagHtml = `<div style="text-align: center; margin-top: 15px; display: flex; justify-content: center; align-items: center; color: #495057;">${btnPrev} <span style="margin: 0 15px;">Pagina ${currentPageWallet} di ${totalePagine} (${labelTotale}: ${filtrate.length})</span> ${btnNext}</div>`;

    let container = document.getElementById("paginazione-wallet-container");
    if (container) {
        container.innerHTML = pagHtml;
    }

    let saldoFiltriDOM = document.getElementById("wallet-saldo-filtri");
    if (saldoFiltriDOM) {
        let labelSaldo = document.documentElement.lang === 'it' ? 'Saldo filtri' : 'Filtered balance';
        saldoFiltriDOM.innerHTML = `(${labelSaldo}: <span style="color: ${totaleFiltrato >= 0 ? '#28a745' : '#dc3545'}; font-weight: bold;">${formatEuro(totaleFiltrato)}</span>)`;
    }
}

// --- PAGINAZIONE INVESTIMENTI ---
let currentPageInvestimenti = 1;
let itemsPerPageInvestimenti = 20;
let currentFiltertestoInvestimenti = "";
let currentFilterStrumentoInv = [];
let currentFilterTipoAssetInv = [];
let currentFilterTipoOpInv = [];
let transazioniValideInvestimenti = [];

function applicaFiltriInvestimenti() {
    const tDOM = document.getElementById('filtroInvestimentiTesto');
    currentFiltertestoInvestimenti = tDOM ? tDOM.value.toLowerCase() : "";
    currentPageInvestimenti = 1;
    renderTabellaInvestimenti();
}

function toggleFiltroPillInv(tipo, valore) {
    let arr = tipo === 'strumento' ? currentFilterStrumentoInv
             : tipo === 'tipoAsset' ? currentFilterTipoAssetInv
             : currentFilterTipoOpInv;
    if (valore === "") {
        arr.length = 0;
    } else {
        const idx = arr.indexOf(valore);
        if (idx > -1) arr.splice(idx, 1); else arr.push(valore);
    }
    renderFiltroPillsInv(tipo);
    currentPageInvestimenti = 1;
    renderTabellaInvestimenti();
}

function renderFiltroPillsInv(tipo) {
    const arr = tipo === 'strumento' ? currentFilterStrumentoInv
               : tipo === 'tipoAsset' ? currentFilterTipoAssetInv
               : currentFilterTipoOpInv;
    const containerId = tipo === 'strumento' ? 'filtroInvStrumento'
                      : tipo === 'tipoAsset' ? 'filtroInvTipoAsset'
                      : 'filtroInvTipoOp';
    const container = document.getElementById(containerId);
    if (!container) return;
    Array.from(container.children).forEach(pill => {
        const val = pill.getAttribute('data-value');
        const active = (val === "" && arr.length === 0) || (val !== "" && arr.includes(val));
        pill.style.background = active ? '#0d6efd' : '#f8f9fa';
        pill.style.color = active ? 'white' : '#333';
        pill.style.borderColor = active ? '#0d6efd' : '#ced4da';
    });
}

function popolaFiltroPillsInv(tipo, opzioni) {
    const containerId = tipo === 'strumento' ? 'filtroInvStrumento'
                      : tipo === 'tipoAsset' ? 'filtroInvTipoAsset'
                      : 'filtroInvTipoOp';
    const container = document.getElementById(containerId);
    if (!container) return;
    const isIt = document.documentElement.lang === 'it';
    const labelTutti = tipo === 'strumento' ? (isIt ? 'Tutti' : 'All')
                     : tipo === 'tipoAsset' ? (isIt ? 'Tutti' : 'All')
                     : (isIt ? 'Tutti' : 'All');
    let html = `<div onclick="toggleFiltroPillInv('${tipo}', '')" data-value="" style="padding: 4px 10px; border-radius: 12px; border: 1px solid #ced4da; font-size: 0.82em; cursor: pointer; user-select: none; transition: 0.2s; white-space: nowrap;">${labelTutti}</div>`;
    opzioni.forEach(opt => {
        const safeOpt = opt.replace(/'/g, "\\'");
        html += `<div onclick="toggleFiltroPillInv('${tipo}', '${safeOpt}')" data-value="${opt}" style="padding: 4px 10px; border-radius: 12px; border: 1px solid #ced4da; font-size: 0.82em; cursor: pointer; user-select: none; transition: 0.2s; white-space: nowrap;">${opt}</div>`;
    });
    container.innerHTML = html;
    renderFiltroPillsInv(tipo);
}

function applicaFiltroInvestimentiTesto(testo) {
    currentFiltertestoInvestimenti = testo.toLowerCase();
    currentPageInvestimenti = 1;
    renderTabellaInvestimenti();
}


function cambiaPaginaInvestimenti(delta) {
    currentPageInvestimenti += delta;
    renderTabellaInvestimenti();
}

function renderTabellaInvestimenti() {
    let filtrate = transazioniValideInvestimenti;
    if (currentFiltertestoInvestimenti) {
        filtrate = filtrate.filter(t => {
            let fullText = `${t.date} ${t.ticker} ${t.asset_name} ${t.operation_type} ${t.price_per_share} ${t.quantity} ${t.total_value}`.toLowerCase();
            return fullText.includes(currentFiltertestoInvestimenti);
        });
    }
    if (currentFilterStrumentoInv && currentFilterStrumentoInv.length > 0) {
        filtrate = filtrate.filter(t => currentFilterStrumentoInv.includes(t.ticker ? t.ticker.toUpperCase() : ''));
    }
    if (currentFilterTipoAssetInv && currentFilterTipoAssetInv.length > 0) {
        filtrate = filtrate.filter(t => currentFilterTipoAssetInv.includes(t.asset_type));
    }
    if (currentFilterTipoOpInv && currentFilterTipoOpInv.length > 0) {
        filtrate = filtrate.filter(t => currentFilterTipoOpInv.includes(t.operation_type));
    }
    
    // Popola pill filters con i valori univoci presenti nel dataset
    const strumentiUnici = [...new Set(transazioniValideInvestimenti.map(t => t.ticker ? t.ticker.toUpperCase() : '').filter(Boolean))].sort();
    const tipiAssetUnici = [...new Set(transazioniValideInvestimenti.map(t => t.asset_type).filter(Boolean))].sort();
    const tipiOpUnici = [...new Set(transazioniValideInvestimenti.map(t => t.operation_type).filter(Boolean))].sort();
    popolaFiltroPillsInv('strumento', strumentiUnici);
    popolaFiltroPillsInv('tipoAsset', tipiAssetUnici);
    popolaFiltroPillsInv('tipoOp', tipiOpUnici);

    // Ordina sempre dalla più recente alla meno recente (opzionale ma utile)
    filtrate.sort((a, b) => new Date(b.date) - new Date(a.date));

    let totalePagine = Math.ceil(filtrate.length / itemsPerPageInvestimenti) || 1;
    if (currentPageInvestimenti < 1) currentPageInvestimenti = 1;
    if (currentPageInvestimenti > totalePagine) currentPageInvestimenti = totalePagine;

    let start = (currentPageInvestimenti - 1) * itemsPerPageInvestimenti;
    let end = start + itemsPerPageInvestimenti;
    let paginated = filtrate.slice(start, end);

    let isIt = document.documentElement.lang === 'it';
    let htmlRighe = "";
    paginated.forEach(transazione => {
        let tipoOp = transazione.operation_type;
        if (!isIt) {
            if (tipoOp === 'Buy' || tipoOp === 'Acquisto') tipoOp = 'Purchase';
            else if (tipoOp === 'Sell' || tipoOp === 'Vendita') tipoOp = 'Sale';
            else if (tipoOp === 'Dividend' || tipoOp === 'Dividendo') tipoOp = 'Div.';
        }

        let selectTipoAsset = `
                    <select onchange="aggiornaTipoAsset('${transazione.asset_name}', this.value)" style="border: 1px solid #ced4da; border-radius: 4px; padding: 4px; font-size: 0.9em; cursor: pointer;">
                        <option value="ETF" ${transazione.asset_type === 'ETF' ? 'selected' : ''}>ETF</option>
                        <option value="Single Stocks" ${transazione.asset_type === 'Single Stocks' || transazione.asset_type === 'Azioni singole' ? 'selected' : ''}>${isIt ? 'Azioni singole' : 'Single Stocks'}</option>
                        <option value="Single Bonds" ${transazione.asset_type === 'Single Bonds' || transazione.asset_type === 'Obbligazioni Singole' ? 'selected' : ''}>${isIt ? 'Obbligazioni Singole' : 'Single Bonds'}</option>
                        <option value="Gold" ${transazione.asset_type === 'Gold' || transazione.asset_type === 'Oro' ? 'selected' : ''}>${isIt ? 'Oro' : 'Gold'}</option>
                        <option value="Bitcoin" ${transazione.asset_type === 'Bitcoin' ? 'selected' : ''}>Bitcoin</option>
                        <option value="Cash" ${transazione.asset_type === 'Cash' || transazione.asset_type === 'Liquidità' ? 'selected' : ''}>${isIt ? 'Liquidità' : 'Cash'}</option>
                    </select>
                `;
        htmlRighe += `
                    <tr>
                        <td style="white-space: nowrap; text-align: center;">
                            <button class="btn-elimina" style="color: #0d6efd; padding: 2px 4px; font-size: 1.1em;" onclick="modificaTransazioneInvestimenti(${transazione.id})" title="${isIt ? 'Modifica transazione' : 'Edit transaction'}">✏️</button>
                            <button class="btn-elimina" style="padding: 2px 4px;" onclick="eliminaTransazione(${transazione.id})" title="${isIt ? 'Elimina transazione' : 'Delete transaction'}">×</button>
                        </td>
                        <td>${transazione.date}</td>
                        <td>
                            <strong>${transazione.ticker ? transazione.ticker.toUpperCase() : ''}</strong>
                            <div style="font-size: 0.8em; color: #6c757d;">${transazione.asset_name ? transazione.asset_name.toUpperCase() : ''}</div>
                        </td>
                        <td>${selectTipoAsset}</td>
                        <td>${tipoOp}</td>
                        <td>${transazione.price_per_share ? transazione.price_per_share.toFixed(3) : 0}</td>
                        <td>${transazione.fees ? transazione.fees.toFixed(2) : 0}</td>
                        <td>${transazione.quantity}</td>
                        <td>${transazione.total_value ? transazione.total_value.toFixed(2) : 0}</td>
                    </tr>
                `;
    });

    if (filtrate.length === 0) {
        htmlRighe = `<tr><td colspan="9" style="text-align: center; color: var(--text-muted); padding: 20px;">${window.Translations.noTransactionsFound || 'No transactions found.'}</td></tr>`;
    }
    document.getElementById("corpo-tabella").innerHTML = htmlRighe;

    let btnPrev = `<button onclick="cambiaPaginaInvestimenti(-1)" ${currentPageInvestimenti === 1 ? 'disabled' : ''} style="padding: 5px 10px; margin-right: 5px; cursor: ${currentPageInvestimenti === 1 ? 'not-allowed' : 'pointer'}; border: 1px solid #ced4da; background-color: #f8f9fa; border-radius: 4px;">&laquo; Precedente</button>`;
    let btnNext = `<button onclick="cambiaPaginaInvestimenti(1)" ${currentPageInvestimenti === totalePagine ? 'disabled' : ''} style="padding: 5px 10px; margin-left: 5px; cursor: ${currentPageInvestimenti === totalePagine ? 'not-allowed' : 'pointer'}; border: 1px solid #ced4da; background-color: #f8f9fa; border-radius: 4px;">Successivo &raquo;</button>`;
    let pagHtml = `<div style="text-align: center; margin-top: 15px; display: flex; justify-content: center; align-items: center; color: #495057;">${btnPrev} <span style="margin: 0 15px;">Pagina ${currentPageInvestimenti} di ${totalePagine} (Totale transazioni: ${filtrate.length})</span> ${btnNext}</div>`;

    let container = document.getElementById("paginazione-investimenti-container");
    if (container) {
        container.innerHTML = pagHtml;
    }
}

// --- LOGICA BOLLETTE, ENERGIA & FOTOVOLTAICO ---
let bolletteGlobal = [];
let bolletteConfigGlobal = {
    water_unit: 'm³',
    electricity_unit: 'kWh',
    gas_unit: 'Smc',
    show_electricity: 1,
    show_gas: 1,
    show_water: 1,
    show_waste: 1,
    show_conto_energia: 1,
    show_scambio_posto: 1,
    show_rid: 1
};

function applicaVisibilitaCategorieBollette() {
    const showWater = bolletteConfigGlobal.show_water !== 0 && bolletteConfigGlobal.show_water !== false;
    const showElectricity = bolletteConfigGlobal.show_electricity !== 0 && bolletteConfigGlobal.show_electricity !== false;
    const showGas = bolletteConfigGlobal.show_gas !== 0 && bolletteConfigGlobal.show_gas !== false;
    const showWaste = bolletteConfigGlobal.show_waste !== 0 && bolletteConfigGlobal.show_waste !== false;

    // KPI cards
    const cardWater = document.getElementById('kpi-card-water');
    if (cardWater) cardWater.style.display = showWater ? '' : 'none';
    const cardElec = document.getElementById('kpi-card-electricity');
    if (cardElec) cardElec.style.display = showElectricity ? '' : 'none';
    const cardGas = document.getElementById('kpi-card-gas');
    if (cardGas) cardGas.style.display = showGas ? '' : 'none';
    const cardWaste = document.getElementById('kpi-card-waste');
    if (cardWaste) cardWaste.style.display = showWaste ? '' : 'none';

    // Table header columns
    const thWater = document.getElementById('th-bollette-water');
    if (thWater) thWater.style.display = showWater ? '' : 'none';
    const thElec = document.getElementById('th-bollette-electricity');
    if (thElec) thElec.style.display = showElectricity ? '' : 'none';
    const thGas = document.getElementById('th-bollette-gas');
    if (thGas) thGas.style.display = showGas ? '' : 'none';
    const thWaste = document.getElementById('th-bollette-waste');
    if (thWaste) thWaste.style.display = showWaste ? '' : 'none';

    // Modal bolletta input sections
    const secWater = document.getElementById('sec-bolletta-water');
    if (secWater) secWater.style.display = showWater ? '' : 'none';
    const secElec = document.getElementById('sec-bolletta-electricity');
    if (secElec) secElec.style.display = showElectricity ? '' : 'none';
    const secGas = document.getElementById('sec-bolletta-gas');
    if (secGas) secGas.style.display = showGas ? '' : 'none';
    const secWaste = document.getElementById('sec-bolletta-waste');
    if (secWaste) secWaste.style.display = showWaste ? '' : 'none';

    // Fotovoltaico / GSE Incentives Visibility
    const showCE = bolletteConfigGlobal.show_conto_energia !== 0 && bolletteConfigGlobal.show_conto_energia !== false;
    const showSSP = bolletteConfigGlobal.show_scambio_posto !== 0 && bolletteConfigGlobal.show_scambio_posto !== false;
    const showRID = bolletteConfigGlobal.show_rid !== 0 && bolletteConfigGlobal.show_rid !== false;

    // GSE Section - hide entirely if all 3 are disabled
    const secGSE = document.getElementById('sezione-gse-solar-incentives');
    if (secGSE) secGSE.style.display = (showCE || showSSP || showRID) ? '' : 'none';

    // GSE KPI Mini Cards
    const cardCE = document.getElementById('kpi-card-ce');
    if (cardCE) cardCE.style.display = showCE ? '' : 'none';
    const cardSSP = document.getElementById('kpi-card-ssp');
    if (cardSSP) cardSSP.style.display = showSSP ? '' : 'none';
    const cardRID = document.getElementById('kpi-card-rid');
    if (cardRID) cardRID.style.display = showRID ? '' : 'none';

    // GSE Filter Buttons
    const btnCE = document.getElementById('btn-incentives-filter-ce');
    if (btnCE) btnCE.style.display = showCE ? '' : 'none';
    const btnSSP = document.getElementById('btn-incentives-filter-ssp');
    if (btnSSP) btnSSP.style.display = showSSP ? '' : 'none';
    const btnRID = document.getElementById('btn-incentives-filter-rid');
    if (btnRID) btnRID.style.display = showRID ? '' : 'none';

    // Solar incentive modal dropdown options
    const optCE = document.querySelector('#solar-incentive-type option[value="conto_energia"]');
    if (optCE) optCE.hidden = !showCE;
    const optSSP = document.querySelector('#solar-incentive-type option[value="scambio_posto"]');
    if (optSSP) optSSP.hidden = !showSSP;
    const optRID = document.querySelector('#solar-incentive-type option[value="rid"]');
    if (optRID) optRID.hidden = !showRID;
}

function toggleUnitGroupVisibility() {
    const showWater = document.getElementById('setting-show-water')?.checked ?? true;
    const showElec = document.getElementById('setting-show-electricity')?.checked ?? true;
    const showGas = document.getElementById('setting-show-gas')?.checked ?? true;

    const grpWater = document.getElementById('setting-group-water');
    const inputWater = document.getElementById('setting-water-unit');
    if (grpWater) {
        grpWater.style.display = showWater ? '' : 'none';
        if (inputWater) inputWater.required = showWater;
    }

    const grpElec = document.getElementById('setting-group-electricity');
    const inputElec = document.getElementById('setting-electricity-unit');
    if (grpElec) {
        grpElec.style.display = showElec ? '' : 'none';
        if (inputElec) inputElec.required = showElec;
    }

    const grpGas = document.getElementById('setting-group-gas');
    const inputGas = document.getElementById('setting-gas-unit');
    if (grpGas) {
        grpGas.style.display = showGas ? '' : 'none';
        if (inputGas) inputGas.required = showGas;
    }
}
let bolletteAppliancesGlobal = [];
let bolletteSolarIncentivesGlobal = [];
let activeSolarIncentivesFilter = 'all'; // 'all', 'conto_energia', 'scambio_posto', 'rid'
let graficoBolletteObj = null;
let activeVisualizzazioneBollette = 'price';
let activeBolletteAppliancePeriodKey = null; // "YYYY_M"
let _applianceOpenedFromBillModal = false;

// Period Filter State (Bollette)
let bollettePeriodFilter = 'all-time';
let bolletteCustomDateFrom = '';
let bolletteCustomDateTo = '';

function getFilteredBollette() {
    if (!bolletteGlobal || bolletteGlobal.length === 0) return [];
    if (bollettePeriodFilter === 'all-time') {
        return bolletteGlobal;
    }

    const today = new Date();
    const y = today.getFullYear();
    const m = today.getMonth(); // 0-11

    return bolletteGlobal.filter(b => {
        const bKey = `${b.year}-${String(b.month).padStart(2, '0')}`;
        const bDate = new Date(b.year, b.month - 1, 15);

        switch (bollettePeriodFilter) {
            case 'current-month': {
                return b.year === y && b.month === (m + 1);
            }
            case 'previous-month': {
                const prevM = m === 0 ? 12 : m;
                const prevY = m === 0 ? y - 1 : y;
                return b.year === prevY && b.month === prevM;
            }
            case 'last-month': {
                if (bolletteGlobal.length === 0) return false;
                const sorted = [...bolletteGlobal].sort((a, b) => (b.year * 12 + b.month) - (a.year * 12 + a.month));
                const latest = sorted[0];
                return b.year === latest.year && b.month === latest.month;
            }
            case 'last-3-months': {
                const cutoff = new Date(y, m - 3, 1);
                return bDate >= cutoff;
            }
            case 'last-6-months': {
                const cutoff = new Date(y, m - 6, 1);
                return bDate >= cutoff;
            }
            case 'last-year': {
                const cutoff = new Date(y - 1, m, 1);
                return bDate >= cutoff;
            }
            case 'custom': {
                if (!bolletteCustomDateFrom && !bolletteCustomDateTo) return true;
                if (bolletteCustomDateFrom && bKey < bolletteCustomDateFrom) return false;
                if (bolletteCustomDateTo && bKey > bolletteCustomDateTo) return false;
                return true;
            }
            default:
                return true;
        }
    });
}

function initBollettePeriodFilterListeners() {
    const sel = document.getElementById('bollette-period-filter-select');
    const customDiv = document.getElementById('bollette-custom-date-inputs');
    const fromInput = document.getElementById('bollette-filter-date-from');
    const toInput = document.getElementById('bollette-filter-date-to');

    if (sel && !sel._hasListener) {
        sel._hasListener = true;
        sel.value = bollettePeriodFilter;
        sel.onchange = () => {
            bollettePeriodFilter = sel.value;
            if (customDiv) {
                customDiv.style.display = bollettePeriodFilter === 'custom' ? 'flex' : 'none';
            }
            aggiornaTuttoTabBollette();
        };
    }

    if (fromInput && !fromInput._hasListener) {
        fromInput._hasListener = true;
        fromInput.onchange = () => {
            bolletteCustomDateFrom = fromInput.value;
            aggiornaTuttoTabBollette();
        };
    }

    if (toInput && !toInput._hasListener) {
        toInput._hasListener = true;
        toInput.onchange = () => {
            bolletteCustomDateTo = toInput.value;
            aggiornaTuttoTabBollette();
        };
    }
}

function aggiornaTuttoTabBollette() {
    applicaVisibilitaCategorieBollette();
    const filteredBills = getFilteredBollette();
    aggiornaKPIBollette(filteredBills);
    aggiornaBilancioEnergetico(filteredBills);
    disegnaGraficoBollette(filteredBills);
    popolaTabellaBollette(filteredBills);
    popolaSelectMeseElettrodomestici(filteredBills);
    popolaSezioneElettrodomestici();
    aggiornaSezioneSolarIncentives();
    window.inizializzaSimulatoreRid();
}

function cambiaVisualizzazioneBollette(tipo) {
    activeVisualizzazioneBollette = tipo;
    ['price', 'consumption', 'energy', 'appliances'].forEach(t => {
        const btn = document.getElementById(`btn-bollette-view-${t}`);
        if (btn) btn.classList.toggle('active', t === tipo);
    });
    disegnaGraficoBollette();
}

async function caricaDatiBollette() {
    if (!activeBillsId) return;
    try {
        // Carica impostazioni unità e visibilità
        let resConfig = await fetch(`/api/bills/config?bills_id=${activeBillsId}`);
        if (resConfig.ok) {
            bolletteConfigGlobal = await resConfig.json();
        }
        applicaVisibilitaCategorieBollette();
        
        // Aggiorna le etichette nei modal e form
        document.querySelectorAll('.unit-water-lbl').forEach(el => el.innerText = bolletteConfigGlobal.water_unit || 'm³');
        document.querySelectorAll('.unit-electricity-lbl').forEach(el => el.innerText = bolletteConfigGlobal.electricity_unit || 'kWh');
        document.querySelectorAll('.unit-gas-lbl').forEach(el => el.innerText = bolletteConfigGlobal.gas_unit || 'Smc');
        
        // Carica la lista degli elettrodomestici registrati
        let resApps = await fetch(`/api/bills/appliances?bills_id=${activeBillsId}`);
        if (resApps.ok) {
            bolletteAppliancesGlobal = await resApps.json();
        } else {
            bolletteAppliancesGlobal = [];
        }

        // Carica i pagamenti ed incentivi GSE (Conto Energia e SSP)
        let resIncentives = await fetch(`/api/bills/solar_incentives?bills_id=${activeBillsId}`);
        if (resIncentives.ok) {
            let dataInc = await resIncentives.json();
            bolletteSolarIncentivesGlobal = dataInc.items || [];
        } else {
            bolletteSolarIncentivesGlobal = [];
        }

        // Carica i dati delle bollette
        let resBills = await fetch(`/api/bills?bills_id=${activeBillsId}`);
        if (resBills.ok) {
            bolletteGlobal = await resBills.json();
            initBollettePeriodFilterListeners();
            aggiornaTuttoTabBollette();
        }
    } catch (error) {
        console.error("Errore nel caricamento bollette:", error);
    }
}

function aggiornaKPIBollette(bills = null) {
    const kpiAcquaCosto = document.getElementById('kpi-acqua-costo');
    const kpiAcquaConsumo = document.getElementById('kpi-acqua-consumo');
    const kpiLuceCosto = document.getElementById('kpi-luce-costo');
    const kpiLuceConsumo = document.getElementById('kpi-luce-consumo');
    const kpiGasCosto = document.getElementById('kpi-gas-costo');
    const kpiGasConsumo = document.getElementById('kpi-gas-consumo');
    const kpiWasteCosto = document.getElementById('kpi-waste-costo');
    const kpiWasteDesc = document.getElementById('kpi-waste-desc');
    const kpiFvProduzione = document.getElementById('kpi-fv-produzione');
    const kpiFvImmissione = document.getElementById('kpi-fv-immissione');
    const kpiAutoconsumo = document.getElementById('kpi-autoconsumo');
    const kpiAutoconsumoPerc = document.getElementById('kpi-autoconsumo-perc');
    
    if (!kpiAcquaCosto) return;
    
    const targetBills = bills !== null ? bills : getFilteredBollette();

    if (targetBills && targetBills.length > 0) {
        const meseNomi = ["Gen", "Feb", "Mar", "Apr", "Mag", "Giu", "Lug", "Ago", "Set", "Ott", "Nov", "Dic"];
        
        if (targetBills.length === 1) {
            const latest = targetBills[0];
            const dataStr = `${meseNomi[latest.month - 1]} ${latest.year}`;
            
            kpiAcquaCosto.innerText = formatEuro(latest.water_price);
            kpiAcquaConsumo.innerText = `${(latest.water_consumption || 0).toFixed(1)} ${bolletteConfigGlobal.water_unit} (${dataStr})`;
            
            kpiLuceCosto.innerText = formatEuro(latest.electricity_price);
            kpiLuceConsumo.innerText = `${(latest.electricity_consumption || 0).toFixed(1)} ${bolletteConfigGlobal.electricity_unit} (${dataStr})`;
            
            kpiGasCosto.innerText = formatEuro(latest.gas_price);
            kpiGasConsumo.innerText = `${(latest.gas_consumption || 0).toFixed(1)} ${bolletteConfigGlobal.gas_unit} (${dataStr})`;

            if (kpiWasteCosto) {
                kpiWasteCosto.innerText = formatEuro(latest.waste_price || 0);
                kpiWasteDesc.innerText = `Solo costo (${dataStr})`;
            }

            const fvProd = latest.solar_production || 0;
            const gridFeed = latest.grid_feed_in || 0;
            const gridWithdraw = latest.electricity_consumption || 0;
            const selfCons = Math.max(0, fvProd - gridFeed);
            const summedAppliances = (latest.appliances || [])
                .filter(a => a.sum_to_total)
                .reduce((acc, curr) => acc + (curr.consumption || 0), 0);
            const totalHome = gridWithdraw + selfCons + summedAppliances;

            if (kpiFvProduzione) {
                kpiFvProduzione.innerText = `${fvProd.toFixed(1)} kWh`;
                kpiFvImmissione.innerText = `Immessi: ${gridFeed.toFixed(1)} kWh (${dataStr})`;
            }
            if (kpiAutoconsumo) {
                const autonomy = totalHome > 0 ? ((selfCons / totalHome) * 100).toFixed(0) : 0;
                kpiAutoconsumo.innerText = `${selfCons.toFixed(1)} kWh`;
                kpiAutoconsumoPerc.innerText = `${autonomy}% copertura solare (${dataStr})`;
            }
        } else {
            // Aggregazione su più mesi
            const totAcquaCosto = targetBills.reduce((acc, b) => acc + (b.water_price || 0), 0);
            const totAcquaConsumo = targetBills.reduce((acc, b) => acc + (b.water_consumption || 0), 0);
            const totLuceCosto = targetBills.reduce((acc, b) => acc + (b.electricity_price || 0), 0);
            const totLuceConsumo = targetBills.reduce((acc, b) => acc + (b.electricity_consumption || 0), 0);
            const totGasCosto = targetBills.reduce((acc, b) => acc + (b.gas_price || 0), 0);
            const totGasConsumo = targetBills.reduce((acc, b) => acc + (b.gas_consumption || 0), 0);
            const totWasteCosto = targetBills.reduce((acc, b) => acc + (b.waste_price || 0), 0);

            const totFvProd = targetBills.reduce((acc, b) => acc + (b.solar_production || 0), 0);
            const totGridFeed = targetBills.reduce((acc, b) => acc + (b.grid_feed_in || 0), 0);
            const totSelfCons = targetBills.reduce((acc, b) => acc + Math.max(0, (b.solar_production || 0) - (b.grid_feed_in || 0)), 0);
            const totSummedApps = targetBills.reduce((acc, b) => acc + (b.appliances || []).filter(a => a.sum_to_total).reduce((s, a) => s + (a.consumption || 0), 0), 0);
            const totHome = totLuceConsumo + totSelfCons + totSummedApps;
            const autonomy = totHome > 0 ? ((totSelfCons / totHome) * 100).toFixed(0) : 0;
            const countStr = `Tot. ${targetBills.length} mesi`;

            kpiAcquaCosto.innerText = formatEuro(totAcquaCosto);
            kpiAcquaConsumo.innerText = `${totAcquaConsumo.toFixed(1)} ${bolletteConfigGlobal.water_unit} (${countStr})`;

            kpiLuceCosto.innerText = formatEuro(totLuceCosto);
            kpiLuceConsumo.innerText = `${totLuceConsumo.toFixed(1)} ${bolletteConfigGlobal.electricity_unit} (${countStr})`;

            kpiGasCosto.innerText = formatEuro(totGasCosto);
            kpiGasConsumo.innerText = `${totGasConsumo.toFixed(1)} ${bolletteConfigGlobal.gas_unit} (${countStr})`;

            if (kpiWasteCosto) {
                kpiWasteCosto.innerText = formatEuro(totWasteCosto);
                kpiWasteDesc.innerText = `Solo costo (${countStr})`;
            }

            if (kpiFvProduzione) {
                kpiFvProduzione.innerText = `${totFvProd.toFixed(1)} kWh`;
                kpiFvImmissione.innerText = `Imm: ${totGridFeed.toFixed(1)} kWh (${countStr})`;
            }
            if (kpiAutoconsumo) {
                kpiAutoconsumo.innerText = `${totSelfCons.toFixed(1)} kWh`;
                kpiAutoconsumoPerc.innerText = `${autonomy}% copertura solare (${countStr})`;
            }
        }
    } else {
        kpiAcquaCosto.innerText = "-";
        kpiAcquaConsumo.innerText = "-";
        kpiLuceCosto.innerText = "-";
        kpiLuceConsumo.innerText = "-";
        kpiGasCosto.innerText = "-";
        kpiGasConsumo.innerText = "-";
        if (kpiWasteCosto) {
            kpiWasteCosto.innerText = "-";
            kpiWasteDesc.innerText = "-";
        }
        if (kpiFvProduzione) kpiFvProduzione.innerText = "-";
        if (kpiFvImmissione) kpiFvImmissione.innerText = "-";
        if (kpiAutoconsumo) kpiAutoconsumo.innerText = "-";
        if (kpiAutoconsumoPerc) kpiAutoconsumoPerc.innerText = "-";
    }
}

function aggiornaBilancioEnergetico(bills = null) {
    const card = document.getElementById('card-bilancio-energetico');
    if (!card) return;
    
    const targetBills = bills !== null ? bills : getFilteredBollette();

    if (!targetBills || targetBills.length === 0) {
        card.style.display = 'none';
        return;
    }
    card.style.display = 'block';

    const meseNomi = ["Gennaio", "Febbraio", "Marzo", "Aprile", "Maggio", "Giugno", "Luglio", "Agosto", "Settembre", "Ottobre", "Novembre", "Dicembre"];
    const billsSorted = [...targetBills].sort((a, b) => (a.year * 12 + a.month) - (b.year * 12 + b.month));
    
    let dataStr = '';
    if (billsSorted.length === 1) {
        dataStr = `${meseNomi[billsSorted[0].month - 1]} ${billsSorted[0].year}`;
    } else {
        const first = billsSorted[0];
        const last = billsSorted[billsSorted.length - 1];
        dataStr = `${meseNomi[first.month - 1]} ${first.year} - ${meseNomi[last.month - 1]} ${last.year} (${billsSorted.length} mesi)`;
    }
    
    const fvProd = billsSorted.reduce((acc, b) => acc + (b.solar_production || 0), 0);
    const gridFeed = billsSorted.reduce((acc, b) => acc + (b.grid_feed_in || 0), 0);
    const gridWithdraw = billsSorted.reduce((acc, b) => acc + (b.electricity_consumption || 0), 0);
    const selfCons = billsSorted.reduce((acc, b) => acc + Math.max(0, (b.solar_production || 0) - (b.grid_feed_in || 0)), 0);
    const summedAppliances = billsSorted.reduce((acc, b) => acc + (b.appliances || []).filter(a => a.sum_to_total).reduce((s, a) => s + (a.consumption || 0), 0), 0);
    const totalHome = gridWithdraw + selfCons + summedAppliances;

    const selfConsPctOfSolar = fvProd > 0 ? Math.min(100, Math.round((selfCons / fvProd) * 100)) : 0;
    const autonomyPct = totalHome > 0 ? Math.min(100, Math.round((selfCons / totalHome) * 100)) : 0;

    const refLabel = document.getElementById('bilancio-mese-riferimento');
    if (refLabel) refLabel.innerText = dataStr;

    const badgesContainer = document.getElementById('bilancio-badges-container');
    if (badgesContainer) {
        badgesContainer.innerHTML = `
            <span style="background: #e0f2fe; color: #0369a1; padding: 4px 10px; border-radius: 20px; font-size: 0.8em; font-weight: 600;">
                🔄 Autoconsumo FV: ${selfConsPctOfSolar}%
            </span>
            <span style="background: ${autonomyPct >= 50 ? '#dcfce7' : '#fef3c7'}; color: ${autonomyPct >= 50 ? '#15803d' : '#b45309'}; padding: 4px 10px; border-radius: 20px; font-size: 0.8em; font-weight: 600;">
                ☀️ Autosufficienza Casa: ${autonomyPct}%
            </span>
        `;
    }

    const elFvProd = document.getElementById('flow-fv-prod');
    const elGridFeed = document.getElementById('flow-grid-feed');
    const elSelfCons = document.getElementById('flow-self-cons');
    const elGridWithdraw = document.getElementById('flow-grid-withdraw');
    const elHomeTotal = document.getElementById('flow-home-total');

    if (elFvProd) elFvProd.innerText = `${fvProd.toFixed(1)} kWh`;
    if (elGridFeed) elGridFeed.innerText = `${gridFeed.toFixed(1)} kWh`;
    if (elSelfCons) elSelfCons.innerText = `${selfCons.toFixed(1)} kWh`;
    if (elGridWithdraw) elGridWithdraw.innerText = `${gridWithdraw.toFixed(1)} kWh`;
    if (elHomeTotal) elHomeTotal.innerText = `${totalHome.toFixed(1)} kWh`;

    const txtAutonomy = document.getElementById('flow-bar-autonomy-txt');
    if (txtAutonomy) {
        txtAutonomy.innerText = `${autonomyPct}% ${window.Translations?.solarAutonomy || 'Autosufficienza Solare'}`;
    }

    const barSolar = document.getElementById('flow-bar-solar');
    const barGrid = document.getElementById('flow-bar-grid');
    if (barSolar && barGrid) {
        barSolar.style.width = `${autonomyPct}%`;
        barGrid.style.width = `${100 - autonomyPct}%`;
    }
}

function disegnaGraficoBollette(bills = null) {
    const canvas = document.getElementById('graficoBollette');
    if (!canvas) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;
    
    if (graficoBolletteObj) {
        graficoBolletteObj.destroy();
        graficoBolletteObj = null;
    }
    
    const targetBills = bills !== null ? bills : getFilteredBollette();

    // Ordine cronologico crescente (da più vecchio a più recente) per il grafico
    const billsSorted = [...targetBills].sort((a, b) => (a.year * 12 + a.month) - (b.year * 12 + b.month));
    
    const labels = [];
    const lang = document.documentElement.lang || 'en';
    const meseNomi = lang.startsWith('it') 
        ? ["Gen", "Feb", "Mar", "Apr", "Mag", "Giu", "Lug", "Ago", "Set", "Ott", "Nov", "Dic"]
        : ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    
    billsSorted.forEach(b => {
        labels.push(`${meseNomi[b.month - 1]} ${b.year}`);
    });

    let datasets = [];
    let chartType = 'bar';
    let isPrice = activeVisualizzazioneBollette === 'price';
    let isStacked = false;

    if (activeVisualizzazioneBollette === 'price') {
        const labelWater = window.Translations?.water || 'Acqua';
        const labelElectricity = window.Translations?.electricity || 'Luce (Rete)';
        const labelGas = window.Translations?.gas || 'Gas';
        const labelWaste = window.Translations?.waste || 'Spazzatura / TARI';

        const showWater = bolletteConfigGlobal.show_water !== 0 && bolletteConfigGlobal.show_water !== false;
        const showElectricity = bolletteConfigGlobal.show_electricity !== 0 && bolletteConfigGlobal.show_electricity !== false;
        const showGas = bolletteConfigGlobal.show_gas !== 0 && bolletteConfigGlobal.show_gas !== false;
        const showWaste = bolletteConfigGlobal.show_waste !== 0 && bolletteConfigGlobal.show_waste !== false;

        datasets = [];
        if (showWater) {
            datasets.push({
                label: `${labelWater} (€)`,
                data: billsSorted.map(b => b.water_price || 0),
                backgroundColor: 'rgba(14, 165, 233, 0.7)',
                borderColor: 'rgb(14, 165, 233)',
                borderWidth: 1,
                borderRadius: 4
            });
        }
        if (showElectricity) {
            datasets.push({
                label: `${labelElectricity} (€)`,
                data: billsSorted.map(b => b.electricity_price || 0),
                backgroundColor: 'rgba(245, 158, 11, 0.7)',
                borderColor: 'rgb(245, 158, 11)',
                borderWidth: 1,
                borderRadius: 4
            });
        }
        if (showGas) {
            datasets.push({
                label: `${labelGas} (€)`,
                data: billsSorted.map(b => b.gas_price || 0),
                backgroundColor: 'rgba(168, 85, 247, 0.7)',
                borderColor: 'rgb(168, 85, 247)',
                borderWidth: 1,
                borderRadius: 4
            });
        }
        if (showWaste) {
            datasets.push({
                label: `${labelWaste} (€)`,
                data: billsSorted.map(b => b.waste_price || 0),
                backgroundColor: 'rgba(100, 116, 139, 0.7)',
                borderColor: 'rgb(100, 116, 139)',
                borderWidth: 1,
                borderRadius: 4
            });
        }
    } else if (activeVisualizzazioneBollette === 'consumption') {
        const labelWater = window.Translations?.water || 'Acqua';
        const labelElectricity = window.Translations?.electricity || 'Prelievo Luce';
        const labelGas = window.Translations?.gas || 'Gas';

        const showWater = bolletteConfigGlobal.show_water !== 0 && bolletteConfigGlobal.show_water !== false;
        const showElectricity = bolletteConfigGlobal.show_electricity !== 0 && bolletteConfigGlobal.show_electricity !== false;
        const showGas = bolletteConfigGlobal.show_gas !== 0 && bolletteConfigGlobal.show_gas !== false;

        datasets = [];
        if (showWater) {
            datasets.push({
                label: `${labelWater} (${bolletteConfigGlobal.water_unit})`,
                data: billsSorted.map(b => b.water_consumption || 0),
                backgroundColor: 'rgba(14, 165, 233, 0.7)',
                borderColor: 'rgb(14, 165, 233)',
                borderWidth: 1,
                borderRadius: 4
            });
        }
        if (showElectricity) {
            datasets.push({
                label: `${labelElectricity} (${bolletteConfigGlobal.electricity_unit})`,
                data: billsSorted.map(b => b.electricity_consumption || 0),
                backgroundColor: 'rgba(245, 158, 11, 0.7)',
                borderColor: 'rgb(245, 158, 11)',
                borderWidth: 1,
                borderRadius: 4
            });
        }
        if (showGas) {
            datasets.push({
                label: `${labelGas} (${bolletteConfigGlobal.gas_unit})`,
                data: billsSorted.map(b => b.gas_consumption || 0),
                backgroundColor: 'rgba(168, 85, 247, 0.7)',
                borderColor: 'rgb(168, 85, 247)',
                borderWidth: 1,
                borderRadius: 4
            });
        }
    } else if (activeVisualizzazioneBollette === 'energy') {
        // Bilancio energetico & FV
        datasets = [
            {
                label: '☀️ Produzione FV (kWh)',
                data: billsSorted.map(b => b.solar_production || 0),
                backgroundColor: 'rgba(16, 185, 129, 0.75)',
                borderColor: 'rgb(16, 185, 129)',
                borderWidth: 1,
                borderRadius: 4
            },
            {
                label: '🔄 Autoconsumo FV (kWh)',
                data: billsSorted.map(b => Math.max(0, (b.solar_production || 0) - (b.grid_feed_in || 0))),
                backgroundColor: 'rgba(6, 182, 212, 0.75)',
                borderColor: 'rgb(6, 182, 212)',
                borderWidth: 1,
                borderRadius: 4
            },
            {
                label: '📤 Immissione in Rete (kWh)',
                data: billsSorted.map(b => b.grid_feed_in || 0),
                backgroundColor: 'rgba(234, 179, 8, 0.75)',
                borderColor: 'rgb(234, 179, 8)',
                borderWidth: 1,
                borderRadius: 4
            },
            {
                label: '⚡ Prelievo da Rete (kWh)',
                data: billsSorted.map(b => b.electricity_consumption || 0),
                backgroundColor: 'rgba(245, 158, 11, 0.75)',
                borderColor: 'rgb(245, 158, 11)',
                borderWidth: 1,
                borderRadius: 4
            },
            {
                label: '🏠 Consumo Totale Casa (kWh)',
                data: billsSorted.map(b => {
                    const selfC = Math.max(0, (b.solar_production || 0) - (b.grid_feed_in || 0));
                    const sumApp = (b.appliances || []).filter(a => a.sum_to_total).reduce((acc, curr) => acc + (curr.consumption || 0), 0);
                    return (b.electricity_consumption || 0) + selfC + sumApp;
                }),
                backgroundColor: 'rgba(139, 92, 246, 0.75)',
                borderColor: 'rgb(139, 92, 246)',
                borderWidth: 1,
                borderRadius: 4
            }
        ];
    } else if (activeVisualizzazioneBollette === 'appliances') {
        isStacked = true;
        const colorPalette = [
            'rgba(239, 68, 68, 0.8)', 'rgba(59, 130, 246, 0.8)', 'rgba(16, 185, 129, 0.8)',
            'rgba(245, 158, 11, 0.8)', 'rgba(139, 92, 246, 0.8)', 'rgba(236, 72, 153, 0.8)',
            'rgba(20, 184, 166, 0.8)', 'rgba(99, 102, 241, 0.8)', 'rgba(249, 115, 22, 0.8)',
            'rgba(14, 165, 233, 0.8)', 'rgba(100, 116, 139, 0.8)'
        ];

        if (bolletteAppliancesGlobal.length === 0) {
            datasets = [{
                label: 'Nessun elettrodomestico registrato',
                data: billsSorted.map(() => 0),
                backgroundColor: 'rgba(203, 213, 225, 0.5)'
            }];
        } else {
            datasets = bolletteAppliancesGlobal.map((app, idx) => {
                const color = colorPalette[idx % colorPalette.length];
                const appData = billsSorted.map(b => {
                    const match = (b.appliances || []).find(a => a.appliance_id === app.id);
                    return match ? match.consumption : 0;
                });
                return {
                    label: `${app.icon || '🔌'} ${app.name} (kWh)`,
                    data: appData,
                    backgroundColor: color,
                    borderColor: color.replace('0.8', '1'),
                    borderWidth: 1,
                    borderRadius: 4
                };
            });
        }
    }
    
    graficoBolletteObj = new Chart(ctx, {
        type: chartType,
        data: {
            labels: labels,
            datasets: datasets
        },
        options: {
            responsive: true,
            maintainAspectRatio: false,
            scales: {
                x: {
                    stacked: isStacked
                },
                y: {
                    stacked: isStacked,
                    beginAtZero: true,
                    ticks: {
                        callback: function(value) {
                            return isPrice ? formatEuro(value) : `${value} ${activeVisualizzazioneBollette === 'consumption' ? '' : 'kWh'}`;
                        }
                    }
                }
            },
            plugins: {
                legend: {
                    position: 'top',
                },
                tooltip: {
                    callbacks: {
                        label: function(context) {
                            let label = context.dataset.label || '';
                            if (label) label += ': ';
                            if (context.parsed.y !== null) {
                                label += isPrice ? formatEuro(context.parsed.y) : `${context.parsed.y} ${activeVisualizzazioneBollette === 'consumption' ? '' : 'kWh'}`;
                            }
                            return label;
                        }
                    }
                }
            }
        }
    });
}

function popolaTabellaBollette(bills = null) {
    const tbody = document.getElementById('lista-bollette-body');
    if (!tbody) return;
    tbody.innerHTML = '';
    
    const targetBills = bills !== null ? bills : getFilteredBollette();

    const showWater = bolletteConfigGlobal.show_water !== 0 && bolletteConfigGlobal.show_water !== false;
    const showElectricity = bolletteConfigGlobal.show_electricity !== 0 && bolletteConfigGlobal.show_electricity !== false;
    const showGas = bolletteConfigGlobal.show_gas !== 0 && bolletteConfigGlobal.show_gas !== false;
    const showWaste = bolletteConfigGlobal.show_waste !== 0 && bolletteConfigGlobal.show_waste !== false;

    const visibleCols = 1 // Month/Year
        + (showWater ? 1 : 0)
        + (showElectricity ? 1 : 0)
        + (showGas ? 1 : 0)
        + (showWaste ? 1 : 0)
        + 1 // Solar
        + 1 // Appliances
        + 1 // Total
        + 1; // Actions

    if (!targetBills || targetBills.length === 0) {
        tbody.innerHTML = `<tr><td colspan="${visibleCols}" style="text-align: center; color: #6c757d;">${window.Translations?.noBills || "Nessuna bolletta registrata per il periodo selezionato."}</td></tr>`;
        return;
    }
    
    const meseNomi = ["Gennaio", "Febbraio", "Marzo", "Aprile", "Maggio", "Giugno", "Luglio", "Agosto", "Settembre", "Ottobre", "Novembre", "Dicembre"];
    const billsSortedDesc = [...targetBills].sort((a, b) => (b.year * 12 + b.month) - (a.year * 12 + a.month));

    billsSortedDesc.forEach(b => {
        const dataStr = `${meseNomi[b.month - 1]} ${b.year}`;
        let totCosto = 0;
        if (showWater) totCosto += (b.water_price || 0);
        if (showElectricity) totCosto += (b.electricity_price || 0);
        if (showGas) totCosto += (b.gas_price || 0);
        if (showWaste) totCosto += (b.waste_price || 0);
        
        const fvProd = b.solar_production || 0;
        const gridFeed = b.grid_feed_in || 0;
        const selfCons = Math.max(0, fvProd - gridFeed);

        let solarHtml = '<span style="color: #94a3b8;">-</span>';
        if (fvProd > 0 || gridFeed > 0) {
            solarHtml = `
                <div style="font-weight: 600; color: #16a34a;">Prod: ${fvProd} kWh</div>
                <div style="font-size: 0.8em; color: #64748b;">Imm: ${gridFeed} kWh | Auto: ${selfCons.toFixed(1)} kWh</div>
            `;
        }

        let appliancesHtml = '<span style="color: #94a3b8;">-</span>';
        if (b.appliances && b.appliances.length > 0) {
            const totSummedKwh = b.appliances.filter(a => a.sum_to_total).reduce((acc, curr) => acc + (curr.consumption || 0), 0);
            const totAllKwh = b.appliances.reduce((acc, curr) => acc + (curr.consumption || 0), 0);
            const pills = b.appliances.map(a => `${a.icon || '🔌'} ${a.name}${a.sum_to_total ? ' (Σ)' : ''}: ${a.consumption} kWh`).join('\n');
            appliancesHtml = `
                <div style="font-weight: 600; color: #0284c7;" title="${pills}">
                    ${totSummedKwh.toFixed(1)} kWh <span style="font-size: 0.8em; font-weight: normal; color: #64748b;">(${b.appliances.length} disp.)</span>
                </div>
            `;
        }

        let rowHtml = `<td style="font-weight: 600;">${dataStr}</td>`;
        if (showWater) {
            rowHtml += `
                <td>
                    <div style="font-weight: bold; color: #2c3e50;">${formatEuro(b.water_price)}</div>
                    <div style="font-size: 0.8em; color: #6c757d;">${b.water_consumption || 0} ${bolletteConfigGlobal.water_unit}</div>
                </td>
            `;
        }
        if (showElectricity) {
            rowHtml += `
                <td>
                    <div style="font-weight: bold; color: #2c3e50;">${formatEuro(b.electricity_price)}</div>
                    <div style="font-size: 0.8em; color: #6c757d;">${b.electricity_consumption || 0} ${bolletteConfigGlobal.electricity_unit}</div>
                </td>
            `;
        }
        if (showGas) {
            rowHtml += `
                <td>
                    <div style="font-weight: bold; color: #2c3e50;">${formatEuro(b.gas_price)}</div>
                    <div style="font-size: 0.8em; color: #6c757d;">${b.gas_consumption || 0} ${bolletteConfigGlobal.gas_unit}</div>
                </td>
            `;
        }
        if (showWaste) {
            rowHtml += `
                <td>
                    <div style="font-weight: bold; color: #2c3e50;">${(b.waste_price || 0) > 0 ? formatEuro(b.waste_price) : '<span style="color: #94a3b8;">-</span>'}</div>
                </td>
            `;
        }
        rowHtml += `
            <td>${solarHtml}</td>
            <td>${appliancesHtml}</td>
            <td style="font-weight: bold; color: #2c3e50; font-size: 1.05em;">${formatEuro(totCosto)}</td>
            <td>
                <button onclick="modificaBolletta(${b.id})" class="btn-filter" style="padding: 4px 8px; font-size: 0.8em; background-color: #0d6efd; color: white; cursor: pointer;">✏️</button>
                <button onclick="eliminaBolletta(${b.id})" class="btn-filter" style="padding: 4px 8px; font-size: 0.8em; background-color: #dc3545; color: white; cursor: pointer;">🗑️</button>
            </td>
        `;

        const tr = document.createElement('tr');
        tr.innerHTML = rowHtml;
        tbody.appendChild(tr);
    });
}

function popolaSelectMeseElettrodomestici(bills = null) {
    const sel = document.getElementById('select-mese-elettrodomestici');
    if (!sel) return;
    sel.innerHTML = '';
    
    const targetBills = bills !== null ? bills : getFilteredBollette();

    if (!targetBills || targetBills.length === 0) {
        const cur = new Date();
        const opt = document.createElement('option');
        opt.value = `${cur.getFullYear()}_${cur.getMonth() + 1}`;
        opt.innerText = `${cur.getFullYear()} - ${cur.getMonth() + 1}`;
        sel.appendChild(opt);
        activeBolletteAppliancePeriodKey = opt.value;
        return;
    }

    const meseNomi = ["Gennaio", "Febbraio", "Marzo", "Aprile", "Maggio", "Giugno", "Luglio", "Agosto", "Settembre", "Ottobre", "Novembre", "Dicembre"];
    const billsSortedDesc = [...targetBills].sort((a, b) => (b.year * 12 + b.month) - (a.year * 12 + a.month));
    
    let keyFound = false;

    // Se ci sono più mesi nel periodo selezionato, aggiungi come prima opzione l'aggregato totale
    if (billsSortedDesc.length > 1) {
        const optAll = document.createElement('option');
        optAll.value = 'period_total';
        optAll.innerText = `📊 Totale Periodo (${billsSortedDesc.length} mesi)`;
        if (activeBolletteAppliancePeriodKey === 'period_total' || !activeBolletteAppliancePeriodKey) {
            optAll.selected = true;
            activeBolletteAppliancePeriodKey = 'period_total';
            keyFound = true;
        }
        sel.appendChild(optAll);
    }

    billsSortedDesc.forEach((b, idx) => {
        const opt = document.createElement('option');
        const k = `${b.year}_${b.month}`;
        opt.value = k;
        opt.innerText = `${meseNomi[b.month - 1]} ${b.year}`;
        if (activeBolletteAppliancePeriodKey === k) {
            opt.selected = true;
            keyFound = true;
        }
        sel.appendChild(opt);
    });

    if (!keyFound && sel.options.length > 0) {
        sel.options[0].selected = true;
        activeBolletteAppliancePeriodKey = sel.options[0].value;
    }
}

function cambiaMeseElettrodomestici() {
    const sel = document.getElementById('select-mese-elettrodomestici');
    if (sel) {
        activeBolletteAppliancePeriodKey = sel.value;
    }
    popolaSezioneElettrodomestici();
}

function popolaSezioneElettrodomestici() {
    const container = document.getElementById('lista-elettrodomestici-grid');
    const emptyState = document.getElementById('elettrodomestici-empty-state');
    const summaryBar = document.getElementById('elettrodomestici-summary-bar');
    if (!container) return;

    if (!bolletteAppliancesGlobal || bolletteAppliancesGlobal.length === 0) {
        container.innerHTML = '';
        if (emptyState) emptyState.style.display = 'block';
        if (summaryBar) summaryBar.style.display = 'none';
        return;
    }

    const targetBills = getFilteredBollette();
    if (!targetBills || targetBills.length === 0) {
        container.innerHTML = '<div style="grid-column: 1 / -1; text-align: center; color: #64748b; padding: 20px;">Nessun dato registrato per il periodo selezionato.</div>';
        if (emptyState) emptyState.style.display = 'none';
        if (summaryBar) summaryBar.style.display = 'none';
        return;
    }

    if (emptyState) emptyState.style.display = 'none';
    if (summaryBar) summaryBar.style.display = 'block';

    let gridWithdraw = 0;
    let fvProd = 0;
    let gridFeed = 0;
    let selfCons = 0;
    let unitPrice = 0.28;
    let totalSummedKwh = 0;
    let totalAllKwh = 0;
    let consumoLabel = 'Consumo Mese:';
    let rawList = [];

    const isPeriodTotal = (activeBolletteAppliancePeriodKey === 'period_total' || (targetBills.length > 1 && !activeBolletteAppliancePeriodKey));

    if (isPeriodTotal) {
        consumoLabel = `Consumo (${targetBills.length} mesi):`;
        gridWithdraw = targetBills.reduce((acc, b) => acc + (b.electricity_consumption || 0), 0);
        fvProd = targetBills.reduce((acc, b) => acc + (b.solar_production || 0), 0);
        gridFeed = targetBills.reduce((acc, b) => acc + (b.grid_feed_in || 0), 0);
        selfCons = targetBills.reduce((acc, b) => acc + Math.max(0, (b.solar_production || 0) - (b.grid_feed_in || 0)), 0);
        
        const totElecCost = targetBills.reduce((acc, b) => acc + (b.electricity_price || 0), 0);
        unitPrice = gridWithdraw > 0 ? (totElecCost / gridWithdraw) : 0.28;

        rawList = bolletteAppliancesGlobal.map(app => {
            const kwh = targetBills.reduce((acc, b) => {
                const match = (b.appliances || []).find(a => a.appliance_id === app.id);
                return acc + (match ? (match.consumption || 0) : 0);
            }, 0);
            totalAllKwh += kwh;
            if (app.sum_to_total) {
                totalSummedKwh += kwh;
            }
            return { app, kwh, isSummed: Boolean(app.sum_to_total) };
        });
    } else {
        let selYear = 0, selMonth = 0;
        if (activeBolletteAppliancePeriodKey) {
            const parts = activeBolletteAppliancePeriodKey.split('_');
            selYear = parseInt(parts[0]);
            selMonth = parseInt(parts[1]);
        }

        const currentBill = (bolletteGlobal || []).find(b => b.year === selYear && b.month === selMonth);
        gridWithdraw = currentBill ? (currentBill.electricity_consumption || 0) : 0;
        fvProd = currentBill ? (currentBill.solar_production || 0) : 0;
        gridFeed = currentBill ? (currentBill.grid_feed_in || 0) : 0;
        selfCons = Math.max(0, fvProd - gridFeed);
        unitPrice = (currentBill && currentBill.electricity_consumption > 0)
            ? (currentBill.electricity_price / currentBill.electricity_consumption)
            : 0.28;
        
        const currentAppliancesConsumptions = currentBill ? (currentBill.appliances || []) : [];
        consumoLabel = 'Consumo Mese:';

        rawList = bolletteAppliancesGlobal.map(app => {
            const match = currentAppliancesConsumptions.find(a => a.appliance_id === app.id);
            const kwh = match ? (match.consumption || 0) : 0;
            totalAllKwh += kwh;
            if (app.sum_to_total) {
                totalSummedKwh += kwh;
            }
            return { app, kwh, isSummed: Boolean(app.sum_to_total) };
        });
    }

    const homeTotalElec = gridWithdraw + selfCons + totalSummedKwh;

    const cardDataList = rawList.map(item => {
        const sharePct = homeTotalElec > 0 ? ((item.kwh / homeTotalElec) * 100).toFixed(1) : 0;
        const estCost = item.kwh * unitPrice;
        return { ...item, sharePct, estCost };
    });

    // Aggiorna la barra riassuntiva
    const txtTotalKwh = document.getElementById('txt-appliances-total-kwh');
    const txtSharePct = document.getElementById('txt-appliances-share-pct');
    const barBreakdown = document.getElementById('bar-appliances-breakdown');

    const totalSharePct = homeTotalElec > 0 ? Math.min(100, ((totalSummedKwh / homeTotalElec) * 100)).toFixed(0) : 0;
    if (txtTotalKwh) {
        let txt = `Totale Elettrodomestici Sommabili: ${totalSummedKwh.toFixed(1)} kWh`;
        if (totalAllKwh > totalSummedKwh) {
            txt += ` (Totale misurato: ${totalAllKwh.toFixed(1)} kWh)`;
        }
        txtTotalKwh.innerText = txt;
    }
    if (txtSharePct) txtSharePct.innerText = `${totalSharePct}% del fabbisogno casa (${homeTotalElec > 0 ? homeTotalElec.toFixed(1) : 0} kWh)`;

    if (barBreakdown) {
        barBreakdown.innerHTML = '';
        const colorPalette = ['#ef4444', '#3b82f6', '#10b981', '#f59e0b', '#8b5cf6', '#ec4899', '#14b8a6', '#6366f1'];
        cardDataList.forEach((item, idx) => {
            if (item.kwh > 0 && homeTotalElec > 0 && item.isSummed) {
                const wPct = (item.kwh / homeTotalElec) * 100;
                const seg = document.createElement('div');
                seg.style.width = `${wPct}%`;
                seg.style.backgroundColor = colorPalette[idx % colorPalette.length];
                seg.title = `${item.app.name} (Sommato): ${item.kwh.toFixed(1)} kWh (${item.sharePct}%)`;
                barBreakdown.appendChild(seg);
            }
        });
        const remainingKwh = Math.max(0, homeTotalElec - totalSummedKwh);
        if (remainingKwh > 0 && homeTotalElec > 0) {
            const remPct = (remainingKwh / homeTotalElec) * 100;
            const remSeg = document.createElement('div');
            remSeg.style.width = `${remPct}%`;
            remSeg.style.backgroundColor = '#cbd5e1';
            remSeg.title = `Altri consumi casa: ${remainingKwh.toFixed(1)} kWh (${remPct.toFixed(1)}%)`;
            barBreakdown.appendChild(remSeg);
        }
    }

    // Renderizza le card
    container.innerHTML = '';
    cardDataList.forEach(item => {
        const card = document.createElement('div');
        card.style.background = '#ffffff';
        card.style.border = '1px solid #e2e8f0';
        card.style.borderRadius = '10px';
        card.style.padding = '16px';
        card.style.boxShadow = '0 2px 4px rgba(0,0,0,0.03)';
        card.style.display = 'flex';
        card.style.flexDirection = 'column';
        card.style.justifyContent = 'space-between';

        card.innerHTML = `
            <div>
                <div style="display: flex; justify-content: space-between; align-items: flex-start; margin-bottom: 10px;">
                    <div style="display: flex; align-items: center; gap: 8px;">
                        <span style="font-size: 1.6em;">${item.app.icon || '🔌'}</span>
                        <div>
                            <div style="font-weight: bold; color: #1e293b; font-size: 0.95em;">${item.app.name}</div>
                            <div style="display: flex; align-items: center; gap: 6px; margin-top: 2px;">
                                <span style="font-size: 0.75em; color: #64748b; text-transform: capitalize;">${item.app.category || 'Dispositivo'}</span>
                                <span style="font-size: 0.7em; background: ${item.isSummed ? '#dcfce7' : '#f1f5f9'}; color: ${item.isSummed ? '#15803d' : '#64748b'}; padding: 1px 5px; border-radius: 10px; font-weight: 600;">
                                    ${item.isSummed ? '✓ Sommato' : '⚪ Escluso'}
                                </span>
                            </div>
                        </div>
                    </div>
                    <div style="display: flex; gap: 4px;">
                        <button onclick="apriModalAppliance(${item.app.id})" style="background: none; border: none; cursor: pointer; font-size: 0.85em; padding: 2px 4px; color: #64748b;" title="Modifica">✏️</button>
                        <button onclick="eliminaAppliance(${item.app.id})" style="background: none; border: none; cursor: pointer; font-size: 0.85em; padding: 2px 4px; color: #ef4444;" title="Elimina">🗑️</button>
                    </div>
                </div>
                <div style="margin-top: 10px; background: #f8fafc; padding: 10px; border-radius: 6px;">
                    <div style="display: flex; justify-content: space-between; align-items: baseline;">
                        <span style="font-size: 0.8em; color: #64748b;">${consumoLabel}</span>
                        <span style="font-size: 1.15em; font-weight: bold; color: #0f172a;">${item.kwh.toFixed(1)} kWh</span>
                    </div>
                    <div style="display: flex; justify-content: space-between; font-size: 0.78em; color: #64748b; margin-top: 4px;">
                        <span>Quota fabbisogno:</span>
                        <strong style="color: #0284c7;">${item.sharePct}%</strong>
                    </div>
                    <div style="display: flex; justify-content: space-between; font-size: 0.78em; color: #64748b; margin-top: 2px;">
                        <span>Costo stimato:</span>
                        <strong style="color: #059669;">${formatEuro(item.estCost)}</strong>
                    </div>
                </div>
            </div>
        `;
        container.appendChild(card);
    });
}

// --- APPLIANCE DEFINITION MODAL (CRUD) ---
function apriModalAppliance(id = null, fromBillModal = false) {
    _applianceOpenedFromBillModal = fromBillModal;
    const form = document.getElementById('form-appliance');
    if (form) form.reset();

    const titleEl = document.getElementById('modal-appliance-title');
    const idInput = document.getElementById('appliance-id');
    const nameInput = document.getElementById('appliance-name');
    const catSelect = document.getElementById('appliance-category-select');
    const sumCheckbox = document.getElementById('appliance-sum-to-total');

    if (id) {
        const app = bolletteAppliancesGlobal.find(a => a.id === id);
        if (app) {
            if (titleEl) titleEl.innerText = "Modifica Elettrodomestico";
            if (idInput) idInput.value = app.id;
            if (nameInput) nameInput.value = app.name;
            if (sumCheckbox) sumCheckbox.checked = Boolean(app.sum_to_total);
            if (catSelect) {
                const optVal = `${app.category || 'other'}|${app.icon || '🔌'}`;
                let found = false;
                for (let opt of catSelect.options) {
                    if (opt.value === optVal || opt.value.startsWith(`${app.category}|`)) {
                        opt.selected = true;
                        found = true;
                        break;
                    }
                }
                if (!found) catSelect.value = "other|🔌";
            }
        }
    } else {
        if (titleEl) titleEl.innerText = "Aggiungi Elettrodomestico";
        if (idInput) idInput.value = '';
        if (sumCheckbox) sumCheckbox.checked = false; // default a false
        if (catSelect) catSelect.value = "other|🔌";
    }

    const modal = document.getElementById('modal-appliance');
    if (modal) modal.style.display = 'flex';
}

function chiudiModalAppliance() {
    const modal = document.getElementById('modal-appliance');
    if (modal) modal.style.display = 'none';
}

function aggiornaIconaApplianceDaSelect() {
    // Helper per select
}

async function salvaAppliance(event) {
    event.preventDefault();
    if (!activeBillsId) return;

    const id = document.getElementById('appliance-id').value;
    const name = document.getElementById('appliance-name').value;
    const catVal = document.getElementById('appliance-category-select').value;
    const sumCheckbox = document.getElementById('appliance-sum-to-total');
    const sumToTotal = sumCheckbox && sumCheckbox.checked ? 1 : 0;
    const [category, icon] = catVal.split('|');

    const payload = {
        bills_id: parseInt(activeBillsId),
        name: name.trim(),
        category: category,
        icon: icon || '🔌',
        sum_to_total: sumToTotal
    };

    try {
        let url = '/api/bills/appliances';
        let method = 'POST';
        if (id) {
            url += `/${id}`;
            method = 'PUT';
        }

        let res = await fetch(url, {
            method: method,
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });

        if (res.ok) {
            chiudiModalAppliance();
            let resApps = await fetch(`/api/bills/appliances?bills_id=${activeBillsId}`);
            if (resApps.ok) bolletteAppliancesGlobal = await resApps.json();

            if (_applianceOpenedFromBillModal) {
                aggiornaCampiApplianceModalBolletta();
            }
            popolaSezioneElettrodomestici();
            disegnaGraficoBollette();
        } else {
            let err = await res.json();
            alert(err.errore || "Errore nel salvataggio dell'elettrodomestico.");
        }
    } catch (e) {
        console.error(e);
        alert("Errore di connessione.");
    }
}

async function eliminaAppliance(id) {
    const app = bolletteAppliancesGlobal.find(a => a.id === id);
    const appName = app ? app.name : 'questo dispositivo';
    if (!confirm(`Sei sicuro di voler eliminare ${appName} e tutti i suoi consumi registrati?`)) return;

    try {
        let res = await fetch(`/api/bills/appliances/${id}`, { method: 'DELETE' });
        if (res.ok) {
            await caricaDatiBollette();
        } else {
            let err = await res.json();
            alert(err.errore || "Errore durante l'eliminazione.");
        }
    } catch (e) {
        console.error(e);
        alert("Errore di connessione.");
    }
}

// --- QUICK MONTHLY APPLIANCES CONSUMPTIONS MODAL ---
function apriModalConsumiElettrodomestici(year = null, month = null) {
    inizializzaAnniQuickAppliances();

    const yrSel = document.getElementById('quick-app-year');
    const moSel = document.getElementById('quick-app-month');

    if (year && month) {
        if (yrSel) yrSel.value = year;
        if (moSel) moSel.value = month;
    } else if (activeBolletteAppliancePeriodKey) {
        const parts = activeBolletteAppliancePeriodKey.split('_');
        if (yrSel) yrSel.value = parts[0];
        if (moSel) moSel.value = parts[1];
    } else {
        const now = new Date();
        if (yrSel) yrSel.value = now.getFullYear();
        if (moSel) moSel.value = now.getMonth() + 1;
    }

    caricaConsumiPerModalRapido();
    const modal = document.getElementById('modal-appliance-consumptions');
    if (modal) modal.style.display = 'flex';
}

function chiudiModalConsumiElettrodomestici() {
    const modal = document.getElementById('modal-appliance-consumptions');
    if (modal) modal.style.display = 'none';
}

function inizializzaAnniQuickAppliances() {
    const sel = document.getElementById('quick-app-year');
    if (!sel || sel.children.length > 0) return;
    const currentYear = new Date().getFullYear();
    for (let y = currentYear - 5; y <= currentYear + 1; y++) {
        const opt = document.createElement('option');
        opt.value = y;
        opt.innerText = y;
        if (y === currentYear) opt.selected = true;
        sel.appendChild(opt);
    }
}

function caricaConsumiPerModalRapido() {
    const container = document.getElementById('quick-app-inputs-container');
    if (!container) return;
    container.innerHTML = '';

    const yr = parseInt(document.getElementById('quick-app-year').value);
    const mo = parseInt(document.getElementById('quick-app-month').value);

    const bill = (bolletteGlobal || []).find(b => b.year === yr && b.month === mo);
    const consumptions = bill ? (bill.appliances || []) : [];

    if (!bolletteAppliancesGlobal || bolletteAppliancesGlobal.length === 0) {
        container.innerHTML = `
            <div style="text-align: center; color: #64748b; padding: 15px;">
                Nessun elettrodomestico registrato.
                <div style="margin-top: 8px;">
                    <button type="button" onclick="chiudiModalConsumiElettrodomestici(); apriModalAppliance();" class="btn-filter" style="background-color: #0284c7; color: white;">
                        + Aggiungi Elettrodomestico
                    </button>
                </div>
            </div>
        `;
        return;
    }

    bolletteAppliancesGlobal.forEach(app => {
        const match = consumptions.find(a => a.appliance_id === app.id);
        const val = match ? match.consumption : '';

        const row = document.createElement('div');
        row.style.display = 'flex';
        row.style.alignItems = 'center';
        row.style.justifyContent = 'space-between';
        row.style.gap = '10px';
        row.style.background = '#f8fafc';
        row.style.padding = '8px 12px';
        row.style.borderRadius = '6px';
        row.style.border = '1px solid #e2e8f0';

        row.innerHTML = `
            <div style="display: flex; align-items: center; gap: 8px; font-size: 0.9em; font-weight: 600; color: #334155;">
                <span>${app.icon || '🔌'}</span>
                <span>${app.name}</span>
                ${app.sum_to_total ? '<span title="Sommato nel consumo totale" style="font-size: 0.75em; color: #16a34a; background: #dcfce7; padding: 1px 4px; border-radius: 4px;">Σ</span>' : ''}
            </div>
            <div style="display: flex; align-items: center; gap: 5px;">
                <input type="number" step="0.01" min="0" data-appliance-id="${app.id}" class="input-form quick-app-input" value="${val}" style="width: 90px; border: 1px solid #cbd5e1; border-radius: 4px; padding: 6px; text-align: right;" placeholder="0.00">
                <span style="font-size: 0.8em; color: #64748b;">kWh</span>
            </div>
        `;
        container.appendChild(row);
    });
}

async function salvaConsumiElettrodomestici(event) {
    event.preventDefault();
    if (!activeBillsId) return;

    const yr = parseInt(document.getElementById('quick-app-year').value);
    const mo = parseInt(document.getElementById('quick-app-month').value);

    const inputs = document.querySelectorAll('.quick-app-input');
    const consumptions = [];
    inputs.forEach(inp => {
        const appId = parseInt(inp.getAttribute('data-appliance-id'));
        const val = parseFloat(inp.value || 0);
        consumptions.push({ appliance_id: appId, consumption: val });
    });

    const payload = {
        bills_id: parseInt(activeBillsId),
        year: yr,
        month: mo,
        consumptions: consumptions
    };

    try {
        let res = await fetch('/api/bills/appliance_consumptions', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });

        if (res.ok) {
            chiudiModalConsumiElettrodomestici();
            await caricaDatiBollette();
        } else {
            let err = await res.json();
            alert(err.errore || "Errore durante il salvataggio dei consumi.");
        }
    } catch (e) {
        console.error(e);
        alert("Errore di connessione.");
    }
}

// --- ADD / EDIT BILL MODAL ---
function inizializzaAnniBollette() {
    const selectAnno = document.getElementById('bolletta-year');
    if (!selectAnno || selectAnno.children.length > 0) return;
    const currentYear = new Date().getFullYear();
    for (let y = currentYear - 5; y <= currentYear + 1; y++) {
        const opt = document.createElement('option');
        opt.value = y;
        opt.innerText = y;
        if (y === currentYear) opt.selected = true;
        selectAnno.appendChild(opt);
    }
}

function ricalcolaAnteprimaEnergiaModal() {
    const elElec = document.getElementById('bolletta-electricity-consumption');
    const elFv = document.getElementById('bolletta-solar-production');
    const elImm = document.getElementById('bolletta-grid-feed-in');

    const gridWithdraw = parseFloat(elElec ? elElec.value : 0) || 0;
    const fvProd = parseFloat(elFv ? elFv.value : 0) || 0;
    const gridFeed = parseFloat(elImm ? elImm.value : 0) || 0;

    const selfCons = Math.max(0, fvProd - gridFeed);

    let summedAppliances = 0;
    const appInputs = document.querySelectorAll('.modal-bill-app-input');
    appInputs.forEach(inp => {
        const appId = parseInt(inp.getAttribute('data-modal-app-id'));
        const app = (bolletteAppliancesGlobal || []).find(a => a.id === appId);
        if (app && app.sum_to_total) {
            summedAppliances += (parseFloat(inp.value || 0) || 0);
        }
    });

    const totHome = gridWithdraw + selfCons + summedAppliances;

    const prevAuto = document.getElementById('modal-preview-autoconsumo');
    const prevTot = document.getElementById('modal-preview-tot-casa');

    if (prevAuto) prevAuto.innerText = `Autoconsumo stimato: ${selfCons.toFixed(1)} kWh`;
    if (prevTot) {
        let txt = `Consumo Totale Casa: ${totHome.toFixed(1)} kWh`;
        if (summedAppliances > 0) {
            txt += ` (incluso ${summedAppliances.toFixed(1)} kWh elettrodomestici)`;
        }
        prevTot.innerText = txt;
    }
}

function aggiornaCampiApplianceModalBolletta(existingAppliances = null) {
    const container = document.getElementById('modal-bolletta-appliances-list');
    if (!container) return;
    container.innerHTML = '';

    const yr = parseInt(document.getElementById('bolletta-year').value);
    const mo = parseInt(document.getElementById('bolletta-month').value);

    let appMap = {};
    if (existingAppliances && Array.isArray(existingAppliances)) {
        existingAppliances.forEach(a => { appMap[a.appliance_id] = a.consumption; });
    } else {
        const matchBill = (bolletteGlobal || []).find(b => b.year === yr && b.month === mo);
        if (matchBill && matchBill.appliances) {
            matchBill.appliances.forEach(a => { appMap[a.appliance_id] = a.consumption; });
        }
    }

    if (!bolletteAppliancesGlobal || bolletteAppliancesGlobal.length === 0) {
        container.innerHTML = `
            <div style="font-size: 0.82em; color: #64748b; font-style: italic;">
                Nessun elettrodomestico registrato. Clicca su "+ Aggiungi nuovo elettrodomestico" per iniziare a tracciarli.
            </div>
        `;
        return;
    }

    bolletteAppliancesGlobal.forEach(app => {
        const val = appMap[app.id] !== undefined ? appMap[app.id] : '';
        const row = document.createElement('div');
        row.style.display = 'flex';
        row.style.alignItems = 'center';
        row.style.justifyContent = 'space-between';
        row.style.gap = '10px';
        row.style.background = '#f8fafc';
        row.style.padding = '6px 10px';
        row.style.borderRadius = '6px';
        row.style.border = '1px solid #e2e8f0';

        row.innerHTML = `
            <span style="font-size: 0.85em; font-weight: 600; color: #334155;">
                ${app.icon || '🔌'} ${app.name} ${app.sum_to_total ? '<span title="Sommato nel consumo totale" style="font-size: 0.75em; color: #16a34a; background: #dcfce7; padding: 1px 4px; border-radius: 4px; margin-left: 4px;">Σ</span>' : ''}
            </span>
            <div style="display: flex; align-items: center; gap: 4px;">
                <input type="number" step="0.01" min="0" data-modal-app-id="${app.id}" oninput="ricalcolaAnteprimaEnergiaModal()" class="input-form modal-bill-app-input" value="${val}" style="width: 80px; padding: 4px 6px; font-size: 0.85em; border: 1px solid #cbd5e1; border-radius: 4px; text-align: right;" placeholder="0.00">
                <span style="font-size: 0.75em; color: #64748b;">kWh</span>
            </div>
        `;
        container.appendChild(row);
    });
}

function apriModalBolletta() {
    document.getElementById('bolletta-id').value = '';
    document.getElementById('form-bolletta').reset();
    document.getElementById('modal-bolletta-title').innerText = "Aggiungi Bolletta / Dati Energia";
    
    // Seleziona anno e mese corrente come default
    inizializzaAnniBollette();
    document.getElementById('bolletta-year').value = new Date().getFullYear();
    document.getElementById('bolletta-month').value = new Date().getMonth() + 1;
    
    document.getElementById('bolletta-solar-production').value = '';
    document.getElementById('bolletta-grid-feed-in').value = '';
    document.getElementById('bolletta-waste-price').value = '';

    aggiornaCampiApplianceModalBolletta();
    ricalcolaAnteprimaEnergiaModal();
    
    document.getElementById('modal-bolletta').style.display = 'flex';
}

function chiudiModalBolletta() {
    document.getElementById('modal-bolletta').style.display = 'none';
}

function modificaBolletta(id) {
    const b = bolletteGlobal.find(item => item.id === id);
    if (!b) return;
    
    inizializzaAnniBollette();
    document.getElementById('bolletta-id').value = b.id;
    document.getElementById('bolletta-year').value = b.year;
    document.getElementById('bolletta-month').value = b.month;
    
    document.getElementById('bolletta-water-price').value = b.water_price;
    document.getElementById('bolletta-water-consumption').value = b.water_consumption;
    
    document.getElementById('bolletta-electricity-price').value = b.electricity_price;
    document.getElementById('bolletta-electricity-consumption').value = b.electricity_consumption;
    
    document.getElementById('bolletta-gas-price').value = b.gas_price;
    document.getElementById('bolletta-gas-consumption').value = b.gas_consumption;

    document.getElementById('bolletta-waste-price').value = b.waste_price || '';

    document.getElementById('bolletta-solar-production').value = b.solar_production || '';
    document.getElementById('bolletta-grid-feed-in').value = b.grid_feed_in || '';
    
    aggiornaCampiApplianceModalBolletta(b.appliances || []);
    ricalcolaAnteprimaEnergiaModal();

    document.getElementById('modal-bolletta-title').innerText = "Modifica Bolletta / Dati Energia";
    document.getElementById('modal-bolletta').style.display = 'flex';
}

async function salvaBolletta(event) {
    event.preventDefault();
    if (!activeBillsId) return;
    
    const id = document.getElementById('bolletta-id').value;
    const year = parseInt(document.getElementById('bolletta-year').value);
    const month = parseInt(document.getElementById('bolletta-month').value);
    
    const applianceInputs = document.querySelectorAll('.modal-bill-app-input');
    const appliancesPayload = [];
    applianceInputs.forEach(inp => {
        const appId = parseInt(inp.getAttribute('data-modal-app-id'));
        const val = parseFloat(inp.value || 0);
        appliancesPayload.push({ appliance_id: appId, consumption: val });
    });

    const payload = {
        bills_id: parseInt(activeBillsId),
        year: year,
        month: month,
        water_price: parseFloat(document.getElementById('bolletta-water-price').value || 0),
        water_consumption: parseFloat(document.getElementById('bolletta-water-consumption').value || 0),
        electricity_price: parseFloat(document.getElementById('bolletta-electricity-price').value || 0),
        electricity_consumption: parseFloat(document.getElementById('bolletta-electricity-consumption').value || 0),
        gas_price: parseFloat(document.getElementById('bolletta-gas-price').value || 0),
        gas_consumption: parseFloat(document.getElementById('bolletta-gas-consumption').value || 0),
        waste_price: parseFloat(document.getElementById('bolletta-waste-price').value || 0),
        solar_production: parseFloat(document.getElementById('bolletta-solar-production').value || 0),
        grid_feed_in: parseFloat(document.getElementById('bolletta-grid-feed-in').value || 0),
        appliances: appliancesPayload
    };
    
    try {
        let res = await fetch('/api/bills', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        
        if (res.ok) {
            chiudiModalBolletta();
            await caricaDatiBollette();
        } else {
            let err = await res.json();
            alert(err.errore || "Errore durante il salvataggio.");
        }
    } catch (e) {
        console.error(e);
        alert("Errore di rete.");
    }
}

async function eliminaBolletta(id) {
    if (!confirm(window.Translations?.deleteBillConfirm || "Sei sicuro di voler eliminare questa bolletta?")) return;
    
    try {
        let res = await fetch(`/api/bills/${id}`, {
            method: 'DELETE'
        });
        if (res.ok) {
            await caricaDatiBollette();
        } else {
            let err = await res.json();
            alert(err.errore || "Errore durante l'eliminazione.");
        }
    } catch (e) {
        console.error(e);
        alert("Errore di rete.");
    }
}

function apriModalSettingsBollette() {
    document.getElementById('setting-water-unit').value = bolletteConfigGlobal.water_unit || 'm³';
    document.getElementById('setting-electricity-unit').value = bolletteConfigGlobal.electricity_unit || 'kWh';
    document.getElementById('setting-gas-unit').value = bolletteConfigGlobal.gas_unit || 'Smc';
    
    document.getElementById('setting-show-electricity').checked = bolletteConfigGlobal.show_electricity !== 0 && bolletteConfigGlobal.show_electricity !== false;
    document.getElementById('setting-show-gas').checked = bolletteConfigGlobal.show_gas !== 0 && bolletteConfigGlobal.show_gas !== false;
    document.getElementById('setting-show-water').checked = bolletteConfigGlobal.show_water !== 0 && bolletteConfigGlobal.show_water !== false;
    document.getElementById('setting-show-waste').checked = bolletteConfigGlobal.show_waste !== 0 && bolletteConfigGlobal.show_waste !== false;

    const elCE = document.getElementById('setting-show-conto-energia');
    if (elCE) elCE.checked = bolletteConfigGlobal.show_conto_energia !== 0 && bolletteConfigGlobal.show_conto_energia !== false;
    const elSSP = document.getElementById('setting-show-scambio-posto');
    if (elSSP) elSSP.checked = bolletteConfigGlobal.show_scambio_posto !== 0 && bolletteConfigGlobal.show_scambio_posto !== false;
    const elRID = document.getElementById('setting-show-rid');
    if (elRID) elRID.checked = bolletteConfigGlobal.show_rid !== 0 && bolletteConfigGlobal.show_rid !== false;

    toggleUnitGroupVisibility();
    document.getElementById('modal-settings-bollette').style.display = 'flex';
}

function chiudiModalSettingsBollette() {
    document.getElementById('modal-settings-bollette').style.display = 'none';
}

async function salvaSettingsBollette(event) {
    event.preventDefault();
    if (!activeBillsId) return;
    
    const showElec = document.getElementById('setting-show-electricity').checked;
    const showGas = document.getElementById('setting-show-gas').checked;
    const showWater = document.getElementById('setting-show-water').checked;
    const showWaste = document.getElementById('setting-show-waste').checked;

    if (!showElec && !showGas && !showWater && !showWaste) {
        alert("Devi selezionare almeno una categoria attiva!");
        return;
    }

    const showCE = document.getElementById('setting-show-conto-energia')?.checked ?? true;
    const showSSP = document.getElementById('setting-show-scambio-posto')?.checked ?? true;
    const showRID = document.getElementById('setting-show-rid')?.checked ?? true;

    const payload = {
        bills_id: parseInt(activeBillsId),
        water_unit: document.getElementById('setting-water-unit').value,
        electricity_unit: document.getElementById('setting-electricity-unit').value,
        gas_unit: document.getElementById('setting-gas-unit').value,
        show_electricity: showElec ? 1 : 0,
        show_gas: showGas ? 1 : 0,
        show_water: showWater ? 1 : 0,
        show_waste: showWaste ? 1 : 0,
        show_conto_energia: showCE ? 1 : 0,
        show_scambio_posto: showSSP ? 1 : 0,
        show_rid: showRID ? 1 : 0
    };
    
    try {
        let res = await fetch('/api/bills/config', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });
        
        if (res.ok) {
            chiudiModalSettingsBollette();
            await caricaDatiBollette();
        } else {
            let err = await res.json();
            alert(err.errore || "Errore durante il salvataggio della configurazione.");
        }
    } catch (e) {
        console.error(e);
        alert("Errore di rete.");
    }
}

// ── GSE SOLAR INCENTIVES & SCAMBIO SUL POSTO & RID ───────────────────────────
function aggiornaSezioneSolarIncentives() {
    const tbody = document.getElementById('lista-solar-incentives-body');
    const ceTotalEl = document.getElementById('kpi-ce-total');
    const ceCountEl = document.getElementById('kpi-ce-count');
    const sspTotalEl = document.getElementById('kpi-ssp-total');
    const sspCountEl = document.getElementById('kpi-ssp-count');
    const ridTotalEl = document.getElementById('kpi-rid-total');
    const ridCountEl = document.getElementById('kpi-rid-count');
    const gseTotalEl = document.getElementById('kpi-gse-total-amount');
    const gseCountEl = document.getElementById('kpi-gse-total-count');

    if (!tbody) return;

    let totCE = 0;
    let countCE = 0;
    let totSSP = 0;
    let countSSP = 0;
    let totRID = 0;
    let countRID = 0;

    bolletteSolarIncentivesGlobal.forEach(inc => {
        const amt = parseFloat(inc.amount || 0);
        if (inc.type === 'conto_energia') {
            totCE += amt;
            countCE++;
        } else if (inc.type === 'scambio_posto') {
            totSSP += amt;
            countSSP++;
        } else if (inc.type === 'rid') {
            totRID += amt;
            countRID++;
        }
    });

    const showCE = bolletteConfigGlobal.show_conto_energia !== 0 && bolletteConfigGlobal.show_conto_energia !== false;
    const showSSP = bolletteConfigGlobal.show_scambio_posto !== 0 && bolletteConfigGlobal.show_scambio_posto !== false;
    const showRID = bolletteConfigGlobal.show_rid !== 0 && bolletteConfigGlobal.show_rid !== false;

    let totOverall = 0;
    let countOverall = 0;
    if (showCE) { totOverall += totCE; countOverall += countCE; }
    if (showSSP) { totOverall += totSSP; countOverall += countSSP; }
    if (showRID) { totOverall += totRID; countOverall += countRID; }

    if (ceTotalEl) ceTotalEl.innerText = formatEuro(totCE);
    if (ceCountEl) ceCountEl.innerText = `${countCE} ${countCE === 1 ? 'pagamento' : 'pagamenti'}`;
    if (sspTotalEl) sspTotalEl.innerText = formatEuro(totSSP);
    if (sspCountEl) sspCountEl.innerText = `${countSSP} ${countSSP === 1 ? 'pagamento' : 'pagamenti'}`;
    if (ridTotalEl) ridTotalEl.innerText = formatEuro(totRID);
    if (ridCountEl) ridCountEl.innerText = `${countRID} ${countRID === 1 ? 'pagamento' : 'pagamenti'}`;
    if (gseTotalEl) gseTotalEl.innerText = formatEuro(totOverall);
    if (gseCountEl) gseCountEl.innerText = `${countOverall} ${countOverall === 1 ? 'pagamento' : 'pagamenti'}`;

    // Reset filter if current filter is hidden
    if ((activeSolarIncentivesFilter === 'conto_energia' && !showCE) ||
        (activeSolarIncentivesFilter === 'scambio_posto' && !showSSP) ||
        (activeSolarIncentivesFilter === 'rid' && !showRID)) {
        activeSolarIncentivesFilter = 'all';
        ['all', 'ce', 'ssp', 'rid'].forEach(t => {
            const btn = document.getElementById(`btn-incentives-filter-${t}`);
            if (btn) btn.classList.toggle('active', t === 'all');
        });
    }

    // Filter items according to activeSolarIncentivesFilter and visible types
    const filtered = bolletteSolarIncentivesGlobal.filter(inc => {
        if (inc.type === 'conto_energia' && !showCE) return false;
        if (inc.type === 'scambio_posto' && !showSSP) return false;
        if (inc.type === 'rid' && !showRID) return false;

        if (activeSolarIncentivesFilter === 'conto_energia') return inc.type === 'conto_energia';
        if (activeSolarIncentivesFilter === 'scambio_posto') return inc.type === 'scambio_posto';
        if (activeSolarIncentivesFilter === 'rid') return inc.type === 'rid';
        return true;
    });

    // Sort by payment_date DESC
    filtered.sort((a, b) => new Date(b.payment_date) - new Date(a.payment_date));

    tbody.innerHTML = '';
    if (filtered.length === 0) {
        tbody.innerHTML = `<tr><td colspan="6" style="text-align: center; color: #6c757d; padding: 18px;">${window.Translations?.noPaymentsFound || "Nessun pagamento registrato per questo filtro."}</td></tr>`;
        return;
    }

    filtered.forEach(inc => {
        const tr = document.createElement('tr');
        
        let badgeHtml = '';
        if (inc.type === 'conto_energia') {
            badgeHtml = `<span style="display: inline-flex; align-items: center; gap: 4px; background: #fef3c7; color: #b45309; font-weight: 600; font-size: 0.82em; padding: 3px 8px; border-radius: 6px;">☀️ Conto Energia</span>`;
        } else if (inc.type === 'scambio_posto') {
            badgeHtml = `<span style="display: inline-flex; align-items: center; gap: 4px; background: #e0f2fe; color: #0369a1; font-weight: 600; font-size: 0.82em; padding: 3px 8px; border-radius: 6px;">🔄 Scambio sul Posto</span>`;
        } else if (inc.type === 'rid') {
            badgeHtml = `<span style="display: inline-flex; align-items: center; gap: 4px; background: #ede9fe; color: #6d28d9; font-weight: 600; font-size: 0.82em; padding: 3px 8px; border-radius: 6px;">📈 Ritiro Dedicato (RID)</span>`;
        } else {
            badgeHtml = `<span style="display: inline-flex; align-items: center; gap: 4px; background: #f1f5f9; color: #475569; font-weight: 600; font-size: 0.82em; padding: 3px 8px; border-radius: 6px;">⚡ ${escapeHtml(inc.type)}</span>`;
        }

        const dateParts = (inc.payment_date || '').split('-');
        let formattedDate = inc.payment_date;
        if (dateParts.length === 3) {
            formattedDate = `${dateParts[2]}/${dateParts[1]}/${dateParts[0]}`;
        }

        tr.innerHTML = `
            <td style="font-weight: 600; color: #334155;">${formattedDate}</td>
            <td>${badgeHtml}</td>
            <td style="font-weight: 500; color: #1e293b;">${escapeHtml(inc.description || '')}</td>
            <td style="text-align: right; font-weight: bold; color: #059669; font-size: 1.05em;">+${formatEuro(inc.amount)}</td>
            <td style="font-size: 0.85em; color: #64748b;">${escapeHtml(inc.notes || '-')}</td>
            <td style="text-align: center;">
                <button onclick="apriModalSolarIncentive(${inc.id})" style="background: none; border: none; cursor: pointer; font-size: 1em; padding: 2px 5px;" title="Modifica">✏️</button>
                <button onclick="eliminaSolarIncentive(${inc.id})" style="background: none; border: none; cursor: pointer; font-size: 1em; padding: 2px 5px; color: #ef4444;" title="Elimina">🗑️</button>
            </td>
        `;
        tbody.appendChild(tr);
    });
}

function filtraTabellaIncentivi(tipo) {
    activeSolarIncentivesFilter = tipo;
    ['all', 'ce', 'ssp', 'rid'].forEach(t => {
        const btn = document.getElementById(`btn-incentives-filter-${t}`);
        if (btn) {
            const isMatch = (t === 'all' && tipo === 'all') || 
                            (t === 'ce' && tipo === 'conto_energia') || 
                            (t === 'ssp' && tipo === 'scambio_posto') ||
                            (t === 'rid' && tipo === 'rid');
            btn.classList.toggle('active', isMatch);
        }
    });
    aggiornaSezioneSolarIncentives();
}

function apriModalSolarIncentive(id = null) {
    const form = document.getElementById('form-solar-incentive');
    if (form) form.reset();

    const titleEl = document.getElementById('modal-solar-incentive-title');
    const idInput = document.getElementById('solar-incentive-id');
    const typeSelect = document.getElementById('solar-incentive-type');
    const dateInput = document.getElementById('solar-incentive-date');
    const descInput = document.getElementById('solar-incentive-description');
    const amtInput = document.getElementById('solar-incentive-amount');
    const notesInput = document.getElementById('solar-incentive-notes');

    if (id) {
        if (titleEl) titleEl.innerText = "Modifica Pagamento GSE";
        const item = bolletteSolarIncentivesGlobal.find(x => x.id === id);
        if (item) {
            idInput.value = item.id;
            typeSelect.value = item.type;
            dateInput.value = item.payment_date;
            descInput.value = item.description || '';
            amtInput.value = item.amount;
            notesInput.value = item.notes || '';
        }
    } else {
        if (titleEl) titleEl.innerText = "Nuovo Pagamento GSE";
        idInput.value = "";
        dateInput.value = new Date().toISOString().split('T')[0];

        const showCE = bolletteConfigGlobal.show_conto_energia !== 0 && bolletteConfigGlobal.show_conto_energia !== false;
        const showSSP = bolletteConfigGlobal.show_scambio_posto !== 0 && bolletteConfigGlobal.show_scambio_posto !== false;
        const showRID = bolletteConfigGlobal.show_rid !== 0 && bolletteConfigGlobal.show_rid !== false;
        if (typeSelect) {
            if (showCE) typeSelect.value = 'conto_energia';
            else if (showSSP) typeSelect.value = 'scambio_posto';
            else if (showRID) typeSelect.value = 'rid';
        }
    }

    document.getElementById('modal-solar-incentive').style.display = 'flex';
}

function chiudiModalSolarIncentive() {
    document.getElementById('modal-solar-incentive').style.display = 'none';
}

async function salvaSolarIncentive(event) {
    event.preventDefault();
    if (!activeBillsId) return;

    const id = document.getElementById('solar-incentive-id').value;
    const type = document.getElementById('solar-incentive-type').value;
    const payment_date = document.getElementById('solar-incentive-date').value;
    const description = document.getElementById('solar-incentive-description').value.trim();
    const amount = parseFloat(document.getElementById('solar-incentive-amount').value || 0);
    const notes = document.getElementById('solar-incentive-notes').value.trim();

    const payload = {
        bills_id: parseInt(activeBillsId),
        type: type,
        payment_date: payment_date,
        description: description,
        amount: amount,
        notes: notes
    };

    try {
        let url = '/api/bills/solar_incentives';
        let method = 'POST';
        if (id) {
            url = `/api/bills/solar_incentives/${id}`;
            method = 'PUT';
        }

        let res = await fetch(url, {
            method: method,
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });

        if (res.ok) {
            chiudiModalSolarIncentive();
            await caricaDatiBollette();
        } else {
            let err = await res.json();
            alert(err.errore || "Errore durante il salvataggio.");
        }
    } catch (e) {
        console.error(e);
        alert("Errore di rete.");
    }
}

async function eliminaSolarIncentive(id) {
    if (!confirm("Sei sicuro di voler eliminare questa registrazione di pagamento GSE?")) return;

    try {
        let res = await fetch(`/api/bills/solar_incentives/${id}`, {
            method: 'DELETE'
        });
        if (res.ok) {
            await caricaDatiBollette();
        } else {
            let err = await res.json();
            alert(err.errore || "Errore durante l'eliminazione.");
        }
    } catch (e) {
        console.error(e);
        alert("Errore di rete.");
    }
}

window.apriModalSolarIncentive = apriModalSolarIncentive;
window.chiudiModalSolarIncentive = chiudiModalSolarIncentive;
window.salvaSolarIncentive = salvaSolarIncentive;
window.eliminaSolarIncentive = eliminaSolarIncentive;
window.filtraTabellaIncentivi = filtraTabellaIncentivi;
window.aggiornaSezioneSolarIncentives = aggiornaSezioneSolarIncentives;

function esportaBolletteCSV() {
    if (!activeBillsId) return;
    window.location.href = `/api/bills/export_csv?bills_id=${activeBillsId}`;
}

async function importaBolletteCSV(event) {
    const file = event.target.files[0];
    if (!file || !activeBillsId) return;
    
    const formData = new FormData();
    formData.append('file', file);
    
    try {
        let res = await fetch(`/api/bills/import_csv?bills_id=${activeBillsId}`, {
            method: 'POST',
            body: formData
        });
        
        if (res.ok) {
            let data = await res.json();
            alert(data.messaggio || "Importazione completata!");
            await caricaDatiBollette();
        } else {
            let err = await res.json();
            alert(err.errore || "Errore durante l'importazione.");
        }
    } catch (error) {
        console.error(error);
        alert("Errore di rete durante l'importazione.");
    } finally {
        event.target.value = ''; // reset file input
    }
}

// ── SETTINGS MANAGEMENT ────────────────────────────────────────────────────────
window.applyTabVisibility = function() {
    const tabs = [
        { id: 'tab-investimenti', btnId: 'btn-tab-investimenti', storageKey: 'tab_investimenti_active' },
        { id: 'tab-wallet', btnId: 'btn-tab-wallet', storageKey: 'tab_wallet_active' },
        { id: 'tab-bollette', btnId: 'btn-tab-bollette', storageKey: 'tab_bollette_active' },
        { id: 'tab-veicoli', btnId: 'btn-tab-veicoli', storageKey: 'tab_veicoli_active' },
        { id: 'tab-prestiti', btnId: 'btn-tab-prestiti', storageKey: 'tab_prestiti_active' },
        { id: 'tab-stipendi', btnId: 'btn-tab-stipendi', storageKey: 'tab_stipendi_active' },
        { id: 'tab-fondopensione', btnId: 'btn-tab-fondopensione', storageKey: 'tab_fondopensione_active' },
        { id: 'tab-partitaiva', btnId: 'btn-tab-partitaiva', storageKey: 'tab_partitaiva_active' },
        { id: 'tab-panoramica', btnId: 'btn-tab-panoramica', storageKey: 'tab_panoramica_active' }
    ];

    tabs.forEach(t => {
        const btn = document.getElementById(t.btnId);
        if (!btn) return;
        const active = localStorage.getItem(t.storageKey) !== 'false'; // default is true
        if (active) {
            btn.style.setProperty('display', 'block', 'important');
        } else {
            btn.style.setProperty('display', 'none', 'important');
            
            // If the tab is currently active, switch away to another active tab
            const tabEl = document.getElementById(t.id);
            if (tabEl && tabEl.classList.contains('active')) {
                const firstActive = tabs.find(x => localStorage.getItem(x.storageKey) !== 'false');
                if (firstActive) {
                    const firstBtn = document.getElementById(firstActive.btnId);
                    if (firstBtn) {
                        switchTab(firstActive.id, firstBtn);
                    }
                } else {
                    // Fall back to settings tab if everything else is disabled
                    const settingsBtn = document.getElementById('btn-tab-settings');
                    if (settingsBtn) {
                        switchTab('tab-settings', settingsBtn);
                    }
                }
            }
        }
    });
};

window.toggleTabSetting = function(storageKey, isChecked) {
    // Prevent disabling ALL tabs
    const tabs = [
        'tab_investimenti_active', 'tab_wallet_active', 'tab_bollette_active',
        'tab_veicoli_active', 'tab_prestiti_active', 'tab_stipendi_active', 'tab_fondopensione_active',
        'tab_partitaiva_active', 'tab_panoramica_active'
    ];
    
    if (!isChecked) {
        const activeCount = tabs.reduce((count, key) => {
            if (key === storageKey) return count;
            return count + (localStorage.getItem(key) !== 'false' ? 1 : 0);
        }, 0);
        
        if (activeCount === 0) {
            alert("Devi mantenere almeno un tab attivo!");
            const checkbox = document.getElementById('setting-' + storageKey.replace('_active', '').replace('tab_', 'tab-'));
            if (checkbox) checkbox.checked = true;
            return;
        }
    }

    localStorage.setItem(storageKey, isChecked ? 'true' : 'false');
    window.applyTabVisibility();

    // Salva sul backend
    fetch('/api/settings/tabs', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ [storageKey]: isChecked })
    }).catch(err => console.error("Errore salvataggio impostazioni tab sul server:", err));
};

window.saveDefaultTabSetting = function(tabId) {
    localStorage.setItem('default_tab', tabId);
};

window.caricaDatiSettings = function() {
    const tabs = [
        { id: 'setting-tab-investimenti', storageKey: 'tab_investimenti_active' },
        { id: 'setting-tab-wallet', storageKey: 'tab_wallet_active' },
        { id: 'setting-tab-bollette', storageKey: 'tab_bollette_active' },
        { id: 'setting-tab-veicoli', storageKey: 'tab_veicoli_active' },
        { id: 'setting-tab-prestiti', storageKey: 'tab_prestiti_active' },
        { id: 'setting-tab-stipendi', storageKey: 'tab_stipendi_active' },
        { id: 'setting-tab-fondopensione', storageKey: 'tab_fondopensione_active' },
        { id: 'setting-tab-partitaiva', storageKey: 'tab_partitaiva_active' },
        { id: 'setting-tab-panoramica', storageKey: 'tab_panoramica_active' }
    ];

    tabs.forEach(t => {
        const cb = document.getElementById(t.id);
        if (cb) {
            cb.checked = localStorage.getItem(t.storageKey) !== 'false';
        }
    });

    const defaultTabSelect = document.getElementById('setting-default-tab');
    if (defaultTabSelect) {
        defaultTabSelect.value = localStorage.getItem('default_tab') || 'tab-investimenti';
    }

    caricaStatoBudgetBakers();
    caricaStatoDrivvo();
    caricaWalletTriggers();
    if (typeof window.caricaImpostazioniNotificheEmail === 'function') {
        window.caricaImpostazioniNotificheEmail();
    }
    if (typeof window.caricaImpostazioniAiProvider === 'function') {
        window.caricaImpostazioniAiProvider();
    }
};

window.caricaImpostazioniAiProvider = async function() {
    const select = document.getElementById('setting-ai-provider');
    const badge = document.getElementById('setting-ai-provider-badge');
    const notice = document.getElementById('setting-ai-provider-notice');
    if (!select) return;

    try {
        const res = await fetch('/api/settings/ai_provider');
        if (!res.ok) return;
        const data = await res.json();
        
        select.innerHTML = '';
        if (!data.available_providers || data.available_providers.length === 0) {
            select.innerHTML = `<option value="">-- ${window.Translations?.noAiProviders || 'Nessun provider AI disponibile (.env)'} --</option>`;
            select.disabled = true;
            if (badge) badge.style.display = 'none';
            if (notice) {
                notice.style.display = 'block';
                notice.innerHTML = '⚠️ <strong>Nessun provider AI configurato.</strong> Imposta <code>GEMINI_API_KEY</code> o <code>OPENROUTER_API_KEY</code> nel file <code>.env</code>.';
            }
            return;
        }

        select.disabled = false;
        if (notice) notice.style.display = 'none';

        data.available_providers.forEach(p => {
            const opt = document.createElement('option');
            opt.value = p.id;
            opt.textContent = `${p.name} (${p.model})`;
            if (p.id === data.current_provider) {
                opt.selected = true;
            }
            select.appendChild(opt);
        });

        if (badge) {
            badge.style.display = 'inline-block';
            badge.textContent = `⚡ ${data.current_provider === 'openrouter' ? 'OpenRouter' : 'Google Gemini'}`;
        }
    } catch (e) {
        console.error("Errore caricamento impostazioni provider AI:", e);
    }
};

window.salvaAiProviderSetting = async function(providerId) {
    if (!providerId) return;
    const badge = document.getElementById('setting-ai-provider-badge');
    const feedback = document.getElementById('setting-ai-provider-feedback');

    try {
        const res = await fetch('/api/settings/ai_provider', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ provider: providerId })
        });
        const data = await res.json();
        if (res.ok && data.success) {
            if (badge) {
                badge.style.display = 'inline-block';
                badge.textContent = `⚡ ${providerId === 'openrouter' ? 'OpenRouter' : 'Google Gemini'}`;
            }
            if (feedback) {
                feedback.textContent = window.Translations?.aiProviderUpdated || 'Provider AI aggiornato con successo!';
                feedback.style.color = 'var(--success-color, #198754)';
                feedback.style.display = 'block';
                setTimeout(() => { feedback.style.display = 'none'; }, 3000);
            }
        } else {
            alert(data.errore || "Errore durante il salvataggio del provider AI.");
        }
    } catch (e) {
        console.error("Errore salvataggio provider AI:", e);
    }
};

// ==========================================
// INTEGRAZIONE BUDGETBAKERS (WALLET)
// ==========================================

async function caricaStatoBudgetBakers() {
    try {
        const res = await fetch('/api/wallet/budgetbakers/status');
        if (!res.ok) return;
        const data = await res.json();
        
        const isIt = document.documentElement.lang === 'it';
        const badgeWallet = document.getElementById('badge-budgetbakers-status');
        const badgeSettings = document.getElementById('settings-bb-status-badge');
        const infoSettings = document.getElementById('settings-bb-token-info');

        if (data.configured) {
            const labelOk = isIt ? '🟢 Configurato' : '🟢 Configured';
            if (badgeWallet) {
                badgeWallet.innerText = labelOk;
                badgeWallet.style.backgroundColor = '#d1e7dd';
                badgeWallet.style.color = '#0f5132';
            }
            if (badgeSettings) {
                badgeSettings.innerText = labelOk;
                badgeSettings.style.backgroundColor = '#d1e7dd';
                badgeSettings.style.color = '#0f5132';
            }
            if (infoSettings && data.masked_token) {
                infoSettings.innerText = (isIt ? 'Token attivo: ' : 'Active token: ') + data.masked_token;
            }
        } else {
            const labelNo = isIt ? '⚪ Non configurato' : '⚪ Not configured';
            if (badgeWallet) {
                badgeWallet.innerText = labelNo;
                badgeWallet.style.backgroundColor = '#f8d7da';
                badgeWallet.style.color = '#842029';
            }
            if (badgeSettings) {
                badgeSettings.innerText = labelNo;
                badgeSettings.style.backgroundColor = '#f8d7da';
                badgeSettings.style.color = '#842029';
            }
            if (infoSettings) {
                infoSettings.innerText = isIt ? 'Nessun token impostato.' : 'No token set.';
            }
        }
    } catch (e) {
        console.error("Errore verifica stato BudgetBakers:", e);
    }
}

async function apriModalBudgetBakers() {
    try {
        const res = await fetch('/api/wallet/budgetbakers/config');
        if (res.ok) {
            const data = await res.json();
            const input = document.getElementById('input-budgetbakers-token');
            if (input) input.value = data.token || '';
        }
    } catch (e) {
        console.error("Errore caricamento token BudgetBakers:", e);
    }
    const modal = document.getElementById('modal-config-budgetbakers');
    if (modal) modal.style.display = 'flex';
}

function chiudiModalBudgetBakers() {
    const modal = document.getElementById('modal-config-budgetbakers');
    if (modal) modal.style.display = 'none';
}

async function salvaConfigBudgetBakers() {
    const input = document.getElementById('input-budgetbakers-token');
    const token = input ? input.value.trim() : '';

    try {
        const res = await fetch('/api/wallet/budgetbakers/config', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ token: token })
        });
        const data = await res.json();
        if (res.ok) {
            alert(data.messaggio || "Token salvato con successo!");
            chiudiModalBudgetBakers();
            caricaStatoBudgetBakers();
        } else {
            alert(data.errore || "Errore durante il salvataggio del token.");
        }
    } catch (e) {
        console.error("Errore salvataggio token BudgetBakers:", e);
        alert("Errore di connessione durante il salvataggio del token.");
    }
}

async function caricaStatoDrivvo() {
    const badge = document.getElementById('settings-drivvo-status-badge');
    const info = document.getElementById('settings-drivvo-info');
    if (!badge || !info) return;
    try {
        const res = await fetch('/api/drivvo/status');
        if (!res.ok) return;
        const data = await res.json();
        const isIt = document.documentElement.lang === 'it';
        badge.innerText = data.configured ? (isIt ? '🟢 Configurato' : '🟢 Configured') : (isIt ? '⚪ Non configurato' : '⚪ Not configured');
        badge.style.backgroundColor = data.configured ? '#d1e7dd' : '#f8d7da';
        badge.style.color = data.configured ? '#0f5132' : '#842029';
        info.innerText = data.configured ? (isIt ? 'Account attivo: ' : 'Active account: ') + data.email : '';
    } catch (e) {
        console.error("Errore verifica stato Drivvo:", e);
    }
}

async function salvaCredenzialiDrivvo() {
    const email = document.getElementById('settings-drivvo-email');
    const password = document.getElementById('settings-drivvo-password');
    try {
        const res = await fetch('/api/drivvo/config', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ email: email.value.trim(), password: password.value })
        });
        const data = await res.json();
        alert(data.messaggio || data.errore);
        if (res.ok) {
            email.value = '';
            password.value = '';
            caricaStatoDrivvo();
        }
    } catch (e) {
        console.error("Errore salvataggio credenziali Drivvo:", e);
        alert("Errore di connessione.");
    }
}

async function salvaBudgetBakersSettingsToken() {
    const input = document.getElementById('settings-bb-token');
    const token = input ? input.value.trim() : '';

    try {
        const res = await fetch('/api/wallet/budgetbakers/config', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ token: token })
        });
        const data = await res.json();
        if (res.ok) {
            alert(data.messaggio || "Token salvato con successo!");
            if (input) input.value = '';
            caricaStatoBudgetBakers();
        } else {
            alert(data.errore || "Errore durante il salvataggio del token.");
        }
    } catch (e) {
        console.error("Errore salvataggio token BudgetBakers da impostazioni:", e);
        alert("Errore di connessione.");
    }
}

async function sincronizzaBudgetBakersMeseScorso() {
    const isIt = document.documentElement.lang === 'it';
    const btn = document.getElementById('btn-sync-budgetbakers');
    const oldText = btn ? btn.innerHTML : '';
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = `⏳ ${isIt ? 'Sincronizzazione in corso...' : 'Syncing...'}`;
    }

    try {
        const res = await fetch('/api/wallet/budgetbakers/sync', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ wallet_id: activeWalletId })
        });
        const data = await res.json();
        if (res.ok) {
            alert(data.messaggio || (isIt ? "Sincronizzazione completata!" : "Sync completed!"));
            await caricaDatiWallet();
        } else {
            alert(data.errore || (isIt ? "Errore durante la sincronizzazione." : "Sync error."));
        }
    } catch (e) {
        console.error("Errore sincronizzazione BudgetBakers:", e);
        alert(isIt ? "Errore di connessione durante la sincronizzazione." : "Connection error during sync.");
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = oldText;
        }
    }
}

function apriModalSyncBudgetBakersCustom() {
    // Calcola mese scorso di default
    const now = new Date();
    const prevMonthDate = new Date(now.getFullYear(), now.getMonth() - 1, 1);
    const lastDayPrevMonth = new Date(now.getFullYear(), now.getMonth(), 0);

    const pad = n => String(n).padStart(2, '0');
    const sDateStr = `${prevMonthDate.getFullYear()}-${pad(prevMonthDate.getMonth() + 1)}-01`;
    const eDateStr = `${lastDayPrevMonth.getFullYear()}-${pad(lastDayPrevMonth.getMonth() + 1)}-${pad(lastDayPrevMonth.getDate())}`;

    const inputStart = document.getElementById('sync-bb-start-date');
    const inputEnd = document.getElementById('sync-bb-end-date');
    if (inputStart && !inputStart.value) inputStart.value = sDateStr;
    if (inputEnd && !inputEnd.value) inputEnd.value = eDateStr;

    const modal = document.getElementById('modal-sync-budgetbakers-custom');
    if (modal) modal.style.display = 'flex';
}

function chiudiModalSyncBudgetBakersCustom() {
    const modal = document.getElementById('modal-sync-budgetbakers-custom');
    if (modal) modal.style.display = 'none';
}

async function eseguiSyncBudgetBakersCustom() {
    const isIt = document.documentElement.lang === 'it';
    const inputStart = document.getElementById('sync-bb-start-date');
    const inputEnd = document.getElementById('sync-bb-end-date');

    const sDate = inputStart ? inputStart.value : '';
    const eDate = inputEnd ? inputEnd.value : '';

    if (!sDate || !eDate) {
        alert(isIt ? "Seleziona entrambe le date di inizio e fine." : "Please select both start and end dates.");
        return;
    }

    chiudiModalSyncBudgetBakersCustom();

    const btn = document.getElementById('btn-sync-budgetbakers');
    const oldText = btn ? btn.innerHTML : '';
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = `⏳ ${isIt ? 'Sincronizzazione in corso...' : 'Syncing...'}`;
    }

    try {
        const res = await fetch('/api/wallet/budgetbakers/sync', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                wallet_id: activeWalletId,
                start_date: sDate,
                end_date: eDate
            })
        });
        const data = await res.json();
        if (res.ok) {
            alert(data.messaggio || (isIt ? "Sincronizzazione completata!" : "Sync completed!"));
            await caricaDatiWallet();
        } else {
            alert(data.errore || (isIt ? "Errore durante la sincronizzazione." : "Sync error."));
        }
    } catch (e) {
        console.error("Errore sync custom BudgetBakers:", e);
        alert(isIt ? "Errore di connessione durante la sincronizzazione." : "Connection error during sync.");
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = oldText;
        }
    }
}

// ==========================================
// TRIGGER AUTOMATICI WALLET -> ALTRI TAB
// ==========================================

let walletTriggersGlobal = [];
let walletTriggersMeta = {};

function apriModalWalletTriggerElement() {
    const modal = document.getElementById('modal-wallet-trigger');
    if (modal) {
        modal.style.display = 'flex';
        modal.style.opacity = '1';
        modal.style.visibility = 'visible';
        modal.style.pointerEvents = 'auto';
    }
}

function chiudiModalWalletTrigger() {
    const modal = document.getElementById('modal-wallet-trigger');
    if (modal) {
        modal.style.display = 'none';
        modal.style.opacity = '0';
        modal.style.visibility = 'hidden';
        modal.style.pointerEvents = 'none';
    }
}

function onTriggerTargetTabChange() {
    const tabEl = document.getElementById('trigger-target-tab');
    if (!tabEl) return;
    const tab = tabEl.value;
    document.querySelectorAll('.target-tab-fields').forEach(el => el.style.display = 'none');
    const activeEl = document.getElementById(`target-fields-${tab}`);
    if (activeEl) activeEl.style.display = 'flex';
}

function popolaDropdownsMetadataTrigger() {
    const isIt = document.documentElement.lang === 'it';

    // 1. Loans
    const loanSel = document.getElementById('trigger-loan-id');
    if (loanSel) {
        loanSel.innerHTML = (walletTriggersMeta.loans && walletTriggersMeta.loans.length > 0)
            ? walletTriggersMeta.loans.map(l => `<option value="${l.id}">${escapeHtml(l.name)}</option>`).join('')
            : `<option value="">${isIt ? 'Nessun prestito configurato' : 'No loans configured'}</option>`;
    }

    // 2. Bills profiles
    const billSel = document.getElementById('trigger-bills-profile');
    if (billSel) {
        billSel.innerHTML = (walletTriggersMeta.bills_profiles && walletTriggersMeta.bills_profiles.length > 0)
            ? walletTriggersMeta.bills_profiles.map(b => `<option value="${b.id}">${escapeHtml(b.name)}</option>`).join('')
            : `<option value="">${isIt ? 'Profilo predefinito' : 'Default profile'}</option>`;
    }

    // 3. Vehicles
    const vehSel = document.getElementById('trigger-vehicle-id');
    if (vehSel) {
        vehSel.innerHTML = (walletTriggersMeta.vehicles && walletTriggersMeta.vehicles.length > 0)
            ? walletTriggersMeta.vehicles.map(v => `<option value="${v.id}">${escapeHtml(v.name)}</option>`).join('')
            : `<option value="">${isIt ? 'Nessun veicolo configurato' : 'No vehicles configured'}</option>`;
    }

    // 4. Pension funds
    const fundSel = document.getElementById('trigger-fund-id');
    if (fundSel) {
        fundSel.innerHTML = (walletTriggersMeta.pension_funds && walletTriggersMeta.pension_funds.length > 0)
            ? walletTriggersMeta.pension_funds.map(f => `<option value="${f.id}">${escapeHtml(f.name)}</option>`).join('')
            : `<option value="">${isIt ? 'Nessun fondo configurato' : 'No funds configured'}</option>`;
    }
}

async function caricaWalletTriggers() {
    const listContainer = document.getElementById('wallet-triggers-list');
    if (!listContainer) return;

    const isIt = document.documentElement.lang === 'it';

    try {
        const res = await fetch('/api/wallet/triggers');
        if (!res.ok) {
            listContainer.innerHTML = `<div style="color: #dc3545; padding: 12px; font-size: 0.9em;">${isIt ? 'Errore nel caricamento dei trigger.' : 'Error loading triggers.'}</div>`;
            return;
        }

        const data = await res.json();
        walletTriggersGlobal = data.triggers || [];
        walletTriggersMeta = data.meta || {};

        if (walletTriggersGlobal.length === 0) {
            listContainer.innerHTML = `
                <div style="text-align: center; color: var(--text-muted); padding: 24px 16px; border: 1px dashed var(--border-color); border-radius: 8px;">
                    <div style="font-size: 1.5em; margin-bottom: 6px;">⚡</div>
                    <div style="font-weight: 600; margin-bottom: 4px;">${isIt ? 'Nessuna regola di trigger configurata' : 'No trigger rules configured'}</div>
                    <div style="font-size: 0.85em;">${isIt ? 'Clicca su "+ Nuova Regola Trigger" per automatizzare le transazioni da Wallet ad altri tab.' : 'Click "+ New Trigger Rule" to automate transactions from Wallet to other tabs.'}</div>
                </div>
            `;
            return;
        }

        let html = '';
        walletTriggersGlobal.forEach(trg => {
            const enabled = trg.enabled !== 0 && trg.enabled !== false;
            
            // Tab icon and title
            let tabBadge = '';
            let targetDetail = '';
            const cfg = trg.target_config || {};

            if (trg.target_tab === 'stipendi') {
                tabBadge = `<span style="background: rgba(13, 110, 253, 0.1); color: #0d6efd; padding: 2px 8px; border-radius: 4px; font-size: 0.75em; font-weight: 700;">💼 ${isIt ? 'Stipendi' : 'Salaries'}</span>`;
                targetDetail = `${isIt ? 'Persona' : 'Person'}: <strong>${escapeHtml(cfg.person_name || 'Assegno Unico')}</strong>`;
            } else if (trg.target_tab === 'prestiti') {
                tabBadge = `<span style="background: rgba(25, 135, 84, 0.1); color: #198754; padding: 2px 8px; border-radius: 4px; font-size: 0.75em; font-weight: 700;">🏦 ${isIt ? 'Prestiti' : 'Loans'}</span>`;
                const loan = (walletTriggersMeta.loans || []).find(l => String(l.id) === String(cfg.loan_id));
                targetDetail = `${isIt ? 'Prestito' : 'Loan'}: <strong>${escapeHtml(loan ? loan.name : (cfg.loan_id || (isIt ? 'Tutti/Predefinito' : 'Default')))}</strong>`;
            } else if (trg.target_tab === 'bollette') {
                tabBadge = `<span style="background: rgba(255, 193, 7, 0.15); color: #b78103; padding: 2px 8px; border-radius: 4px; font-size: 0.75em; font-weight: 700;">💡 ${isIt ? 'Bollette' : 'Bills'}</span>`;
                const catLabels = {
                    electricity: isIt ? 'Luce' : 'Electricity',
                    gas: 'Gas',
                    water: isIt ? 'Acqua' : 'Water',
                    waste: isIt ? 'Spazzatura (TARI)' : 'Waste',
                    ssp: 'GSE SSP',
                    conto_energia: 'GSE Conto Energia',
                    rid: 'GSE RID'
                };
                targetDetail = `${isIt ? 'Categoria' : 'Category'}: <strong>${catLabels[cfg.category] || cfg.category || (isIt ? 'Luce' : 'Electricity')}</strong>`;
            } else if (trg.target_tab === 'veicoli') {
                tabBadge = `<span style="background: rgba(220, 53, 69, 0.1); color: #dc3545; padding: 2px 8px; border-radius: 4px; font-size: 0.75em; font-weight: 700;">🚗 ${isIt ? 'Veicoli' : 'Vehicles'}</span>`;
                const vehicle = (walletTriggersMeta.vehicles || []).find(v => String(v.id) === String(cfg.vehicle_id));
                const actLabels = {
                    expense: isIt ? 'Spesa' : 'Expense',
                    refuel: isIt ? 'Rifornimento' : 'Refuel',
                    service: isIt ? 'Manutenzione' : 'Maintenance'
                };
                targetDetail = `${isIt ? 'Veicolo' : 'Vehicle'}: <strong>${escapeHtml(vehicle ? vehicle.name : (isIt ? 'Predefinito' : 'Default'))}</strong> (${actLabels[cfg.activity_type] || (isIt ? 'Spesa' : 'Expense')})`;
            } else if (trg.target_tab === 'fondopensione') {
                tabBadge = `<span style="background: rgba(111, 66, 193, 0.1); color: #6f42c1; padding: 2px 8px; border-radius: 4px; font-size: 0.75em; font-weight: 700;">🛡️ ${isIt ? 'Fondo Pensione' : 'Pension Fund'}</span>`;
                const fund = (walletTriggersMeta.pension_funds || []).find(f => String(f.id) === String(cfg.fund_id));
                targetDetail = `${isIt ? 'Fondo' : 'Fund'}: <strong>${escapeHtml(fund ? fund.name : (isIt ? 'Predefinito' : 'Default'))}</strong>`;
            }

            // Field and condition labels
            const fieldLabels = {
                any: isIt ? 'Qualsiasi campo' : 'Any field',
                note: isIt ? 'Causale / Nota' : 'Description / Note',
                category: isIt ? 'Categoria' : 'Category',
                account: isIt ? 'Conto' : 'Account'
            };
            const opLabels = {
                contains: isIt ? 'contiene' : 'contains',
                exact: isIt ? 'è uguale a' : 'equals',
                starts_with: isIt ? 'inizia con' : 'starts with',
                regex: 'regex'
            };

            const fieldName = fieldLabels[trg.source_field] || trg.source_field;
            const opName = opLabels[trg.match_operator] || trg.match_operator;

            html += `
                <div style="display: flex; align-items: center; justify-content: space-between; padding: 14px 16px; background: var(--bg-app); border: 1px solid var(--border-color); border-radius: 8px; gap: 12px; flex-wrap: wrap; opacity: ${enabled ? '1' : '0.6'};">
                    <div style="display: flex; flex-direction: column; gap: 6px; flex: 1; min-width: 260px;">
                        <div style="display: flex; align-items: center; gap: 8px;">
                            <span style="font-weight: 700; color: var(--text-primary); font-size: 0.95em;">${escapeHtml(trg.name)}</span>
                            ${tabBadge}
                        </div>
                        <div style="font-size: 0.82em; color: var(--text-secondary); display: flex; align-items: center; gap: 6px; flex-wrap: wrap;">
                            <span>🔍 ${isIt ? 'Se' : 'If'} <strong>${fieldName}</strong> ${opName} <code style="background: var(--bg-card); padding: 2px 6px; border-radius: 4px; border: 1px solid var(--border-color); font-weight: 600; color: var(--primary-color);">${escapeHtml(trg.match_value)}</code></span>
                            <span>➔</span>
                            <span>🎯 ${targetDetail}</span>
                        </div>
                    </div>

                    <div style="display: flex; align-items: center; gap: 10px;">
                        <label style="display: flex; align-items: center; cursor: pointer;" title="${isIt ? (enabled ? 'Disabilita regola' : 'Abilita regola') : (enabled ? 'Disable rule' : 'Enable rule')}">
                            <input type="checkbox" ${enabled ? 'checked' : ''} onchange="window.toggleWalletTrigger(${trg.id}, this.checked)" style="width: 18px; height: 18px; cursor: pointer; accent-color: var(--primary-color);">
                        </label>
                        <button type="button" onclick="window.apriModalModificaTrigger(${trg.id})" style="background: none; border: 1px solid var(--border-color); border-radius: 6px; padding: 5px 9px; cursor: pointer; color: var(--text-primary); font-size: 0.85em;" title="${isIt ? 'Modifica' : 'Edit'}">✏️</button>
                        <button type="button" onclick="window.eliminaWalletTrigger(${trg.id})" style="background: none; border: 1px solid var(--border-color); border-radius: 6px; padding: 5px 9px; cursor: pointer; color: #dc3545; font-size: 0.85em;" title="${isIt ? 'Elimina' : 'Delete'}">🗑️</button>
                    </div>
                </div>
            `;
        });

        listContainer.innerHTML = html;
    } catch (e) {
        console.error("Errore caricamento trigger wallet:", e);
        listContainer.innerHTML = `<div style="color: #dc3545; padding: 12px; font-size: 0.9em;">${isIt ? 'Errore di connessione.' : 'Connection error.'}</div>`;
    }
}

async function apriModalNuovoTrigger() {
    const isIt = document.documentElement.lang === 'it';
    const titleEl = document.getElementById('modal-wallet-trigger-title');
    if (titleEl) titleEl.innerText = isIt ? 'Nuova Regola Trigger Wallet' : 'New Wallet Trigger Rule';
    
    document.getElementById('trigger-id').value = '';
    document.getElementById('trigger-name').value = '';
    document.getElementById('trigger-source-field').value = 'any';
    document.getElementById('trigger-match-operator').value = 'contains';
    document.getElementById('trigger-match-value').value = '';
    document.getElementById('trigger-target-tab').value = 'stipendi';
    const stipPerson = document.getElementById('trigger-stip-person');
    if (stipPerson) stipPerson.value = 'Assegno Unico';
    const trigEnabled = document.getElementById('trigger-enabled');
    if (trigEnabled) trigEnabled.checked = true;

    if (!walletTriggersMeta || Object.keys(walletTriggersMeta).length === 0) {
        await caricaWalletTriggers();
    }

    popolaDropdownsMetadataTrigger();
    onTriggerTargetTabChange();
    apriModalWalletTriggerElement();
}

async function apriModalModificaTrigger(id) {
    if (!walletTriggersGlobal || walletTriggersGlobal.length === 0) {
        await caricaWalletTriggers();
    }
    const trg = walletTriggersGlobal.find(t => String(t.id) === String(id));
    if (!trg) {
        console.error("Trigger non trovato per modifica ID:", id);
        return;
    }

    const isIt = document.documentElement.lang === 'it';
    const titleEl = document.getElementById('modal-wallet-trigger-title');
    if (titleEl) titleEl.innerText = isIt ? 'Modifica Regola Trigger' : 'Edit Trigger Rule';

    document.getElementById('trigger-id').value = trg.id;
    document.getElementById('trigger-name').value = trg.name || '';
    document.getElementById('trigger-source-field').value = trg.source_field || 'any';
    document.getElementById('trigger-match-operator').value = trg.match_operator || 'contains';
    document.getElementById('trigger-match-value').value = trg.match_value || '';
    document.getElementById('trigger-target-tab').value = trg.target_tab || 'stipendi';
    const trigEnabled = document.getElementById('trigger-enabled');
    if (trigEnabled) trigEnabled.checked = trg.enabled !== 0 && trg.enabled !== false;

    popolaDropdownsMetadataTrigger();

    const cfg = trg.target_config || {};
    if (trg.target_tab === 'stipendi') {
        const stipP = document.getElementById('trigger-stip-person');
        if (stipP) stipP.value = cfg.person_name || 'Assegno Unico';
    } else if (trg.target_tab === 'prestiti') {
        const loanEl = document.getElementById('trigger-loan-id');
        if (loanEl && cfg.loan_id) loanEl.value = cfg.loan_id;
    } else if (trg.target_tab === 'bollette') {
        const bpEl = document.getElementById('trigger-bills-profile');
        if (bpEl && cfg.bills_id) bpEl.value = cfg.bills_id;
        const bcEl = document.getElementById('trigger-bills-category');
        if (bcEl && cfg.category) bcEl.value = cfg.category;
    } else if (trg.target_tab === 'veicoli') {
        const vehEl = document.getElementById('trigger-vehicle-id');
        if (vehEl && cfg.vehicle_id) vehEl.value = cfg.vehicle_id;
        const vtEl = document.getElementById('trigger-vehicle-type');
        if (vtEl && cfg.activity_type) vtEl.value = cfg.activity_type;
    } else if (trg.target_tab === 'fondopensione') {
        const fundEl = document.getElementById('trigger-fund-id');
        if (fundEl && cfg.fund_id) fundEl.value = cfg.fund_id;
        const fctEl = document.getElementById('trigger-fund-contrib-type');
        if (fctEl && cfg.contrib_type) fctEl.value = cfg.contrib_type;
    }

    onTriggerTargetTabChange();
    apriModalWalletTriggerElement();
}

async function salvaWalletTrigger(event) {
    if (event) event.preventDefault();
    const isIt = document.documentElement.lang === 'it';

    const triggerId = document.getElementById('trigger-id').value;
    const name = document.getElementById('trigger-name').value.trim();
    const sourceField = document.getElementById('trigger-source-field').value;
    const matchOperator = document.getElementById('trigger-match-operator').value;
    const matchValue = document.getElementById('trigger-match-value').value.trim();
    const targetTab = document.getElementById('trigger-target-tab').value;
    const enabled = document.getElementById('trigger-enabled').checked;

    if (!name || !matchValue || !targetTab) {
        alert(isIt ? 'Compila tutti i campi obbligatori.' : 'Please fill all required fields.');
        return;
    }

    const targetConfig = {};
    if (targetTab === 'stipendi') {
        targetConfig.person_name = document.getElementById('trigger-stip-person').value.trim() || 'Assegno Unico';
    } else if (targetTab === 'prestiti') {
        targetConfig.loan_id = document.getElementById('trigger-loan-id').value;
        targetConfig.payment_type = 'regular';
    } else if (targetTab === 'bollette') {
        targetConfig.bills_id = document.getElementById('trigger-bills-profile').value;
        targetConfig.category = document.getElementById('trigger-bills-category').value;
    } else if (targetTab === 'veicoli') {
        targetConfig.vehicle_id = document.getElementById('trigger-vehicle-id').value;
        targetConfig.activity_type = document.getElementById('trigger-vehicle-type').value;
    } else if (targetTab === 'fondopensione') {
        targetConfig.fund_id = document.getElementById('trigger-fund-id').value;
        targetConfig.contrib_type = document.getElementById('trigger-fund-contrib-type').value;
    }

    const payload = {
        name: name,
        source_field: sourceField,
        match_operator: matchOperator,
        match_value: matchValue,
        target_tab: targetTab,
        target_config: targetConfig,
        enabled: enabled
    };

    try {
        const url = triggerId ? `/api/wallet/triggers/${triggerId}` : '/api/wallet/triggers';
        const method = triggerId ? 'PUT' : 'POST';

        const res = await fetch(url, {
            method: method,
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload)
        });

        const data = await res.json();
        if (res.ok) {
            chiudiModalWalletTrigger();
            await caricaWalletTriggers();
        } else {
            alert(data.errore || (isIt ? 'Errore durante il salvataggio della regola.' : 'Error saving trigger rule.'));
        }
    } catch (e) {
        console.error("Errore salvataggio trigger wallet:", e);
        alert(isIt ? 'Errore di connessione durante il salvataggio.' : 'Connection error while saving.');
    }
}

async function toggleWalletTrigger(id, enabled) {
    const isIt = document.documentElement.lang === 'it';
    try {
        const res = await fetch(`/api/wallet/triggers/${id}`, {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ enabled: enabled })
        });
        if (res.ok) {
            await caricaWalletTriggers();
        } else {
            alert(isIt ? 'Errore durante l\'aggiornamento dello stato.' : 'Error updating status.');
            await caricaWalletTriggers();
        }
    } catch (e) {
        console.error("Errore toggle trigger:", e);
    }
}

async function eliminaWalletTrigger(id) {
    const isIt = document.documentElement.lang === 'it';
    if (!confirm(isIt ? 'Sei sicuro di voler eliminare questa regola di trigger?' : 'Are you sure you want to delete this trigger rule?')) {
        return;
    }

    try {
        const res = await fetch(`/api/wallet/triggers/${id}`, {
            method: 'DELETE'
        });
        if (res.ok) {
            await caricaWalletTriggers();
        } else {
            const data = await res.json();
            alert(data.errore || (isIt ? 'Errore durante l\'eliminazione.' : 'Error during deletion.'));
        }
    } catch (e) {
        console.error("Errore eliminazione trigger:", e);
        alert(isIt ? 'Errore di connessione durante l\'eliminazione.' : 'Connection error during deletion.');
    }
}

async function applicaTuttiTriggersWallet() {
    const isIt = document.documentElement.lang === 'it';
    const btn = document.getElementById('btn-apply-triggers');
    const oldText = btn ? btn.innerHTML : '';
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = `⏳ ${isIt ? 'Applicazione in corso...' : 'Applying...'}`;
    }

    try {
        const res = await fetch('/api/wallet/triggers/apply', {
            method: 'POST'
        });
        const data = await res.json();
        if (res.ok) {
            alert(data.messaggio || (isIt ? `Triggers applicati: ${data.applied} azioni elaborate!` : `Triggers applied: ${data.applied} actions processed!`));
        } else {
            alert(data.errore || (isIt ? 'Errore durante l\'applicazione dei trigger.' : 'Error applying triggers.'));
        }
    } catch (e) {
        console.error("Errore applicazione triggers wallet:", e);
        alert(isIt ? 'Errore di connessione.' : 'Connection error.');
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = oldText;
        }
    }
}

// Global window bindings
window.caricaWalletTriggers = caricaWalletTriggers;
window.apriModalNuovoTrigger = apriModalNuovoTrigger;
window.apriModalModificaTrigger = apriModalModificaTrigger;
window.chiudiModalWalletTrigger = chiudiModalWalletTrigger;
window.salvaWalletTrigger = salvaWalletTrigger;
window.eliminaWalletTrigger = eliminaWalletTrigger;
window.toggleWalletTrigger = toggleWalletTrigger;
window.applicaTuttiTriggersWallet = applicaTuttiTriggersWallet;
window.onTriggerTargetTabChange = onTriggerTargetTabChange;

// --- RESOCONTO FINANZIARIO ANNUALE ---
window.anteprimaResocontoAnnuale = function() {
    const yearSelect = document.getElementById('settings-report-year');
    const year = yearSelect ? yearSelect.value : new Date().getFullYear();
    window.open(`/api/reports/annual/preview?year=${year}`, '_blank');
};

window.inviaTestResocontoAnnuale = async function() {
    const isIt = document.documentElement.lang === 'it';
    const yearSelect = document.getElementById('settings-report-year');
    const emailInput = document.getElementById('settings-report-email');
    const statusSpan = document.getElementById('settings-report-status');
    const btn = document.getElementById('btn-send-annual-report');

    const year = yearSelect ? yearSelect.value : new Date().getFullYear();
    const email = emailInput ? emailInput.value.trim() : '';

    const oldText = btn ? btn.innerHTML : '';
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = `⏳ ${isIt ? 'Invio in corso...' : 'Sending...'}`;
    }
    if (statusSpan) {
        statusSpan.style.display = 'inline';
        statusSpan.style.color = '#64748b';
        statusSpan.textContent = isIt ? 'Invio email in corso...' : 'Sending email...';
    }

    try {
        const res = await fetch('/api/reports/annual/test', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ year: parseInt(year), email: email })
        });
        const data = await res.json();
        if (res.ok && data.success) {
            if (statusSpan) {
                statusSpan.style.color = '#10b981';
                statusSpan.textContent = `✓ ${data.message || (isIt ? 'Email inviata con successo!' : 'Email sent successfully!')}`;
            }
        } else {
            if (statusSpan) {
                statusSpan.style.color = '#ef4444';
                statusSpan.textContent = `✗ ${data.errore || (isIt ? 'Errore durante l\'invio' : 'Error sending email')}`;
            }
        }
    } catch (e) {
        console.error("Errore invio resoconto annuale:", e);
        if (statusSpan) {
            statusSpan.style.color = '#ef4444';
            statusSpan.textContent = `✗ ${isIt ? 'Errore di connessione' : 'Connection error'}`;
        }
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = oldText || `✉️ ${isIt ? 'Invia Email di Test' : 'Send Test Email'}`;
        }
    }
};

// --- IMPOSTAZIONI NOTIFICHE EMAIL & SCHEDULAZIONI ---
window.caricaImpostazioniNotificheEmail = async function() {
    try {
        const res = await fetch('/api/settings/notifications');
        if (res.ok) {
            const data = await res.json();
            const defEmail = data.default_email || '';

            const annualInput = document.getElementById('settings-email-annual-report');
            if (annualInput) {
                annualInput.value = data.annual_report_email || '';
                if (defEmail) annualInput.placeholder = defEmail;
            }

            const vehicleRemindersInput = document.getElementById('settings-email-vehicle-reminders');
            if (vehicleRemindersInput) {
                vehicleRemindersInput.value = data.vehicle_reminders_email || '';
                if (defEmail) vehicleRemindersInput.placeholder = defEmail;
            }

            const vehicleRecallsInput = document.getElementById('settings-email-vehicle-recalls');
            if (vehicleRecallsInput) {
                vehicleRecallsInput.value = data.vehicle_recalls_email || '';
                if (defEmail) vehicleRecallsInput.placeholder = defEmail;
            }

            // Sincronizza anche l'input di test del Resoconto Annuale nella Card 5
            const reportEmailInput = document.getElementById('settings-report-email');
            if (reportEmailInput) {
                reportEmailInput.value = data.annual_report_email || defEmail;
            }
        }
    } catch (e) {
        console.warn("Impossibile caricare impostazioni notifiche email:", e);
    }
};

window.salvaImpostazioniNotificheEmail = async function(event) {
    if (event) event.preventDefault();
    const isIt = document.documentElement.lang === 'it';
    const statusSpan = document.getElementById('settings-notifications-status');
    const btn = document.getElementById('btn-save-notifications');

    const annualEmail = (document.getElementById('settings-email-annual-report')?.value || '').trim();
    const remindersEmail = (document.getElementById('settings-email-vehicle-reminders')?.value || '').trim();
    const recallsEmail = (document.getElementById('settings-email-vehicle-recalls')?.value || '').trim();

    const oldText = btn ? btn.innerHTML : '';
    if (btn) {
        btn.disabled = true;
        btn.innerHTML = `⏳ ${isIt ? 'Salvataggio...' : 'Saving...'}`;
    }
    if (statusSpan) {
        statusSpan.style.display = 'inline';
        statusSpan.style.color = '#64748b';
        statusSpan.textContent = isIt ? 'Salvataggio in corso...' : 'Saving...';
    }

    try {
        const res = await fetch('/api/settings/notifications', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                annual_report_email: annualEmail,
                vehicle_reminders_email: remindersEmail,
                vehicle_recalls_email: recallsEmail
            })
        });
        const data = await res.json();
        if (res.ok && data.success) {
            if (statusSpan) {
                statusSpan.style.color = '#10b981';
                statusSpan.textContent = `✓ ${data.messaggio || (isIt ? 'Impostazioni email salvate!' : 'Email settings saved!')}`;
                setTimeout(() => { if (statusSpan) statusSpan.style.display = 'none'; }, 4000);
            }
            // Aggiorna anche l'input nella Card 5 del Resoconto Annuale
            const reportEmailInput = document.getElementById('settings-report-email');
            if (reportEmailInput && annualEmail) {
                reportEmailInput.value = annualEmail;
            }
        } else {
            if (statusSpan) {
                statusSpan.style.color = '#ef4444';
                statusSpan.textContent = `✗ ${data.errore || (isIt ? 'Errore durante il salvataggio' : 'Error saving')}`;
            }
        }
    } catch (e) {
        console.error("Errore salvataggio notifiche:", e);
        if (statusSpan) {
            statusSpan.style.color = '#ef4444';
            statusSpan.textContent = `✗ ${isIt ? 'Errore di connessione' : 'Connection error'}`;
        }
    } finally {
        if (btn) {
            btn.disabled = false;
            btn.innerHTML = oldText || `💾 ${isIt ? 'Salva Preferenze Email' : 'Save Notification Emails'}`;
        }
    }
};

// ==========================================================================
// ASSISTENTE AI PER TAB & CHAT CONTESTUALE
// ==========================================================================

window.AiChatState = {
    activeContext: 'vehicles',
    history: [],
    isLoading: false,
    useSqlTool: false
};

window.toggleAiSqlMode = function(enabled) {
    window.AiChatState.useSqlTool = !!enabled;
};

const AI_SUGGESTIONS_MAP = {
    vehicles: [
        "Quanto ho speso in veicoli lo scorso mese?",
        "Quanto ho speso in carburante nel 2026?",
        "Quali promemoria o scadenze ho in arrivo?",
        "Qual è il veicolo con più costi quest'anno?"
    ],
    wallet: [
        "Quali sono le categorie con più uscite questo mese?",
        "Quanto ho risparmiato nel 2026?",
        "Qual è il saldo complessivo dei miei conti?",
        "Confronta le spese tra questo mese e lo scorso mese"
    ],
    bills: [
        "Come sono variate le bollette di luce e gas negli ultimi mesi?",
        "Quanto ho prodotto con il fotovoltaico quest'anno?",
        "Qual è stata la spesa totale per l'energia nell'ultimo anno?",
        "Quali sono i consumi medi mensili di energia?"
    ],
    investments: [
        "Qual è il valore totale e il guadagno del mio portafoglio?",
        "Com'è bilanciata la mia asset allocation attuale?",
        "Quali titoli stanno registrando la miglior performance?",
        "Quanto capitale complessivo ho investito?"
    ],
    loans: [
        "A quanto ammonta il debito residuo e la rata mensile?",
        "Quante rate ho già pagato e quante ne mancano?",
        "Qual è il tasso di interesse applicato al mio finanziamento?",
        "Quando terminerà il piano di ammortamento?"
    ],
    salaries: [
        "Qual è stata la mia retribuzione netta media negli ultimi mesi?",
        "A quanto ammontano le entrate complessive da lavoro quest'anno?",
        "Ho ricevuto premi di produzione o 13a recentemente?",
        "Come varia il netto rispetto al lordo dei cedolini?"
    ],
    pension: [
        "Quanto ho versato al fondo pensione quest'anno?",
        "A che punto sono rispetto al tetto di deducibilità fiscale di quest'anno?",
        "Qual è la suddivisione tra quota lavoratore, azienda e TFR?",
        "Qual è il controvalore totale maturato?"
    ],
    partitaiva: [
        "A che punto sono rispetto alla soglia dei ricavi?",
        "Quanto ho incassato quest'anno e quanto resta da incassare?",
        "Qual è la stima di imposta e contributi per quest'anno?",
        "Quanto dovrei ancora accantonare per coprire il carico fiscale?"
    ],
    all: [
        "Fammi una sintesi della mia situazione finanziaria complessiva",
        "Quanto ho speso complessivamente nell'ultimo mese tra tutte le categorie?",
        "Qual è il bilancio generale tra entrate, spese e risparmio?",
        "Quali scadenze imminenti ho tra veicoli e debiti?"
    ]
};

function formatAiMarkdown(text) {
    if (!text) return "";
    let s = text
        .replace(/&/g, "&amp;")
        .replace(/</g, "&lt;")
        .replace(/>/g, "&gt;");

    // Headers
    s = s.replace(/^### (.*$)/gim, '<h5 style="margin: 8px 0 4px; color: #1e293b; font-weight: 700;">$1</h5>');
    s = s.replace(/^## (.*$)/gim, '<h4 style="margin: 10px 0 6px; color: #0f172a; font-weight: 800;">$1</h4>');
    s = s.replace(/^# (.*$)/gim, '<h3 style="margin: 12px 0 8px; color: #0f172a; font-weight: 800;">$1</h3>');

    // Bold & Italic
    s = s.replace(/\*\*(.*?)\*\*/g, '<strong>$1</strong>');
    s = s.replace(/\*(.*?)\*/g, '<em>$1</em>');

    // Inline code
    s = s.replace(/`([^`]+)`/g, '<code style="background: #f1f5f9; padding: 2px 4px; border-radius: 4px; font-size: 0.9em;">$1</code>');

    // Line items / lists
    const lines = s.split('\n');
    let inList = false;
    const output = [];

    for (let i = 0; i < lines.length; i++) {
        const line = lines[i];
        const listMatch = line.match(/^\s*[-•*]\s+(.*)/);
        if (listMatch) {
            if (!inList) {
                output.push('<ul style="margin: 6px 0; padding-left: 20px;">');
                inList = true;
            }
            output.push(`<li>${listMatch[1]}</li>`);
        } else {
            if (inList) {
                output.push('</ul>');
                inList = false;
            }
            if (line.trim().length > 0) {
                output.push(`<p style="margin: 4px 0;">${line}</p>`);
            }
        }
    }
    if (inList) {
        output.push('</ul>');
    }

    return output.join('');
}

function renderAiSuggestions(context) {
    const container = document.getElementById('ai-chat-suggestions');
    if (!container) return;
    container.innerHTML = '';
    const suggestions = AI_SUGGESTIONS_MAP[context] || AI_SUGGESTIONS_MAP.all || [];

    suggestions.forEach(text => {
        const chip = document.createElement('button');
        chip.type = 'button';
        chip.className = 'ai-suggestion-chip';
        chip.textContent = text;
        chip.onclick = () => {
            const input = document.getElementById('ai-chat-input');
            if (input) {
                input.value = text;
                window.inviaDomandaAiForm();
            }
        };
        container.appendChild(chip);
    });
}

async function aggiornaBadgeProviderAiModal() {
    const badge = document.getElementById('ai-chat-model-badge');
    if (!badge) return;
    try {
        const res = await fetch('/api/settings/ai_provider');
        if (res.ok) {
            const data = await res.json();
            const pName = data.current_provider === 'openrouter' ? 'OpenRouter' : 'Google Gemini';
            badge.textContent = `⚡ ${pName}`;
        }
    } catch (e) {
        console.error("Errore aggiornamento badge modal AI:", e);
    }
}

window.apriModalAiChat = function(tabName) {
    const modal = document.getElementById('modal-ask-ai');
    if (!modal) return;

    let targetTab = (tabName || 'vehicles').toLowerCase();
    if (targetTab === 'tab-veicoli' || targetTab === 'vehicles') targetTab = 'vehicles';
    else if (targetTab === 'tab-wallet' || targetTab === 'wallet') targetTab = 'wallet';
    else if (targetTab === 'tab-bollette' || targetTab === 'bills') targetTab = 'bills';
    else if (targetTab === 'tab-investimenti' || targetTab === 'investments') targetTab = 'investments';
    else if (targetTab === 'tab-prestiti' || targetTab === 'loans') targetTab = 'loans';
    else if (targetTab === 'tab-stipendi' || targetTab === 'salaries') targetTab = 'salaries';
    else if (targetTab === 'tab-fondopensione' || targetTab === 'pension') targetTab = 'pension';
    else if (targetTab === 'tab-partitaiva' || targetTab === 'partitaiva' || targetTab === 'piva') targetTab = 'partitaiva';
    else targetTab = 'all';

    window.AiChatState.activeContext = targetTab;

    const select = document.getElementById('ai-chat-context-select');
    if (select) select.value = targetTab;

    renderAiSuggestions(targetTab);
    aggiornaBadgeProviderAiModal();

    modal.style.display = 'flex';
    const input = document.getElementById('ai-chat-input');
    if (input) {
        setTimeout(() => input.focus(), 150);
    }
};

window.chiudiModalAiChat = function() {
    const modal = document.getElementById('modal-ask-ai');
    if (modal) modal.style.display = 'none';
};

window.cambiaContestoAiChat = function(newContext) {
    window.AiChatState.activeContext = newContext;
    renderAiSuggestions(newContext);
};

window.svuotaChatAi = function() {
    window.AiChatState.history = [];
    const container = document.getElementById('ai-chat-messages');
    if (container) {
        container.innerHTML = `
            <div class="ai-welcome-box">
                <div class="ai-welcome-icon">🤖</div>
                <div class="ai-welcome-text">
                    <h4>${document.documentElement.lang === 'it' ? 'Conversazione azzerata.' : 'Conversation cleared.'}</h4>
                    <p>${document.documentElement.lang === 'it' ? 'Fammi una nuova domanda sui tuoi dati o scegli un suggerimento sopra.' : 'Ask a new question about your data or pick a suggestion above.'}</p>
                </div>
            </div>
        `;
    }
};

window.gestisciInvioAiChat = function(event) {
    if (event.key === 'Enter' && !event.shiftKey) {
        event.preventDefault();
        window.inviaDomandaAiForm();
    }
};

window.inviaDomandaAiForm = async function(event) {
    if (event) event.preventDefault();
    if (window.AiChatState.isLoading) return;

    const input = document.getElementById('ai-chat-input');
    if (!input) return;
    const promptText = input.value.trim();
    if (!promptText) return;

    // Reset input
    input.value = '';

    const messagesContainer = document.getElementById('ai-chat-messages');
    const typingIndicator = document.getElementById('ai-chat-typing');
    const sendBtn = document.getElementById('ai-chat-send-btn');

    // Rimuovi welcome box iniziale se presente
    const welcome = messagesContainer.querySelector('.ai-welcome-box');
    if (welcome) welcome.remove();

    // 1. Aggiungi bolla utente
    const userRow = document.createElement('div');
    userRow.className = 'ai-msg-row user';
    userRow.innerHTML = `
        <div class="ai-msg-avatar user">👤</div>
        <div class="ai-msg-bubble user">${promptText.replace(/</g, "&lt;").replace(/>/g, "&gt;")}</div>
    `;
    messagesContainer.appendChild(userRow);
    messagesContainer.scrollTop = messagesContainer.scrollHeight;

    // Aggiungi a cronologia
    window.AiChatState.history.push({ role: 'user', content: promptText });

    // 2. Stato di caricamento
    window.AiChatState.isLoading = true;
    if (sendBtn) sendBtn.disabled = true;
    if (typingIndicator) typingIndicator.style.display = 'flex';
    messagesContainer.scrollTop = messagesContainer.scrollHeight;

    const controller = new AbortController();
    const timeoutId = setTimeout(() => controller.abort(), 60000);

    try {
        const response = await fetch('/api/ai/ask', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                tab: window.AiChatState.activeContext,
                prompt: promptText,
                history: window.AiChatState.history,
                use_sql_tool: window.AiChatState.useSqlTool
            }),
            signal: controller.signal
        });

        const data = await response.json();

        if (typingIndicator) typingIndicator.style.display = 'none';

        if (response.ok && data.success) {
            const assistantRow = document.createElement('div');
            assistantRow.className = 'ai-msg-row assistant';
            const metaInfo = data.model ? `<div class="ai-msg-meta">${data.provider === 'openrouter' ? 'OpenRouter' : 'Gemini'} • ${data.model}</div>` : '';
            assistantRow.innerHTML = `
                <div class="ai-msg-avatar assistant">🤖</div>
                <div class="ai-msg-bubble assistant">
                    ${formatAiMarkdown(data.reply)}
                    ${metaInfo}
                </div>
            `;
            messagesContainer.appendChild(assistantRow);
            window.AiChatState.history.push({ role: 'assistant', content: data.reply });
        } else {
            const errRow = document.createElement('div');
            errRow.className = 'ai-msg-row assistant';
            errRow.innerHTML = `
                <div class="ai-msg-avatar assistant" style="background: #ef4444;">⚠️</div>
                <div class="ai-msg-bubble assistant" style="border-color: #fca5a5; background: #fef2f2; color: #991b1b;">
                    ${data.errore || (document.documentElement.lang === 'it' ? 'Si è verificato un errore durante la richiesta.' : 'An error occurred during the request.')}
                </div>
            `;
            messagesContainer.appendChild(errRow);
        }
    } catch (err) {
        console.error("Errore fetch /api/ai/ask:", err);
        if (typingIndicator) typingIndicator.style.display = 'none';
        const isTimeout = err.name === 'AbortError';
        let errMessage;
        if (isTimeout) {
            errMessage = document.documentElement.lang === 'it'
                ? "L'assistente non ha risposto entro 60 secondi. Riprova."
                : "The assistant did not respond within 60 seconds. Please try again.";
        } else {
            errMessage = document.documentElement.lang === 'it'
                ? 'Errore di connessione al server.'
                : 'Network error communicating with the server.';
        }
        const errRow = document.createElement('div');
        errRow.className = 'ai-msg-row assistant';
        errRow.innerHTML = `
            <div class="ai-msg-avatar assistant" style="background: #ef4444;">⚠️</div>
            <div class="ai-msg-bubble assistant" style="border-color: #fca5a5; background: #fef2f2; color: #991b1b;">
                ${errMessage}
            </div>
        `;
        messagesContainer.appendChild(errRow);
    } finally {
        clearTimeout(timeoutId);
        window.AiChatState.isLoading = false;
        if (sendBtn) sendBtn.disabled = false;
        messagesContainer.scrollTop = messagesContainer.scrollHeight;
        if (input) input.focus();
    }
};

// Chiudi modale cliccando fuori dalla scheda
document.addEventListener('click', function(e) {
    const modal = document.getElementById('modal-ask-ai');
    if (modal && modal.style.display === 'flex' && e.target === modal) {
        window.chiudiModalAiChat();
    }
});



// ═══════════════════════════════════════════════════════════════════════════════
// WALLET EVENTS – CRUD & CHART PLUGIN
// ═══════════════════════════════════════════════════════════════════════════════

async function caricaWalletEvents() {
    if (!activeWalletId) { walletEvents = []; return; }
    try {
        const res = await fetch(`/api/wallets/${activeWalletId}/events`);
        walletEvents = res.ok ? await res.json() : [];
    } catch (e) {
        console.error("Errore caricamento wallet events:", e);
        walletEvents = [];
    }
}

function createWalletEventsChartPlugin(events, chartLabels) {
    return {
        id: 'walletEventsPlugin',
        afterDraw(chart) {
            if (!events || events.length === 0) return;
            const labels = chart.data.labels;
            if (!labels || labels.length === 0) return;
            const chartArea = chart.chartArea;
            if (!chartArea) return;
            const ctx = chart.ctx;

            // Match events to chart labels by YYYY-MM prefix
            const matched = [];
            events.forEach(evt => {
                if (!evt.event_date) return;
                const evtMonth = evt.event_date.substring(0, 7);
                // Labels can be YYYY-MM or YYYY-MM-DD – match by substring
                for (let i = 0; i < labels.length; i++) {
                    if ((labels[i] || '').substring(0, 7) === evtMonth) {
                        matched.push({ ...evt, labelIdx: i });
                        break;
                    }
                }
            });

            if (matched.length === 0) return;
            matched.sort((a, b) => a.labelIdx - b.labelIdx || (a.event_date || '').localeCompare(b.event_date || ''));

            const byIdx = {};
            matched.forEach(evt => {
                if (!byIdx[evt.labelIdx]) byIdx[evt.labelIdx] = [];
                byIdx[evt.labelIdx].push(evt);
            });

            ctx.save();

            Object.keys(byIdx).forEach(idxStr => {
                const idx = parseInt(idxStr, 10);
                const xPos = chart.scales.x.getPixelForValue(idx);
                if (xPos < chartArea.left - 2 || xPos > chartArea.right + 2) return;

                // Vertical dashed line
                ctx.save();
                ctx.beginPath();
                ctx.setLineDash([5, 4]);
                ctx.strokeStyle = '#e11d48';
                ctx.lineWidth = 1.5;
                ctx.moveTo(xPos, chartArea.top);
                ctx.lineTo(xPos, chartArea.bottom);
                ctx.stroke();

                // Pin dot
                ctx.fillStyle = '#e11d48';
                ctx.beginPath();
                ctx.arc(xPos, chartArea.top, 3, 0, Math.PI * 2);
                ctx.fill();
                ctx.restore();

                // Draw badges
                const evtsHere = byIdx[idxStr];
                evtsHere.forEach((evt, stackIdx) => {
                    const titleText = evt.title || '';
                    ctx.font = '600 10px -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif';
                    const maxTextWidth = 120;
                    let displayText = titleText;
                    if (ctx.measureText(displayText).width > maxTextWidth) {
                        while (displayText.length > 3 && ctx.measureText(displayText + '…').width > maxTextWidth) {
                            displayText = displayText.slice(0, -1);
                        }
                        displayText += '…';
                    }
                    const displayWidth = ctx.measureText(displayText).width;
                    const badgeWidth = displayWidth + 14;
                    const badgeHeight = 18;

                    let badgeX = xPos - badgeWidth / 2;
                    if (badgeX < chartArea.left + 2) badgeX = chartArea.left + 2;
                    if (badgeX + badgeWidth > chartArea.right - 2) badgeX = chartArea.right - 2 - badgeWidth;

                    const badgeY = chartArea.top + 4 + stackIdx * 21;

                    ctx.save();
                    ctx.fillStyle = 'rgba(225, 29, 72, 0.92)';
                    ctx.shadowColor = 'rgba(0, 0, 0, 0.2)';
                    ctx.shadowBlur = 4;
                    ctx.shadowOffsetY = 1;
                    ctx.beginPath();
                    if (typeof ctx.roundRect === 'function') {
                        ctx.roundRect(badgeX, badgeY, badgeWidth, badgeHeight, 4);
                    } else {
                        ctx.rect(badgeX, badgeY, badgeWidth, badgeHeight);
                    }
                    ctx.fill();

                    ctx.shadowColor = 'transparent';
                    ctx.fillStyle = '#ffffff';
                    ctx.textAlign = 'center';
                    ctx.textBaseline = 'middle';
                    ctx.fillText(displayText, badgeX + badgeWidth / 2, badgeY + badgeHeight / 2 + 0.5);
                    ctx.restore();
                });
            });

            ctx.restore();
        }
    };
}

// ── Wallet Events: list modal ─────────────────────────────────────────────────
function renderWalletEventsTable() {
    const tbody = document.getElementById('wallet-events-table-body');
    if (!tbody) return;

    const sorted = [...walletEvents].sort((a, b) => (b.event_date || '').localeCompare(a.event_date || ''));

    if (sorted.length === 0) {
        tbody.innerHTML = `<tr><td colspan="5" style="text-align:center; padding:20px; color:var(--text-muted, #6c757d);">${window.Translations?.noEventsRegistered || 'Nessun evento registrato.'}</td></tr>`;
        return;
    }

    tbody.innerHTML = sorted.map(e => {
        return `<tr>
            <td style="font-weight:600; white-space:nowrap;">
                <span style="display:inline-flex; align-items:center; gap:6px;">
                    <span style="display:inline-block; width:8px; height:8px; border-radius:50%; background:#e11d48;"></span>
                    ${e.event_date}
                </span>
            </td>
            <td style="font-weight:600;">${e.title}</td>
            <td style="font-size:0.9em; color:var(--text-secondary, #6c757d);">${e.account || '–'}</td>
            <td style="font-size:0.9em; color:var(--text-secondary, #6c757d);">${e.notes || '–'}</td>
            <td style="text-align:right; white-space:nowrap;">
                <button onclick="window.openWalletEventFormModal('${e.id}')" title="Modifica" style="background:none; border:none; cursor:pointer; font-size:1em; padding:3px;">✏️</button>
                <button onclick="window.deleteWalletEvent('${e.id}')" title="Elimina" style="background:none; border:none; cursor:pointer; font-size:1em; padding:3px; color:#ef4444;">🗑️</button>
            </td>
        </tr>`;
    }).join('');
}

window.openWalletEventsListModal = function() {
    renderWalletEventsTable();
    document.getElementById('modal-wallet-events-list').style.display = 'flex';
};

window.closeWalletEventModals = function() {
    document.getElementById('modal-wallet-events-list').style.display = 'none';
    document.getElementById('modal-wallet-event-form').style.display = 'none';
};

// ── Wallet Events: form modal ─────────────────────────────────────────────────
window.openWalletEventFormModal = function(id) {
    // Populate account select
    const accSel = document.getElementById('wallet-event-account');
    if (accSel) {
        accSel.innerHTML = '<option value="">– ' + (window.Translations?.allAccounts || 'Tutti i conti') + ' –</option>';
        (contiWalletGlobal || []).forEach(acc => {
            const opt = document.createElement('option');
            opt.value = acc; opt.textContent = acc;
            accSel.appendChild(opt);
        });
    }

    if (id) {
        const evt = walletEvents.find(e => e.id === id);
        if (!evt) return;
        document.getElementById('wallet-event-edit-id').value = evt.id;
        document.getElementById('wallet-event-form-title').textContent = window.Translations?.editEvent || 'Modifica Evento';
        document.getElementById('wallet-event-date').value = evt.event_date;
        document.getElementById('wallet-event-title').value = evt.title;
        document.getElementById('wallet-event-notes').value = evt.notes || '';
        if (accSel) accSel.value = evt.account || '';
    } else {
        document.getElementById('wallet-event-edit-id').value = '';
        document.getElementById('wallet-event-form-title').textContent = window.Translations?.newEvent || 'Nuovo Evento';
        document.getElementById('wallet-event-date').value = new Date().toISOString().split('T')[0];
        document.getElementById('wallet-event-title').value = '';
        document.getElementById('wallet-event-notes').value = '';
        if (accSel) accSel.value = '';
    }

    document.getElementById('modal-wallet-event-form').style.display = 'flex';
};

window.handleWalletEventSubmit = async function(e) {
    e.preventDefault();
    const id = document.getElementById('wallet-event-edit-id').value;
    const eventDate = document.getElementById('wallet-event-date').value;
    const title = document.getElementById('wallet-event-title').value.trim();
    const notes = document.getElementById('wallet-event-notes').value.trim();
    const account = document.getElementById('wallet-event-account').value;

    if (!title || !eventDate) {
        alert('Compila i campi obbligatori (Data, Titolo).');
        return;
    }

    const method = id ? 'PUT' : 'POST';
    const url = id ? `/api/wallet_events/${id}` : `/api/wallets/${activeWalletId}/events`;
    const body = { event_date: eventDate, title, notes, account };

    try {
        const res = await fetch(url, {
            method,
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body)
        });
        if (res.ok) {
            document.getElementById('modal-wallet-event-form').style.display = 'none';
            await caricaWalletEvents();
            renderWalletEventsTable();
            aggiornaDashboardWallet();
        } else {
            const data = await res.json().catch(() => ({}));
            alert(data.errore || "Errore durante il salvataggio dell'evento.");
        }
    } catch (err) {
        alert('Errore di rete durante il salvataggio.');
    }
};

window.deleteWalletEvent = async function(id) {
    const msg = window.Translations?.deleteEventConfirm || 'Sei sicuro di voler eliminare questo evento?';
    if (!confirm(msg)) return;
    try {
        const res = await fetch(`/api/wallet_events/${id}`, { method: 'DELETE' });
        if (res.ok) {
            await caricaWalletEvents();
            renderWalletEventsTable();
            aggiornaDashboardWallet();
        } else {
            alert("Errore durante l'eliminazione dell'evento.");
        }
    } catch (err) {
        alert('Errore di connessione.');
    }
};
