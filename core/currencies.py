"""
Supported currencies with locale metadata and human-readable formatting helpers.
"""

CURRENCIES: dict[str, dict] = {
    "CLP": {
        "name": "Peso Chileno",
        "symbol": "$",
        "decimals": 0,
        "locale": "es-CL",
        "flag": "",
        "country": "Chile",
        "thousands_sep": ".",
        "decimal_sep": ",",
    },
    "ARS": {
        "name": "Peso Argentino",
        "symbol": "$",
        "decimals": 0,
        "locale": "es-AR",
        "flag": "",
        "country": "Argentina",
        "thousands_sep": ".",
        "decimal_sep": ",",
    },
    "USD": {
        "name": "Dólar Estadounidense",
        "symbol": "US$",
        "decimals": 2,
        "locale": "en-US",
        "flag": "",
        "country": "Estados Unidos",
        "thousands_sep": ",",
        "decimal_sep": ".",
    },
    "EUR": {
        "name": "Euro",
        "symbol": "€",
        "decimals": 2,
        "locale": "es-ES",
        "flag": "",
        "country": "Europa",
        "thousands_sep": ".",
        "decimal_sep": ",",
    },
    "MXN": {
        "name": "Peso Mexicano",
        "symbol": "$",
        "decimals": 2,
        "locale": "es-MX",
        "flag": "",
        "country": "México",
        "thousands_sep": ",",
        "decimal_sep": ".",
    },
    "COP": {
        "name": "Peso Colombiano",
        "symbol": "$",
        "decimals": 0,
        "locale": "es-CO",
        "flag": "",
        "country": "Colombia",
        "thousands_sep": ".",
        "decimal_sep": ",",
    },
    "PEN": {
        "name": "Sol Peruano",
        "symbol": "S/",
        "decimals": 2,
        "locale": "es-PE",
        "flag": "",
        "country": "Perú",
        "thousands_sep": ",",
        "decimal_sep": ".",
    },
    "BRL": {
        "name": "Real Brasileño",
        "symbol": "R$",
        "decimals": 2,
        "locale": "pt-BR",
        "flag": "",
        "country": "Brasil",
        "thousands_sep": ".",
        "decimal_sep": ",",
    },
    "UYU": {
        "name": "Peso Uruguayo",
        "symbol": "$U",
        "decimals": 2,
        "locale": "es-UY",
        "flag": "",
        "country": "Uruguay",
        "thousands_sep": ".",
        "decimal_sep": ",",
    },
}


def get_currency(code: str) -> dict | None:
    """Get currency metadata by ISO code."""
    return CURRENCIES.get((code or "CLP").upper())


def list_currencies() -> list[dict]:
    """Return all supported currencies with their codes."""
    return [
        {"code": code, **data}
        for code, data in CURRENCIES.items()
    ]


def format_money(amount: float | int | None, currency_code: str = "CLP", show_sign: bool = False) -> str:
    """Format a numeric amount into a clear, localized currency string."""
    val = float(amount or 0.0)
    meta = get_currency(currency_code) or CURRENCIES["CLP"]
    symbol = meta["symbol"]
    decimals = meta["decimals"]
    t_sep = meta["thousands_sep"]
    d_sep = meta["decimal_sep"]

    sign = ""
    if val < 0:
        sign = "-"
        val = abs(val)
    elif show_sign and val > 0:
        sign = "+"

    if decimals == 0:
        formatted = f"{int(round(val)):,}".replace(",", t_sep)
    else:
        raw = f"{val:,.{decimals}f}"
        int_part, dec_part = raw.split(".")
        int_part = int_part.replace(",", t_sep)
        formatted = f"{int_part}{d_sep}{dec_part}"

    return f"{sign}{symbol}{formatted}"
