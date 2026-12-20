"""
Modern dark theme stylesheet and reusable styling tokens for Gestor Presupuestario.
"""

DARK_THEME_QSS = """
/* ═══════════════════════════════════════════════════════════════════════════
   Gestor Presupuestario - Dark Theme (PyQt6)
   ═══════════════════════════════════════════════════════════════════════════ */

QWidget {
    background-color: #0d0e15;
    color: #f1f1f5;
    font-family: 'Segoe UI', system-ui, -apple-system, sans-serif;
    font-size: 13px;
    selection-background-color: #6366f1;
    selection-color: #ffffff;
}

/* ── Windows & Panels ─────────────────────────────────────────────────── */
QMainWindow, QDialog {
    background-color: #0a0a0f;
}

QFrame#sidebar {
    background-color: #12121a;
    border-right: 1px solid rgba(255, 255, 255, 0.08);
}

QFrame#topbar {
    background-color: #12121a;
    border-bottom: 1px solid rgba(255, 255, 255, 0.08);
}

QFrame#card, QFrame.card {
    background-color: #161622;
    border: 1px solid rgba(255, 255, 255, 0.09);
    border-radius: 12px;
}

QFrame#hero_card {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #1b1d34, stop:1 #131c2e);
    border: 1px solid rgba(99, 102, 241, 0.35);
    border-radius: 14px;
}

QFrame#inner_panel {
    background-color: #11121c;
    border: 1px solid rgba(255, 255, 255, 0.06);
    border-radius: 10px;
}

/* ── Typography & Labels ──────────────────────────────────────────────── */
QLabel {
    color: #f1f1f5;
    background-color: transparent;
}

QLabel#title {
    font-size: 21px;
    font-weight: 700;
    color: #ffffff;
}

QLabel#section_title {
    font-size: 15px;
    font-weight: 700;
    color: #ffffff;
}

QLabel#subtitle {
    font-size: 12px;
    color: #94a3b8;
}

QLabel#metric_val {
    font-size: 23px;
    font-weight: 700;
    color: #818cf8;
}

QLabel#metric_lbl {
    font-size: 11px;
    text-transform: uppercase;
    color: #94a3b8;
    font-weight: 600;
    letter-spacing: 0.4px;
}

QLabel#pill_info {
    background-color: rgba(99, 102, 241, 0.16);
    color: #a5b4fc;
    border: 1px solid rgba(99, 102, 241, 0.32);
    border-radius: 10px;
    padding: 3px 9px;
    font-size: 11px;
    font-weight: 600;
}

/* ── Buttons ──────────────────────────────────────────────────────────── */
QPushButton {
    background-color: #202030;
    color: #e2e8f0;
    border: 1px solid rgba(255, 255, 255, 0.11);
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 600;
}

QPushButton:hover {
    background-color: #2c2c42;
    border-color: rgba(99, 102, 241, 0.55);
    color: #ffffff;
}

QPushButton:pressed {
    background-color: #1a1a28;
}

QPushButton:disabled {
    background-color: #161620;
    color: #555566;
    border-color: rgba(255, 255, 255, 0.04);
}

QPushButton#btn_primary {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #6366f1, stop:1 #06b6d4);
    color: #ffffff;
    border: none;
    font-weight: 700;
}

QPushButton#btn_primary:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 #7578ff, stop:1 #22d3ee);
}

QPushButton#btn_success {
    background-color: rgba(34, 197, 94, 0.18);
    color: #4ade80;
    border: 1px solid rgba(34, 197, 94, 0.42);
}

QPushButton#btn_success:hover {
    background-color: rgba(34, 197, 94, 0.32);
    color: #ffffff;
}

QPushButton#btn_danger {
    background-color: rgba(239, 68, 68, 0.15);
    color: #f87171;
    border: 1px solid rgba(239, 68, 68, 0.38);
}

QPushButton#btn_danger:hover {
    background-color: rgba(239, 68, 68, 0.30);
    color: #ffffff;
}

QPushButton#btn_warning {
    background-color: rgba(245, 158, 11, 0.16);
    color: #fbbf24;
    border: 1px solid rgba(245, 158, 11, 0.42);
}

QPushButton#btn_warning:hover {
    background-color: rgba(245, 158, 11, 0.30);
    color: #ffffff;
}

QPushButton#btn_help {
    background-color: rgba(99, 102, 241, 0.16);
    color: #a5b4fc;
    border: 1px solid rgba(99, 102, 241, 0.40);
    border-radius: 10px;
    padding: 0px;
    font-size: 11px;
    font-weight: 700;
    min-width: 20px;
    max-width: 20px;
    min-height: 20px;
    max-height: 20px;
}

QPushButton#btn_help:hover {
    background-color: rgba(99, 102, 241, 0.35);
    color: #ffffff;
}

/* Type selector buttons in Movimientos Actuales (Ingreso / Egreso / Neutro) */
QPushButton#type_income {
    background-color: #181a26;
    color: #94a3b8;
    border: 1px solid rgba(255, 255, 255, 0.10);
    padding: 5px 10px;
    font-size: 12px;
}
QPushButton#type_income:checked {
    background-color: rgba(34, 197, 94, 0.25);
    color: #4ade80;
    border: 1px solid #22c55e;
}

QPushButton#type_expense {
    background-color: #181a26;
    color: #94a3b8;
    border: 1px solid rgba(255, 255, 255, 0.10);
    padding: 5px 10px;
    font-size: 12px;
}
QPushButton#type_expense:checked {
    background-color: rgba(239, 68, 68, 0.25);
    color: #f87171;
    border: 1px solid #ef4444;
}

QPushButton#type_neutral {
    background-color: #181a26;
    color: #94a3b8;
    border: 1px solid rgba(255, 255, 255, 0.10);
    padding: 5px 10px;
    font-size: 12px;
}
QPushButton#type_neutral:checked {
    background-color: rgba(56, 189, 248, 0.22);
    color: #38bdf8;
    border: 1px solid #38bdf8;
}

/* Sidebar navigation buttons */
QPushButton#nav_btn {
    text-align: left;
    background-color: transparent;
    border: none;
    border-radius: 8px;
    padding: 10px 14px;
    color: #94a3b8;
    font-size: 13px;
    font-weight: 500;
}

QPushButton#nav_btn:hover {
    background-color: rgba(255, 255, 255, 0.05);
    color: #ffffff;
}

QPushButton#nav_btn:checked, QPushButton#nav_btn[active="true"] {
    background-color: rgba(99, 102, 241, 0.16);
    color: #a5b4fc;
    font-weight: 600;
    border-left: 3px solid #6366f1;
}

/* ── Form Controls (Inputs, Selects, Spinners, Checkboxes) ────────────── */
QLineEdit, QSpinBox, QDoubleSpinBox, QDateEdit, QDateTimeEdit, QComboBox, QTextEdit {
    background-color: #161622;
    border: 1px solid rgba(255, 255, 255, 0.12);
    border-radius: 8px;
    padding: 6px 10px;
    color: #f1f1f5;
}

QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QDateEdit:focus, QDateTimeEdit:focus, QComboBox:focus, QTextEdit:focus {
    border: 1px solid #6366f1;
    background-color: #1b1b2b;
}

QComboBox::drop-down {
    border: none;
    width: 24px;
}

QComboBox QAbstractItemView {
    background-color: #161622;
    border: 1px solid rgba(255, 255, 255, 0.16);
    border-radius: 8px;
    selection-background-color: #6366f1;
    color: #f1f1f5;
    padding: 4px;
}

QCheckBox, QRadioButton {
    color: #e2e8f0;
    spacing: 8px;
    background-color: transparent;
}

QCheckBox::indicator {
    width: 16px;
    height: 16px;
    border-radius: 4px;
    border: 1px solid rgba(255, 255, 255, 0.25);
    background-color: #161622;
}

QCheckBox::indicator:checked {
    background-color: #6366f1;
    border-color: #818cf8;
}

/* ── Menus (Category Dropdowns) ───────────────────────────────────────── */
QMenu {
    background-color: #181826;
    border: 1px solid rgba(255, 255, 255, 0.15);
    border-radius: 8px;
    padding: 6px;
    color: #f1f1f5;
}

QMenu::item {
    padding: 6px 14px;
    border-radius: 6px;
}

QMenu::item:selected {
    background-color: rgba(99, 102, 241, 0.30);
    color: #ffffff;
}

/* ── Tabs ─────────────────────────────────────────────────────────────── */
QTabWidget::pane {
    border: none;
}

QTabBar::tab {
    background-color: #161622;
    color: #94a3b8;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-bottom: none;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    padding: 8px 16px;
    margin-right: 4px;
    font-weight: 600;
}

QTabBar::tab:selected {
    background-color: rgba(99, 102, 241, 0.22);
    color: #ffffff;
    border-color: rgba(99, 102, 241, 0.5);
}

/* ── Tables & Views ───────────────────────────────────────────────────── */
QTableWidget, QTableView {
    background-color: #12121a;
    border: 1px solid rgba(255, 255, 255, 0.08);
    border-radius: 10px;
    gridline-color: rgba(255, 255, 255, 0.05);
    color: #e2e8f0;
    alternate-background-color: #151520;
}

QHeaderView::section {
    background-color: #181824;
    color: #94a3b8;
    padding: 8px 10px;
    border: none;
    border-bottom: 1px solid rgba(255, 255, 255, 0.1);
    font-weight: 600;
    font-size: 11px;
    text-transform: uppercase;
}

QTableWidget::item {
    padding: 6px 10px;
    border-bottom: 1px solid rgba(255, 255, 255, 0.04);
}

QTableWidget::item:selected {
    background-color: rgba(99, 102, 241, 0.22);
    color: #ffffff;
}

/* ── Progress Bars ────────────────────────────────────────────────────── */
QProgressBar {
    background-color: #20202e;
    border: none;
    border-radius: 6px;
    text-align: center;
    font-size: 11px;
    font-weight: 600;
    color: #ffffff;
    height: 14px;
}

QProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #6366f1, stop:1 #06b6d4);
    border-radius: 6px;
}

/* ── Scrollbars ───────────────────────────────────────────────────────── */
QScrollArea {
    background-color: transparent;
    border: none;
}

QScrollBar:vertical {
    border: none;
    background: #0d0e15;
    width: 8px;
    margin: 0px;
}

QScrollBar::handle:vertical {
    background: #2b2b3d;
    min-height: 24px;
    border-radius: 4px;
}

QScrollBar::handle:vertical:hover {
    background: #6366f1;
}

QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
}

QScrollBar:horizontal {
    border: none;
    background: #0d0e15;
    height: 8px;
}

QScrollBar::handle:horizontal {
    background: #2b2b3d;
    min-width: 24px;
    border-radius: 4px;
}
"""
