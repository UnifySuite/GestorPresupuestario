"""
Cohesive Light & Dark Theme Engine for Gestor Presupuestario (Structure 5: Focus Deck + Floating Dock).
Persists user theme preference in data/theme.json.
"""
import json

from core.config import settings

PALETTES: dict[str, dict[str, str]] = {
    "dark": {
        "bg": "#0D1117",
        "surface": "#141A23",
        "surface_2": "#1B2330",
        "surface_hover": "#222C3D",
        "border": "#263142",
        "border_strong": "#334155",
        "text": "#F1F5F9",
        "muted": "#8B9BB4",
        "accent": "#3B82F6",
        "accent_hover": "#2563EB",
        "accent_soft": "rgba(59, 130, 246, 0.16)",
        "accent_fg": "#FFFFFF",
        "green": "#10B981",
        "green_soft": "rgba(16, 185, 129, 0.16)",
        "amber": "#F59E0B",
        "amber_soft": "rgba(245, 158, 11, 0.16)",
        "red": "#EF4444",
        "red_soft": "rgba(239, 68, 68, 0.15)",
        "hero_bg": "#151E2E",
        "dock_bg": "#141A23",
        "scroll_handle": "#2B3648",
    },
    "light": {
        "bg": "#F3F5F8",
        "surface": "#FFFFFF",
        "surface_2": "#F1F4F8",
        "surface_hover": "#E6ECF4",
        "border": "#DCE2EC",
        "border_strong": "#CBD5E1",
        "text": "#0F172A",
        "muted": "#64748B",
        "accent": "#2563EB",
        "accent_hover": "#1D4ED8",
        "accent_soft": "rgba(37, 99, 235, 0.10)",
        "accent_fg": "#FFFFFF",
        "green": "#059669",
        "green_soft": "rgba(5, 150, 105, 0.12)",
        "amber": "#D97706",
        "amber_soft": "rgba(217, 119, 6, 0.12)",
        "red": "#DC2626",
        "red_soft": "rgba(220, 38, 38, 0.11)",
        "hero_bg": "#FFFFFF",
        "dock_bg": "#FFFFFF",
        "scroll_handle": "#CBD5E1",
    },
}

_CURRENT_MODE: str = "dark"


def load_theme_mode() -> str:
    """Load persisted theme mode ('dark' or 'light')."""
    global _CURRENT_MODE
    try:
        if settings.THEME_FILE.exists():
            data = json.loads(settings.THEME_FILE.read_text(encoding="utf-8"))
            mode = str(data.get("mode", "dark")).lower()
            if mode in PALETTES:
                _CURRENT_MODE = mode
                return _CURRENT_MODE
    except Exception:
        pass
    return _CURRENT_MODE


def save_theme_mode(mode: str) -> str:
    """Save theme mode to disk and update current active mode."""
    global _CURRENT_MODE
    clean = "light" if str(mode).lower() == "light" else "dark"
    _CURRENT_MODE = clean
    try:
        settings.DATA_DIR.mkdir(parents=True, exist_ok=True)
        settings.THEME_FILE.write_text(json.dumps({"mode": clean}, indent=2), encoding="utf-8")
    except OSError:
        pass
    return clean


def current_theme_mode() -> str:
    return _CURRENT_MODE


def get_palette(mode: str | None = None) -> dict[str, str]:
    m = (mode or _CURRENT_MODE).lower()
    return PALETTES["light"] if m == "light" else PALETTES["dark"]


def get_stylesheet(mode: str | None = None) -> str:
    """Generate the complete PyQt6 stylesheet for the selected theme mode."""
    p = get_palette(mode)
    return f"""
/* ═══════════════════════════════════════════════════════════════════════════
   Gestor Presupuestario — Structure 5 Theme ({mode or _CURRENT_MODE})
   ═══════════════════════════════════════════════════════════════════════════ */

QWidget {{
    background-color: {p['bg']};
    color: {p['text']};
    font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
    font-size: 13px;
    selection-background-color: {p['accent']};
    selection-color: {p['accent_fg']};
}}

QMainWindow, QDialog {{
    background-color: {p['bg']};
}}

/* ── Top Bar & Floating Dock ──────────────────────────────────────────── */
QFrame#topbar {{
    background-color: {p['bg']};
    border: none;
}}

QFrame#dock {{
    background-color: {p['dock_bg']};
    border: 1px solid {p['border_strong']};
    border-radius: 20px;
}}

QFrame#seg_bar {{
    background-color: {p['surface']};
    border: 1px solid {p['border']};
    border-radius: 12px;
}}

/* ── Cards & Panels ───────────────────────────────────────────────────── */
QFrame#card, QFrame.card {{
    background-color: {p['surface']};
    border: 1px solid {p['border']};
    border-radius: 16px;
}}

QFrame#hero_card {{
    background-color: {p['hero_bg']};
    border: 1px solid {p['border']};
    border-radius: 18px;
}}

QFrame#deck_card {{
    background-color: {p['surface']};
    border: 1px solid {p['border_strong']};
    border-radius: 18px;
}}

QFrame#deck_back {{
    background-color: {p['surface_2']};
    border: 1px solid {p['border']};
    border-top: none;
    border-bottom-left-radius: 12px;
    border-bottom-right-radius: 12px;
}}

QFrame#inner_panel {{
    background-color: {p['surface_2']};
    border: 1px solid {p['border']};
    border-radius: 11px;
}}

QFrame#toast {{
    background-color: {p['surface']};
    border: 1px solid {p['accent']};
    border-radius: 11px;
}}

QWidget#clear_panel {{
    background-color: transparent;
    border: none;
}}

/* ── Typography ───────────────────────────────────────────────────────── */
QLabel {{
    color: {p['text']};
    background-color: transparent;
    border: none;
}}

QLabel#title {{
    font-size: 22px;
    font-weight: 700;
    color: {p['text']};
}}

QLabel#section_title {{
    font-size: 14px;
    font-weight: 700;
    color: {p['text']};
}}

QLabel#subtitle {{
    font-size: 12px;
    color: {p['muted']};
}}

QLabel#metric_val {{
    font-size: 22px;
    font-weight: 700;
    color: {p['text']};
}}

QLabel#hero_val {{
    font-size: 38px;
    font-weight: 800;
    color: {p['text']};
}}

QLabel#metric_lbl {{
    font-size: 11px;
    text-transform: uppercase;
    color: {p['muted']};
    font-weight: 700;
    letter-spacing: 0.4px;
}}

QLabel#pill_info {{
    background-color: {p['surface_2']};
    color: {p['muted']};
    border: 1px solid {p['border']};
    border-radius: 10px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 600;
}}

QLabel#pill_accent {{
    background-color: {p['accent_soft']};
    color: {p['accent']};
    border: 1px solid {p['accent']};
    border-radius: 10px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 700;
}}

QLabel#pill_success {{
    background-color: {p['green_soft']};
    color: {p['green']};
    border: 1px solid {p['green']};
    border-radius: 10px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 700;
}}

QLabel#pill_warn {{
    background-color: {p['amber_soft']};
    color: {p['amber']};
    border: 1px solid {p['amber']};
    border-radius: 10px;
    padding: 3px 10px;
    font-size: 11px;
    font-weight: 700;
}}

/* ── Buttons ──────────────────────────────────────────────────────────── */
QPushButton {{
    background-color: {p['surface']};
    color: {p['text']};
    border: 1px solid {p['border']};
    border-radius: 10px;
    padding: 7px 14px;
    font-weight: 600;
}}

QPushButton:hover {{
    background-color: {p['surface_hover']};
    border-color: {p['accent']};
}}

QPushButton:pressed {{
    background-color: {p['surface_2']};
}}

QPushButton:disabled {{
    background-color: {p['surface_2']};
    color: {p['muted']};
    border-color: {p['border']};
}}

QPushButton#btn_primary {{
    background-color: {p['accent']};
    color: {p['accent_fg']};
    border: 1px solid {p['accent']};
    font-weight: 700;
}}

QPushButton#btn_primary:hover {{
    background-color: {p['accent_hover']};
    border-color: {p['accent_hover']};
}}

QPushButton#btn_success {{
    background-color: {p['green_soft']};
    color: {p['green']};
    border: 1px solid {p['green']};
}}

QPushButton#btn_success:hover {{
    background-color: {p['green']};
    color: #FFFFFF;
}}

QPushButton#btn_danger {{
    background-color: {p['red_soft']};
    color: {p['red']};
    border: 1px solid {p['red']};
}}

QPushButton#btn_danger:hover {{
    background-color: {p['red']};
    color: #FFFFFF;
}}

QPushButton#btn_warning {{
    background-color: {p['amber_soft']};
    color: {p['amber']};
    border: 1px solid {p['amber']};
}}

QPushButton#btn_warning:hover {{
    background-color: {p['amber']};
    color: #FFFFFF;
}}

QPushButton#btn_help {{
    background-color: {p['accent_soft']};
    color: {p['accent']};
    border: 1px solid {p['accent']};
    border-radius: 10px;
    padding: 0px;
    font-size: 11px;
    font-weight: 700;
    min-width: 20px;
    max-width: 20px;
    min-height: 20px;
    max-height: 20px;
}}

QPushButton#btn_help:hover {{
    background-color: {p['accent']};
    color: {p['accent_fg']};
}}

/* Floating Bottom Dock Buttons */
QPushButton#dock_btn {{
    background-color: transparent;
    color: {p['muted']};
    border: none;
    border-radius: 14px;
    padding: 8px 14px;
    font-size: 12px;
    font-weight: 700;
}}

QPushButton#dock_btn:hover {{
    background-color: {p['surface_2']};
    color: {p['text']};
}}

QPushButton#dock_btn:checked {{
    background-color: {p['accent']};
    color: {p['accent_fg']};
}}

/* Segmented Bar Buttons */
QPushButton#seg_btn {{
    background-color: transparent;
    color: {p['muted']};
    border: none;
    border-radius: 8px;
    padding: 7px 14px;
    font-size: 12px;
    font-weight: 700;
}}

QPushButton#seg_btn:hover {{
    color: {p['text']};
    background-color: {p['surface_2']};
}}

QPushButton#seg_btn:checked {{
    background-color: {p['accent']};
    color: {p['accent_fg']};
}}

/* Movement Type Buttons (Ingreso / Egreso / Neutro / Entre tarjetas) */
QPushButton#type_income {{
    background-color: {p['surface_2']};
    color: {p['muted']};
    border: 1px solid {p['border']};
    padding: 8px 12px;
    font-size: 12px;
}}
QPushButton#type_income:checked {{
    background-color: {p['green_soft']};
    color: {p['green']};
    border: 1px solid {p['green']};
}}

QPushButton#type_expense {{
    background-color: {p['surface_2']};
    color: {p['muted']};
    border: 1px solid {p['border']};
    padding: 8px 12px;
    font-size: 12px;
}}
QPushButton#type_expense:checked {{
    background-color: {p['red_soft']};
    color: {p['red']};
    border: 1px solid {p['red']};
}}

QPushButton#type_neutral {{
    background-color: {p['surface_2']};
    color: {p['muted']};
    border: 1px solid {p['border']};
    padding: 8px 12px;
    font-size: 12px;
}}
QPushButton#type_neutral:checked {{
    background-color: {p['accent_soft']};
    color: {p['accent']};
    border: 1px solid {p['accent']};
}}

/* Category Tag Chips */
QPushButton#tag_chip {{
    background-color: {p['surface_2']};
    color: {p['muted']};
    border: 1px solid {p['border']};
    border-radius: 8px;
    padding: 5px 11px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton#tag_chip:hover {{
    border-color: {p['accent']};
    color: {p['text']};
}}
QPushButton#tag_chip:checked {{
    background-color: {p['accent_soft']};
    color: {p['accent']};
    border: 1px solid {p['accent']};
}}

/* Clickable topbar profile pill */
QPushButton#pill_btn {{
    background-color: {p['surface_2']};
    color: {p['text']};
    border: 1px solid {p['border']};
    border-radius: 10px;
    padding: 4px 11px;
    font-size: 11px;
    font-weight: 600;
}}
QPushButton#pill_btn:hover {{
    background-color: {p['accent_soft']};
    color: {p['accent']};
    border-color: {p['accent']};
}}

/* Local profile selector cards in LoginDialog */
QPushButton#profile_card {{
    background-color: {p['surface_2']};
    color: {p['text']};
    border: 1px solid {p['border']};
    border-radius: 12px;
    padding: 10px 14px;
    font-size: 13px;
    font-weight: 600;
    text-align: left;
}}
QPushButton#profile_card:hover {{
    background-color: {p['surface_hover']};
    border-color: {p['accent']};
}}
QPushButton#profile_card:checked {{
    background-color: {p['accent_soft']};
    color: {p['accent']};
    border: 1px solid {p['accent']};
    font-weight: 700;
}}

QPushButton#btn_ghost {{
    background-color: transparent;
    color: {p['muted']};
    border: 1px solid transparent;
    border-radius: 9px;
    padding: 6px 10px;
    font-size: 12px;
    font-weight: 600;
}}
QPushButton#btn_ghost:hover {{
    background-color: {p['surface_2']};
    color: {p['text']};
    border-color: {p['border']};
}}

/* Design 3 Login — Lateral Profile Rail + Clean Stage */
QFrame#auth_rail {{
    background-color: {p['surface_2']};
    border-right: 1px solid {p['border']};
}}

QFrame#auth_stage {{
    background-color: {p['surface']};
}}

QFrame#rail_sep {{
    background-color: {p['border']};
    max-height: 1px;
    min-height: 1px;
    border: none;
}}

QFrame#rail_user_card {{
    background-color: transparent;
    border: 1px solid transparent;
    border-radius: 11px;
}}
QFrame#rail_user_card:hover {{
    background-color: {p['surface_hover']};
}}
QFrame#rail_user_card[active="true"] {{
    background-color: {p['accent_soft']};
    border: 1px solid {p['accent']};
}}

QLabel#rail_avatar {{
    background-color: {p['accent']};
    color: #FFFFFF;
    border-radius: 8px;
    font-size: 11px;
    font-weight: 800;
}}

QPushButton#rail_nav {{
    background-color: transparent;
    color: {p['muted']};
    border: none;
    border-radius: 9px;
    padding: 8px 10px;
    font-size: 12px;
    font-weight: 600;
    text-align: left;
}}
QPushButton#rail_nav:hover {{
    background-color: {p['surface_hover']};
    color: {p['text']};
}}
QPushButton#rail_nav:checked {{
    background-color: {p['surface']};
    color: {p['accent']};
    border: 1px solid {p['border']};
    font-weight: 700;
}}

QPushButton#btn_icon_eye {{
    background-color: {p['surface_2']};
    color: {p['muted']};
    border: 1px solid {p['border']};
    border-radius: 9px;
    padding: 0px;
    min-width: 36px;
    max-width: 36px;
    min-height: 36px;
    max-height: 36px;
}}
QPushButton#btn_icon_eye:hover {{
    border-color: {p['accent']};
    background-color: {p['surface_hover']};
}}

/* ── Form Controls ────────────────────────────────────────────────────── */
QLineEdit, QSpinBox, QDoubleSpinBox, QDateEdit, QDateTimeEdit, QComboBox, QTextEdit {{
    background-color: {p['surface_2']};
    border: 1px solid {p['border']};
    border-radius: 9px;
    padding: 7px 11px;
    color: {p['text']};
}}

QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QDateEdit:focus, QDateTimeEdit:focus, QComboBox:focus, QTextEdit:focus {{
    border: 1px solid {p['accent']};
    background-color: {p['surface']};
}}

QComboBox::drop-down {{
    border: none;
    width: 24px;
}}

QComboBox QAbstractItemView {{
    background-color: {p['surface']};
    border: 1px solid {p['border_strong']};
    border-radius: 8px;
    selection-background-color: {p['accent']};
    selection-color: {p['accent_fg']};
    color: {p['text']};
    padding: 4px;
}}

QCheckBox, QRadioButton {{
    color: {p['text']};
    spacing: 8px;
    background-color: transparent;
}}

QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid {p['border_strong']};
    background-color: {p['surface_2']};
}}

QCheckBox::indicator:checked {{
    background-color: {p['accent']};
    border-color: {p['accent']};
}}

QMenu {{
    background-color: {p['surface']};
    border: 1px solid {p['border_strong']};
    border-radius: 10px;
    padding: 6px;
    color: {p['text']};
}}

QMenu::item {{
    padding: 6px 14px;
    border-radius: 6px;
}}

QMenu::item:selected {{
    background-color: {p['accent_soft']};
    color: {p['accent']};
}}

/* ── Tabs & Tables ────────────────────────────────────────────────────── */
QTabWidget::pane {{
    border: none;
}}

QTabBar::tab {{
    background-color: {p['surface']};
    color: {p['muted']};
    border: 1px solid {p['border']};
    border-bottom: none;
    border-top-left-radius: 9px;
    border-top-right-radius: 9px;
    padding: 8px 16px;
    margin-right: 4px;
    font-weight: 600;
}}

QTabBar::tab:selected {{
    background-color: {p['accent']};
    color: {p['accent_fg']};
    border-color: {p['accent']};
}}

QTableWidget, QTableView {{
    background-color: {p['surface']};
    border: 1px solid {p['border']};
    border-radius: 12px;
    gridline-color: {p['border']};
    color: {p['text']};
    alternate-background-color: {p['surface_2']};
}}

QHeaderView::section {{
    background-color: {p['surface_2']};
    color: {p['muted']};
    padding: 8px 10px;
    border: none;
    border-bottom: 1px solid {p['border']};
    font-weight: 700;
    font-size: 11px;
    text-transform: uppercase;
}}

QTableWidget::item {{
    padding: 6px 10px;
}}

QTableWidget::item:selected {{
    background-color: {p['accent_soft']};
    color: {p['text']};
}}

/* ── Progress Bars & Scrollbars ───────────────────────────────────────── */
QProgressBar {{
    background-color: {p['surface_2']};
    border: none;
    border-radius: 6px;
    text-align: center;
    font-size: 11px;
    font-weight: 700;
    color: {p['text']};
    height: 12px;
}}

QProgressBar::chunk {{
    background-color: {p['accent']};
    border-radius: 6px;
}}

QScrollArea {{
    background-color: transparent;
    border: none;
}}

QScrollBar:vertical {{
    border: none;
    background: transparent;
    width: 8px;
    margin: 2px;
}}

QScrollBar::handle:vertical {{
    background: {p['scroll_handle']};
    min-height: 28px;
    border-radius: 4px;
}}

QScrollBar::handle:vertical:hover {{
    background: {p['accent']};
}}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{
    height: 0px;
}}

QScrollBar:horizontal {{
    border: none;
    background: transparent;
    height: 8px;
}}

QScrollBar::handle:horizontal {{
    background: {p['scroll_handle']};
    min-width: 28px;
    border-radius: 4px;
}}
"""


DARK_THEME_QSS = get_stylesheet("dark")
