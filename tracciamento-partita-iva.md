# Tracciamento Partita IVA: cosa registrare e cosa calcolare

Specifica per una sezione di webapp che traccia una o più attività con partita IVA.
Principio guida: **nulla di fiscale è hardcoded**. Aliquote, soglie, coefficienti e scadenze sono parametri modificabili per ogni attività, così la stessa sezione funziona per forfettario, regime ordinario, professionisti, commercianti, ecc.

> Nota: i valori indicati sono esempi di partenza per il regime forfettario italiano. Le norme cambiano: verificali ogni anno con il commercialista e salvali come parametri, non nel codice.

---

## 1. Modello dati

### 1.1 Attività (anagrafica)
Un record per ogni partita IVA. Tutto il resto si collega a questo.

| Campo | Note |
|---|---|
| nome | etichetta libera |
| intestatario | collegamento al componente familiare |
| regime | `forfettario`, `ordinario`, `altro` (definisce quali calcoli attivare) |
| codice ATECO | opzionale, informativo |
| data apertura | serve per le agevolazioni del primo quinquennio |
| profilo parametri | vedi sezione 2 |
| attiva | sì/no (per archiviare senza perdere lo storico) |

### 1.2 Documenti di entrata (fatture / ricavi)
| Campo | Note |
|---|---|
| attività | collegamento |
| numero e data emissione | |
| cliente | testo libero o anagrafica clienti |
| imponibile | |
| rivalsa / cassa previdenziale | opzionale |
| bollo | importo, se applicato |
| IVA | 0 nel forfettario, valorizzata in ordinario |
| totale documento | calcolato |
| **data incasso** | nel forfettario conta il criterio di cassa |
| stato | emessa, incassata, parziale, insoluta |
| categoria / tag | liberi, definiti dall'utente |

### 1.3 Spese
| Campo | Note |
|---|---|
| attività, data, importo, fornitore | |
| categoria | libera e configurabile |
| deducibile | sì/no/percentuale (rilevante in ordinario; nel forfettario le spese non riducono il reddito imponibile ma si tracciano per la redditività reale) |
| ricorrente | frequenza, per previsioni |

### 1.4 Pagamenti fiscali e contributivi
| Campo | Note |
|---|---|
| attività, data, importo | |
| tipo | imposta sostitutiva, IRPEF, INPS, cassa, IVA, bollo, altro |
| periodo di riferimento | anno, acconto/saldo, trimestre |
| stato | da pagare, pagato |

### 1.5 Accantonamenti
Movimenti di denaro messi da parte per tasse e contributi (data, importo, conto di destinazione), per confrontarli con il dovuto stimato.

### 1.6 Scadenze
Elenco generato dai parametri (sezione 2) più scadenze manuali. Campi: data, descrizione, importo stimato, stato, promemoria.

---

## 2. Parametri configurabili (profilo per attività)

Ogni profilo ha valore e **validità per anno**, così il cambio di una norma non altera i dati storici.

| Parametro | Esempio forfettario | Note |
|---|---|---|
| soglia ricavi | 85.000 € | superamento: uscita dal regime dall'anno successivo |
| soglia uscita immediata | 100.000 € | superamento: uscita nell'anno stesso |
| coefficiente di redditività | es. 78% | dipende dal codice ATECO |
| aliquota imposta sostitutiva | 5% o 15% | 5% nei primi anni se ci sono i requisiti |
| tipo contributi | gestione separata / artigiani-commercianti / cassa professionale | |
| aliquota contributi | variabile | per gestione separata cambia di anno in anno |
| minimale / massimale contributivo | variabile | per artigiani e commercianti |
| riduzione contributiva | es. 35% | opzionale, per chi ne ha diritto |
| bollo | 2 € oltre 77,47 € | soglia e importo modificabili |
| regola acconti | numero rate, percentuali, scadenze | es. due rate al 50% |
| soglia minima acconti | importo sotto cui non si versa | |
| % accantonamento consigliata | libera | calcolata o impostata a mano |
| metodo di competenza | cassa / competenza | forfettario: cassa |

Gli altri regimi si ottengono cambiando parametri e abilitando calcoli aggiuntivi (IVA, deduzioni, aliquote IRPEF a scaglioni).

---

## 3. Calcoli

Tutti i calcoli lavorano su un **anno di riferimento** selezionabile e su una o più attività.

### 3.1 Fatturato
- **Ricavi incassati nell'anno** = somma dei documenti incassati con data incasso nell'anno
- **Ricavi emessi non ancora incassati** (crediti aperti)
- **Ricavi per cliente, per mese, per categoria**
- Variazione rispetto all'anno precedente

### 3.2 Monitoraggio soglie
- **Avanzamento soglia** = ricavi incassati / soglia ricavi (in percentuale e in euro residui)
- **Ricavi mensili medi residui** = (soglia − ricavi incassati) / mesi rimanenti
- **Proiezione di fine anno** = ricavi incassati + media mensile × mesi rimanenti (con variante basata sugli ultimi 3 mesi)
- **Allerta** a livelli configurabili (es. 70%, 85%, 95%) e allerta separata per la soglia di uscita immediata

### 3.3 Reddito imponibile (forfettario)
- **Reddito lordo forfettario** = ricavi incassati × coefficiente di redditività
- **Base imponibile imposta** = reddito lordo − contributi previdenziali versati (deducibili) − eventuali perdite pregresse
- **Imposta sostitutiva** = base imponibile × aliquota

### 3.4 Contributi
- **Gestione separata**: base imponibile contributiva × aliquota
- **Artigiani/commercianti**: contributo fisso sul minimale + contributo percentuale sull'eccedenza, con eventuale riduzione
- **Cassa professionale**: secondo regole della cassa (parametri dedicati)
- Per ogni tipo: **dovuto stimato**, **versato**, **residuo**

### 3.5 Acconti e saldo
- **Acconto** = percentuale dell'imposta e dei contributi dell'anno precedente (metodo storico), con alternativa previsionale
- **Saldo** = dovuto dell'anno − acconti versati
- Primo anno di attività: gestire il caso senza storico (acconti a zero)
- Generazione automatica delle scadenze con importi stimati

### 3.6 Accantonamento e liquidità
- **Carico fiscale e contributivo stimato** = imposta + contributi (anno corrente)
- **Aliquota di carico effettiva** = carico stimato / ricavi incassati
- **Quota da accantonare per ogni incasso** = incasso × aliquota di carico effettiva (o percentuale fissa)
- **Gap di accantonamento** = carico stimato (già maturato) − accantonato
- **Cassa disponibile reale** = saldo incassi − spese − accantonamento dovuto

### 3.7 Reddito netto
- **Netto stimato** = ricavi incassati − spese − imposta sostitutiva − contributi
- **Netto mensile medio** (utile per il confronto con uno stipendio)
- **Margine** = netto / ricavi incassati
- **Costo effettivo del lavoro**: netto diviso ore lavorate, se si traccia il tempo (opzionale)

### 3.8 Totali familiari
- **Reddito netto familiare** = somma degli stipendi netti + netto di ciascuna attività
- **Quota di reddito variabile** = netto da P.IVA / netto totale (indicatore di stabilità)
- **Stima mensile prudenziale**: stipendi + P.IVA calcolata sulla media degli ultimi N mesi o sul minimo storico

**Regola importante:** gli stipendi (già netti, regolari) e le attività (irregolari, netto da calcolare) restano in tabelle separate e si sommano solo nei report aggregati.

---

## 4. Viste e report suggeriti

1. **Cruscotto attività**: avanzamento soglia, ricavi YTD, carico stimato, gap di accantonamento, prossime scadenze
2. **Calendario fiscale**: scadenze con importi stimati e stato
3. **Andamento mensile**: ricavi, spese, netto, con confronto anno su anno
4. **Clienti**: concentrazione dei ricavi (percentuale del primo cliente, rischio dipendenza), tempi medi di incasso
5. **Crediti aperti**: fatture non incassate con giorni di ritardo
6. **Scenario "cosa succede se"**: inserendo un ricavo futuro, mostra effetto su soglia, imposte e netto
7. **Riepilogo annuale**: dati pronti per dichiarazione e commercialista (esportabile in CSV)

---

## 5. Personalizzazione (checklist per adattare a qualsiasi attività)

- [ ] Campi personalizzati su documenti e spese (testo, numero, data, scelta)
- [ ] Categorie e tag liberi per entrate e spese
- [ ] Regime selezionabile, che attiva o disattiva interi blocchi di calcolo
- [ ] Parametri versionati per anno, con storico
- [ ] Formule sostituibili: ogni calcolo della sezione 3 definito come regola modificabile, non codice fisso
- [ ] Soglie di allerta e promemoria impostabili
- [ ] Più attività per persona e più persone per attività (soci, collaboratori)
- [ ] Valuta e aliquote IVA configurabili, per attività con clienti esteri
- [ ] Import/export CSV di fatture, spese e pagamenti
- [ ] Widget del cruscotto scelti dall'utente
- [ ] Modalità "solo monitoraggio", per chi vuole soltanto la soglia e il netto senza il dettaglio fiscale

---

## 6. Ordine di sviluppo consigliato

1. Anagrafica attività + documenti di entrata con data incasso
2. Parametri per anno + avanzamento soglia
3. Calcolo imposta e contributi + carico effettivo
4. Accantonamenti e gap
5. Scadenze e acconti
6. Spese e netto reale
7. Totali familiari e scenari

---

*Disclaimer: questa è una traccia di progettazione, non consulenza fiscale. Aliquote, scadenze e requisiti vanno verificati con un commercialista o sulle fonti ufficiali (Agenzia delle Entrate, INPS).*
