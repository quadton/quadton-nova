"""Design tokens and the Qt stylesheet for the NOVA desktop UI."""

from __future__ import annotations

FONT_STACK = '"Inter", "Segoe UI", "Ubuntu", "Helvetica Neue", sans-serif'
MONO_STACK = '"JetBrains Mono", "Cascadia Code", "Consolas", "DejaVu Sans Mono", monospace'

BG = "#0b0d10"
SURFACE = "#12151a"
SURFACE_ALT = "#171b22"
BORDER = "#242a33"
TEXT = "#e6e9ef"
MUTED = "#8b94a3"
ACCENT = "#5b8cff"
ACCENT_SOFT = "#1b2540"
SUCCESS = "#3ecf8e"
WARNING = "#e5b567"
DANGER = "#ef6b6b"

STYLESHEET = f"""
* {{
    font-family: {FONT_STACK};
    font-size: 13px;
    color: {TEXT};
}}
QMainWindow, QWidget#Root {{
    background: {BG};
}}
QWidget {{
    background: transparent;
}}
QFrame#Sidebar {{
    background: {SURFACE};
    border-right: 1px solid {BORDER};
}}
QLabel#BrandMark {{
    font-size: 18px;
    font-weight: 700;
    letter-spacing: 2px;
    color: {TEXT};
}}
QLabel#BrandSub {{
    color: {MUTED};
    font-size: 11px;
    letter-spacing: 1px;
}}
QPushButton#NavButton {{
    text-align: left;
    padding: 9px 12px;
    border: none;
    border-radius: 8px;
    color: {MUTED};
    background: transparent;
    font-size: 13px;
}}
QPushButton#NavButton:hover {{
    background: {SURFACE_ALT};
    color: {TEXT};
}}
QPushButton#NavButton:checked {{
    background: {ACCENT_SOFT};
    color: {TEXT};
    font-weight: 600;
}}
QFrame#Card {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 12px;
}}
QLabel#PageTitle {{
    font-size: 22px;
    font-weight: 700;
}}
QLabel#PageSubtitle {{
    color: {MUTED};
    font-size: 12px;
}}
QLabel#CardTitle {{
    color: {MUTED};
    font-size: 11px;
    letter-spacing: 1px;
    text-transform: uppercase;
}}
QLabel#StatValue {{
    font-size: 24px;
    font-weight: 600;
}}
QLabel#Muted {{
    color: {MUTED};
}}
QLabel#Pill {{
    background: {SURFACE_ALT};
    border: 1px solid {BORDER};
    border-radius: 9px;
    padding: 2px 8px;
    color: {MUTED};
    font-size: 11px;
}}
QLabel#ErrorText {{
    color: {DANGER};
}}
QPushButton {{
    background: {SURFACE_ALT};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 7px 13px;
    color: {TEXT};
}}
QPushButton:hover {{
    border-color: {ACCENT};
}}
QPushButton:disabled {{
    color: {MUTED};
    border-color: {BORDER};
}}
QPushButton#Primary {{
    background: {ACCENT};
    border: 1px solid {ACCENT};
    color: #ffffff;
    font-weight: 600;
}}
QPushButton#Primary:hover {{
    background: #6d9aff;
}}
QPushButton#Danger {{
    background: transparent;
    border: 1px solid {DANGER};
    color: {DANGER};
}}
QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox {{
    background: {SURFACE_ALT};
    border: 1px solid {BORDER};
    border-radius: 8px;
    padding: 7px 9px;
    selection-background-color: {ACCENT};
}}
QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{
    border-color: {ACCENT};
}}
QTextBrowser {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 10px;
    padding: 12px;
}}
QListWidget, QTreeView, QTableWidget {{
    background: {SURFACE};
    border: 1px solid {BORDER};
    border-radius: 10px;
    outline: none;
    alternate-background-color: {SURFACE_ALT};
}}
QListWidget::item, QTreeView::item {{
    padding: 7px 8px;
    border-radius: 6px;
}}
QListWidget::item:selected, QTreeView::item:selected, QTableWidget::item:selected {{
    background: {ACCENT_SOFT};
    color: {TEXT};
}}
QHeaderView::section {{
    background: {SURFACE_ALT};
    color: {MUTED};
    border: none;
    padding: 6px;
    font-size: 11px;
    letter-spacing: 1px;
}}
QTabWidget::pane {{
    border: 1px solid {BORDER};
    border-radius: 10px;
    background: {SURFACE};
}}
QTabBar::tab {{
    background: transparent;
    color: {MUTED};
    padding: 8px 14px;
}}
QTabBar::tab:selected {{
    color: {TEXT};
    border-bottom: 2px solid {ACCENT};
}}
QScrollBar:vertical {{
    background: transparent;
    width: 10px;
    margin: 2px;
}}
QScrollBar::handle:vertical {{
    background: {BORDER};
    border-radius: 5px;
    min-height: 30px;
}}
QScrollBar::add-line, QScrollBar::sub-line {{
    height: 0;
}}
QProgressBar {{
    background: {SURFACE_ALT};
    border: 1px solid {BORDER};
    border-radius: 4px;
    height: 8px;
    text-align: center;
}}
QProgressBar::chunk {{
    background: {ACCENT};
    border-radius: 4px;
}}
QToolTip {{
    background: {SURFACE_ALT};
    border: 1px solid {BORDER};
    color: {TEXT};
}}
"""


def markdown_css() -> str:
    return f"""
    body {{ color: {TEXT}; font-family: {FONT_STACK}; font-size: 13px; line-height: 1.5; }}
    h1, h2, h3 {{ color: {TEXT}; margin: 12px 0 6px 0; }}
    code {{ background: {SURFACE_ALT}; color: #c8d3f5; font-family: {MONO_STACK}; padding: 1px 4px; }}
    pre {{ background: {SURFACE_ALT}; border: 1px solid {BORDER}; padding: 10px; }}
    a {{ color: {ACCENT}; }}
    blockquote {{ color: {MUTED}; border-left: 3px solid {BORDER}; margin-left: 0; padding-left: 10px; }}
    table {{ border-collapse: collapse; }}
    th, td {{ border: 1px solid {BORDER}; padding: 5px 8px; }}
    """
