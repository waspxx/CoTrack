"""
wallet_taxonomy.py - Centralized taxonomy for Wallet Macro-Categories and Subcategories.
Enables hierarchical categorization, dual selectability (macro or subcategory),
and deterministic aggregation.
"""

WALLET_TAXONOMY = {
    "Shopping": [
        "Abbigliamento adulti",
        "Bellezza",
        "Cancelleria, attrezzi",
        "Elettronica",
        "Farmacia",
        "Gioielli",
        "Shopping casa",
        "Regali uscite",
        "Tempo libero",
        "Animali"
    ],
    "Trasporti": [
        "Aerei",
        "Trasporto pubblico",
        "Taxi",
        "Viaggio di lavoro"
    ],
    "Cibo": [
        "Bar",
        "Ristorazione",
        "Spesa"
    ],
    "Casa": [
        "Assicurazione casa",
        "Utenze",
        "Manutenzione casa",
        "Mutuo",
        "Servizi casa"
    ],
    "Veicolo": [
        "Bollo",
        "Carburante",
        "Assicurazione veicolo",
        "Manutenzione veicolo",
        "Parcheggio"
    ],
    "Vita": [
        "Assistenza sanitaria adulti",
        "Cultura ed eventi",
        "Hobby",
        "Istruzione adulti",
        "Libri e abbonamenti",
        "Lotterie",
        "Sport adulti",
        "Tv",
        "Vacanze"
    ],
    "Computer": [
        "Internet",
        "Software",
        "Telefono",
        "Servizi postali"
    ],
    "Spese finanziarie": [
        {
            "name": "Lavoro Elisa",
            "children": [
                "Affitto locale",
                "Attrezzatura locale",
                "Bollette locale",
                "Tasse attività",
                "Commercialista attività",
                "Formazione Elisa",
                "Pubblicità",
                "Lavori locale"
            ]
        },
        "Lavoro Mattia",
        "Commissioni",
        "Assicurazioni",
        "Multe",
        "Prestiti",
        "Tasse",
        "Consulenza"
    ],
    "Figli": [
        "Scuola",
        "Salute figli",
        "Spesa e utilita figli",
        "Sport e svago figli",
        "Vestiti e scarpe figli"
    ],
    "Entrate": [
        "Ricariche buoni pasto",
        "Dividendi",
        "Assegno unico",
        "Regali entrate",
        "Rimborsi",
        "Stipendio",
        "Personal Elisa",
        "Vendita"
    ],
    "Prelievo": [
        "Prelievo"
    ],
    "TRANSFER": [
        "TRANSFER",
        "Trasferisci, preleva"
    ]
}

# Subcategories that may qualify for the Italian 730 tax return, by deduction type
TAX_RETURN_CATEGORIES = {
    "medical": ["Farmacia", "Assistenza sanitaria adulti", "Salute figli"],
    "education": ["Scuola", "Istruzione adulti"],
    "sport": ["Sport e svago figli"]
}


def _iter_subcategories(subs):
    """Yield (subcategory, children) pairs for both plain strings and nested dicts."""
    for sub in subs:
        if isinstance(sub, dict):
            yield sub["name"], sub.get("children", [])
        else:
            yield sub, []


MACRO_CATEGORIES = list(WALLET_TAXONOMY.keys())

# Build fast lookup dictionary: Subcategory -> Macro (and Macro -> Macro)
CATEGORY_TO_MACRO = {}
# Build intermediate-level lookup: Child -> Parent subcategory
CATEGORY_TO_GROUP = {}
for macro, subs in WALLET_TAXONOMY.items():
    CATEGORY_TO_MACRO[macro.lower()] = macro
    for sub, children in _iter_subcategories(subs):
        CATEGORY_TO_MACRO[sub.lower()] = macro
        for child in children:
            CATEGORY_TO_MACRO[child.lower()] = macro
            CATEGORY_TO_GROUP[child.lower()] = sub


def get_category_group(category_name: str, default: str = None) -> str:
    """
    Returns the intermediate-level parent (e.g. "Lavoro Elisa") for a nested
    subcategory, or default when the category has no parent group.
    """
    if not category_name:
        return default
    return CATEGORY_TO_GROUP.get(str(category_name).strip().lower(), default)


def get_macro_category(category_name: str, default: str = None) -> str:
    """
    Returns the associated Macro-Category for a given category name.
    If category_name is itself a Macro-Category, returns itself.
    If not found in the taxonomy, returns category_name (if valid) or default.
    """
    if not category_name:
        return default or "Altro"
    cat_clean = str(category_name).strip()
    return CATEGORY_TO_MACRO.get(cat_clean.lower(), default or cat_clean)


def get_taxonomy_hierarchy():
    """
    Returns a structured hierarchy useful for frontend UI select/optgroups:
    [
        {"macro": "Shopping", "subcategories": [...]},
        {"macro": "Spese finanziarie", "subcategories": [...], "children": {"Lavoro Elisa": [...]}},
        ...
    ]
    Subcategories with nested children are returned as names in "subcategories"
    and their children in the parallel "children" dict.
    """
    hierarchy = []
    for macro, subs in WALLET_TAXONOMY.items():
        subcategories = []
        children = {}
        for sub, sub_children in _iter_subcategories(subs):
            subcategories.append(sub)
            if sub_children:
                children[sub] = sub_children
        item = {"macro": macro, "subcategories": subcategories}
        if children:
            item["children"] = children
        hierarchy.append(item)
    return hierarchy
