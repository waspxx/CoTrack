"""Motore di calcolo deterministico per le attività con Partita IVA.

Nessun valore fiscale è hardcoded: aliquote, soglie, coefficienti e scadenze
arrivano dai parametri versionati per anno salvati in `piva_params`.
I campi del form dei parametri vivono in templates/components/tab_partitaiva.html
con id `piva-param-<key>`; qui sta la whitelist con tipo e default.
"""

from datetime import datetime

# key -> (tipo, valore di default)
PARAM_DEFS = {
    'revenue_threshold':        ('number', 85000.0),
    'immediate_exit_threshold': ('number', 100000.0),
    'profitability_coefficient': ('number', 78.0),
    'substitute_tax_rate':      ('number', 15.0),
    'tax_brackets':             ('text', ''),
    'contributions_type':       ('text', 'gestione_separata'),
    'contributions_rate':       ('number', 26.07),
    'contributions_fixed':      ('number', 0.0),
    'contributions_max_base':   ('number', 0.0),
    'contributions_reduction':  ('number', 0.0),
    'stamp_duty_threshold':     ('number', 77.47),
    'stamp_duty_amount':        ('number', 2.0),
    'advances_installments':    ('number', 2.0),
    'advances_percent':         ('number', 100.0),
    'advances_min_threshold':   ('number', 100.0),
    'advance_due_dates':        ('text', '06-30,11-30'),
    'accrual_suggested_percent': ('number', 0.0),
    'prudent_months':           ('number', 3.0),
    'accounting_method':        ('text', 'cash'),
    'vat_rate':                 ('number', 22.0),
    'prior_losses':             ('number', 0.0),
    'alert_levels':             ('text', '70,85,95'),
    'currency':                 ('text', 'EUR'),
}

PAYMENT_TYPES = ('imposta_sostitutiva', 'irpef', 'inps', 'cassa', 'iva', 'bollo', 'altro')
CONTRIBUTION_PAYMENT_TYPES = ('inps', 'cassa')
REGIMES = ('forfettario', 'ordinario', 'altro')


def default_params():
    return {key: spec[1] for key, spec in PARAM_DEFS.items()}


def coerce_params(raw):
    """Normalizza un dizionario di parametri: chiavi ignote scartate, tipi corretti, default applicati."""
    out = default_params()
    if not isinstance(raw, dict):
        return out
    for key, (kind, default) in PARAM_DEFS.items():
        if key not in raw or raw[key] is None:
            continue
        if kind == 'number':
            try:
                out[key] = float(raw[key])
            except (TypeError, ValueError):
                out[key] = default
        else:
            out[key] = str(raw[key])
    return out


def params_for_year(by_year, year):
    """Parametri validi per l'anno: l'anno esatto, altrimenti il più recente precedente (o il più vecchio noto)."""
    if not by_year:
        return default_params()
    if year in by_year:
        return coerce_params(by_year[year])
    earlier = [y for y in by_year if y < year]
    if earlier:
        return coerce_params(by_year[max(earlier)])
    return coerce_params(by_year[min(by_year)])


def parse_number_list(text):
    values = []
    for chunk in str(text or '').replace(';', ',').split(','):
        chunk = chunk.strip()
        if not chunk:
            continue
        try:
            values.append(float(chunk))
        except ValueError:
            continue
    return values


def parse_tax_brackets(text):
    """Formato 'limite:aliquota,limite:aliquota'. Limite vuoto o 0 = scaglione illimitato."""
    brackets = []
    for chunk in str(text or '').replace(';', ',').split(','):
        chunk = chunk.strip()
        if not chunk or ':' not in chunk:
            continue
        limit_raw, rate_raw = chunk.split(':', 1)
        try:
            rate = float(rate_raw)
        except ValueError:
            continue
        try:
            limit = float(limit_raw) if limit_raw.strip() else 0.0
        except ValueError:
            limit = 0.0
        brackets.append((limit, rate))
    brackets.sort(key=lambda b: b[0] if b[0] > 0 else float('inf'))
    return brackets


def _progressive_tax(brackets, base):
    tax = 0.0
    lower = 0.0
    for limit, rate in brackets:
        upper = limit if limit > 0 else float('inf')
        if base <= lower:
            break
        taxable = min(base, upper) - lower
        if taxable > 0:
            tax += taxable * rate / 100.0
        lower = upper
    return tax


def _year_of(value):
    if not value:
        return None
    text = str(value).strip()
    if len(text) < 4:
        return None
    try:
        return int(text[:4])
    except ValueError:
        return None


def _month_of(value):
    year = _year_of(value)
    if year is None:
        return None
    text = str(value).strip()
    try:
        month = int(text[5:7]) if len(text) >= 7 else None
    except ValueError:
        return None
    if month is None or not 1 <= month <= 12:
        return None
    return month


def _days_between(start, end):
    try:
        d1 = datetime.strptime(str(start)[:10], '%Y-%m-%d')
        d2 = datetime.strptime(str(end)[:10], '%Y-%m-%d')
    except (ValueError, TypeError):
        return None
    return (d2 - d1).days


def _money(value):
    return round(float(value or 0.0), 2)


def _revenue(invoice):
    """Ricavo di una fattura: totale documento al netto dell'IVA, che va versata e non e' reddito."""
    return _money(_money(invoice.get('totale')) - _money(invoice.get('iva')))


def _pct(part, whole):
    if not whole:
        return 0.0
    return round(part / whole * 100.0, 2)


def compute_summary(activity, params, invoices, expenses, payments, accruals, year,
                    prior_year_totals=None, today=None):
    """Calcola tutte le metriche della sezione 3 della specifica per attività e anno richiesti.

    `invoices`, `expenses`, `payments`, `accruals` sono liste di dict (righe DB) già filtrate
    per attività; il filtro per anno avviene qui dentro.
    """
    today = today or datetime.now()
    params = coerce_params(params)
    prior_year_totals = prior_year_totals or {}

    open_statuses = ('insoluta',)

    issued = [i for i in invoices if _year_of(i.get('data_emissione')) == year]
    collected = [i for i in invoices if _year_of(i.get('data_incasso')) == year]
    previous_collected = [i for i in invoices if _year_of(i.get('data_incasso')) == year - 1]
    open_receivables = [
        i for i in invoices
        if not i.get('data_incasso')
        and (i.get('stato') or '') not in open_statuses
        and (_year_of(i.get('data_emissione')) or 0) <= year
    ]

    revenue_issued = _money(sum(_revenue(i) for i in issued))
    revenue_collected = _money(sum(_revenue(i) for i in collected))
    revenue_previous_year = _money(sum(_revenue(i) for i in previous_collected))

    method = str(params.get('accounting_method') or 'cash').strip().lower()
    revenue_relevant = revenue_issued if method == 'accrual' else revenue_collected

    by_client = {}
    by_category = {}
    by_month = {f'{m:02d}': 0.0 for m in range(1, 13)}
    for inv in collected:
        amount = _revenue(inv)
        client = (inv.get('cliente') or '').strip() or '-'
        category = (inv.get('categoria') or '').strip() or '-'
        by_client[client] = round(by_client.get(client, 0.0) + amount, 2)
        by_category[category] = round(by_category.get(category, 0.0) + amount, 2)
        month = _month_of(inv.get('data_incasso'))
        if month:
            key = f'{month:02d}'
            by_month[key] = round(by_month[key] + amount, 2)

    collection_days = [
        _days_between(i.get('data_emissione'), i.get('data_incasso'))
        for i in collected if i.get('data_emissione') and i.get('data_incasso')
    ]
    collection_days = [d for d in collection_days if d is not None]

    top_client = max(by_client.items(), key=lambda kv: kv[1]) if by_client else None

    # ── 3.2 Monitoraggio soglie ──────────────────────────────────────────────
    threshold = float(params.get('revenue_threshold') or 0.0)
    immediate_threshold = float(params.get('immediate_exit_threshold') or 0.0)
    threshold_remaining = _money(threshold - revenue_relevant) if threshold else 0.0

    if year < today.year:
        months_elapsed = 12
    elif year > today.year:
        months_elapsed = 0
    else:
        months_elapsed = today.month
    months_remaining = max(0, 12 - months_elapsed)

    # Media degli ultimi tre mesi trascorsi, compresi quelli senza incassi
    recent_months = [by_month[f'{m:02d}'] for m in range(1, months_elapsed + 1)][-3:]
    average_monthly_recent = round(sum(recent_months) / len(recent_months), 2) if recent_months else 0.0
    average_monthly = round(revenue_relevant / months_elapsed, 2) if months_elapsed else 0.0
    required_monthly = round(threshold_remaining / months_remaining, 2) if months_remaining > 0 else 0.0
    projection = _money(revenue_relevant + average_monthly_recent * months_remaining)

    alerts = []
    for level in sorted(parse_number_list(params.get('alert_levels'))):
        alerts.append({
            'level': level,
            'amount': _money(threshold * level / 100.0),
            'reached': revenue_relevant >= threshold * level / 100.0,
        })

    # ── 3.3 / 3.4 Reddito imponibile, imposta e contributi ───────────────────
    coefficient = float(params.get('profitability_coefficient') or 0.0)
    expenses_year = [e for e in expenses if _year_of(e.get('data')) == year]
    expenses_total = _money(sum(_money(e.get('importo')) for e in expenses_year))
    deductible_expenses = _money(sum(
        _money(e.get('importo')) * float(e.get('deducibile_pct') or 0.0) / 100.0
        for e in expenses_year
    ))

    # Nel forfettario il reddito è ricavi rilevanti × coefficiente; negli altri regimi
    # concorrono le spese deducibili, quindi l'imponibile è ricavi − spese deducibili.
    if str(activity.get('regime') or '').strip().lower() == 'forfettario':
        gross_income = _money(revenue_relevant * coefficient / 100.0)
    else:
        gross_income = _money(max(0.0, revenue_relevant - deductible_expenses))

    payments_year = [p for p in payments if _year_of(p.get('data')) == year]
    paid = [p for p in payments_year if (p.get('stato') or '') == 'pagato']
    contributions_paid = _money(sum(
        _money(p.get('importo')) for p in paid if (p.get('tipo') or '') in CONTRIBUTION_PAYMENT_TYPES
    ))
    taxes_paid = _money(sum(
        _money(p.get('importo')) for p in paid
        if (p.get('tipo') or '') in ('imposta_sostitutiva', 'irpef')
    ))
    vat_paid = _money(sum(_money(p.get('importo')) for p in paid if (p.get('tipo') or '') == 'iva'))
    advances_paid = _money(sum(
        _money(p.get('importo')) for p in paid
        if (p.get('periodo') or '') == 'acconto' and (p.get('tipo') or '') != 'iva'
    ))

    tax_base = _money(gross_income - contributions_paid - float(params.get('prior_losses') or 0.0))
    brackets = parse_tax_brackets(params.get('tax_brackets'))
    if brackets:
        tax_due = _money(_progressive_tax(brackets, max(0.0, tax_base)))
    else:
        tax_due = _money(max(0.0, tax_base) * float(params.get('substitute_tax_rate') or 0.0) / 100.0)

    contrib_fixed = float(params.get('contributions_fixed') or 0.0)
    contrib_max = float(params.get('contributions_max_base') or 0.0)
    contrib_base = max(gross_income, contrib_fixed)
    if contrib_max > 0:
        contrib_base = min(contrib_base, contrib_max)
    contributions_due = _money(
        contrib_base * float(params.get('contributions_rate') or 0.0) / 100.0
        * (1.0 - float(params.get('contributions_reduction') or 0.0) / 100.0)
    )
    contributions_remaining = _money(contributions_due - contributions_paid)

    # ── 3.5 Acconti e saldo ─────────────────────────────────────────────────
    prior_due = _money(prior_year_totals.get('tax_due', 0.0) + prior_year_totals.get('contributions_due', 0.0))
    advances_min = float(params.get('advances_min_threshold') or 0.0)
    advances_due = _money(prior_due * float(params.get('advances_percent') or 0.0) / 100.0) \
        if prior_due >= advances_min else 0.0
    installments = int(float(params.get('advances_installments') or 0.0)) or 1
    advance_installment = _money(advances_due / installments)
    balance_due = _money(tax_due + contributions_due - advances_paid)

    # ── 3.6 Accantonamento e liquidità ──────────────────────────────────────
    accruals_year = [a for a in accruals if _year_of(a.get('data')) == year]
    accrued = _money(sum(_money(a.get('importo')) for a in accruals_year))
    fiscal_load = _money(tax_due + contributions_due)
    effective_rate = _pct(fiscal_load, revenue_relevant)
    suggested_rate = float(params.get('accrual_suggested_percent') or 0.0) or effective_rate
    accrual_per_invoice = _money(revenue_relevant * suggested_rate / 100.0)
    accrual_gap = _money(fiscal_load - accrued)
    cash_available = _money(revenue_collected - expenses_total - fiscal_load)

    # ── 3.7 Reddito netto ───────────────────────────────────────────────────
    net = _money(revenue_relevant - expenses_total - tax_due - contributions_due)
    net_monthly = round(net / months_elapsed, 2) if months_elapsed else 0.0

    return {
        'year': year,
        'activity_id': activity.get('id'),
        'regime': activity.get('regime'),
        'accounting_method': method,
        'revenue': {
            'collected': revenue_collected,
            'issued': revenue_issued,
            'relevant': _money(revenue_relevant),
            'previous_year_collected': revenue_previous_year,
            'year_over_year_pct': _pct(revenue_collected - revenue_previous_year, revenue_previous_year)
            if revenue_previous_year else 0.0,
            'open_receivables_total': _money(sum(_money(i.get('totale')) for i in open_receivables)),
            'open_receivables_count': len(open_receivables),
            'open_receivables': [
                {
                    'id': i.get('id'),
                    'numero': i.get('numero'),
                    'cliente': i.get('cliente'),
                    'data_emissione': i.get('data_emissione'),
                    'totale': _money(i.get('totale')),
                    'days_overdue': _days_between(i.get('data_emissione'), today.strftime('%Y-%m-%d')) or 0,
                }
                for i in sorted(open_receivables, key=lambda i: i.get('data_emissione') or '')
            ],
            'by_client': dict(sorted(by_client.items(), key=lambda kv: kv[1], reverse=True)),
            'by_category': dict(sorted(by_category.items(), key=lambda kv: kv[1], reverse=True)),
            'by_month': by_month,
            'top_client': {'name': top_client[0], 'amount': top_client[1],
                           'share_pct': _pct(top_client[1], revenue_collected)} if top_client else None,
            'average_collection_days': round(sum(collection_days) / len(collection_days), 1) if collection_days else None,
        },
        'thresholds': {
            'threshold': _money(threshold),
            'immediate_threshold': _money(immediate_threshold),
            'progress_pct': _pct(revenue_relevant, threshold),
            'remaining': threshold_remaining,
            'required_monthly': required_monthly,
            'average_monthly': average_monthly,
            'average_monthly_recent': average_monthly_recent,
            'projection': projection,
            'months_elapsed': months_elapsed,
            'months_remaining': months_remaining,
            'alerts': alerts,
            'immediate_exit_reached': bool(immediate_threshold) and revenue_relevant >= immediate_threshold,
            'threshold_exceeded': bool(threshold) and revenue_relevant > threshold,
        },
        'income': {
            'gross_income': gross_income,
            'contributions_deductible_paid': contributions_paid,
            'prior_losses': _money(float(params.get('prior_losses') or 0.0)),
            'tax_base': tax_base,
            'tax_due': tax_due,
            'tax_paid': taxes_paid,
            'tax_remaining': _money(tax_due - taxes_paid),
        },
        'contributions': {
            'type': params.get('contributions_type'),
            'base': _money(contrib_base),
            'rate': float(params.get('contributions_rate') or 0.0),
            'reduction_pct': float(params.get('contributions_reduction') or 0.0),
            'due': contributions_due,
            'paid': contributions_paid,
            'remaining': contributions_remaining,
        },
        'advances': {
            'prior_year_due': prior_due,
            'due': advances_due,
            'installments': installments,
            'installment_amount': advance_installment,
            'paid': advances_paid,
            'balance_due': balance_due,
            'first_year': prior_due <= 0,
        },
        'accrual': {
            'fiscal_load': fiscal_load,
            'effective_rate_pct': effective_rate,
            'suggested_rate_pct': round(suggested_rate, 2),
            'per_invoice_quota': accrual_per_invoice,
            'accrued': accrued,
            'gap': accrual_gap,
            'cash_available': cash_available,
        },
        'net': {
            'revenue': _money(revenue_relevant),
            'expenses_total': expenses_total,
            'expenses_deductible': deductible_expenses,
            'tax_due': tax_due,
            'contributions_due': contributions_due,
            'net': net,
            'net_monthly': net_monthly,
            'margin_pct': _pct(net, revenue_relevant),
        },
        'other': {
            'vat_paid': vat_paid,
            'expenses_count': len(expenses_year),
            'invoices_count': len(issued),
        },
    }


def generate_deadlines(params, year, advances_due, balance_due, activity_id=None):
    """Scadenze stimate derivate dai parametri: rate di acconto dell'anno + saldo nell'anno successivo."""
    params = coerce_params(params)
    installments = int(float(params.get('advances_installments') or 0.0)) or 1
    installment_amount = _money(advances_due / installments)
    due_dates = [c.strip() for c in str(params.get('advance_due_dates') or '').split(',') if c.strip()]

    rows = []
    for index in range(installments):
        if installment_amount <= 0:
            break
        suffix = due_dates[index % len(due_dates)] if due_dates else '06-30'
        rows.append({
            'activity_id': activity_id,
            'data': f"{year}-{suffix.lstrip('-')}",
            'tipo': 'acconto',
            'importo': installment_amount,
            'installment': index + 1,
        })
    if balance_due > 0:
        suffix = due_dates[0] if due_dates else '06-30'
        rows.append({
            'activity_id': activity_id,
            'data': f"{year + 1}-{suffix.lstrip('-')}",
            'tipo': 'saldo',
            'importo': _money(balance_due),
            'installment': 1,
        })
    return rows
