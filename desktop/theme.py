"""Theme palettes + QSS for the native desktop UI (dark / light).

The dark palette mirrors the bundled HTML/CSS version (web/style.css): same
text/muted/pink/blue colours, 16px cards, 13px metric tiles, 6px pills, blue
local banner and chart colours.  ``set_theme(name)`` swaps module-level colour
constants; every widget and chart reads them at paint time, so a theme switch
is just: set_theme -> new QSS -> rebuild the UI.
"""

from __future__ import annotations

PALETTES: dict[str, dict[str, str]] = {
    "dark": {
        "BG": "#0b0c10",
        "FLOOR": "#11121e",
        "ACCENT": "#ff81b5",
        "AQUA": "#66dddc",
        "PANEL": "#1c1d2d",
        "PANEL_DARK": "#151624",
        "LINE": "#303146",
        "TEXT": "#eef0f7",
        "MUTED": "#b1b3cc",
        "MUTED_DARK": "#7d859a",
        "TICK": "#9b9db7",
        "PINK": "#ff66aa",
        "PINK_SOFT": "#ff9ac6",
        "GREEN": "#66e2ba",
        "YELLOW": "#ffd166",
        "RED": "#ff6b6b",
        "BLUE": "#66ccff",
        "PURPLE": "#b79aff",
        "MEDIAN": "#ffb86b",
        "TRACK": "#0e1017",
        "TRACK_BORDER": "#202432",
        "GRID": "#37394d",
        "GRID_V": "#1d202b",
        "AXIS": "#343849",
        "TABLE_HEAD": "#12141c",
        "TOPBAR_BG": "#1c1d2d",
        "INPUT_BG": "#0f1118",
        "HOVER_BG": "#292b41",
        "HOVER_BORDER": "#3b4154",
        "CARD_A": "rgba(26, 29, 41, 0.90)",
        "CARD_B": "rgba(18, 20, 28, 0.92)",
        "METRIC_BG": "rgba(20, 22, 31, 0.72)",
        "SCROLL": "#2a2f42",
        "PRIMARY_DISABLED_BG": "#4d2c3b",
        "PRIMARY_DISABLED_FG": "#93808a",
        "PILL_BG": "rgba(255, 102, 170, 0.08)",
        "PILL_BORDER": "rgba(255, 102, 170, 0.38)",
        "SELECTION": "rgba(255, 102, 170, 0.35)",
        "MODE_BTN_BG": "transparent",
        "SEGMENT_FG": "#061018",
        "WARN_TEXT": "#cbbd8d",
        "BANNER_TEXT": "#9fc7d8",
        "DIST_BG": "rgba(10, 12, 18, 0.28)",
        "DIST_BORDER": "rgba(39, 43, 58, 0.65)",
        "SKILL_ROW_BG": "rgba(10, 12, 18, 0.55)",
        "SKILL_ROW_BORDER": "rgba(39, 43, 58, 0.60)",
        "RADAR_GRID": "#41435a",
        "RADAR_OUTLINE": "#af6095",
        "RADAR_FILL": "rgba(255, 102, 170, 0.055)",
        "GLOW_PINK": "rgba(255, 102, 170, 0.14)",
        "GLOW_BLUE": "rgba(102, 204, 255, 0.10)",
        "GLOW_GREEN": "rgba(126, 231, 135, 0.05)",
    },
    "light": {
        "BG": "#f3f5fa",
        "FLOOR": "#f2f3fa",
        "ACCENT": "#b8306a",
        "AQUA": "#087e7d",
        "PANEL": "#ffffff",
        "PANEL_DARK": "#f1f4fa",
        "LINE": "#dde3ee",
        "TEXT": "#1b2030",
        "MUTED": "#5f687c",
        "MUTED_DARK": "#6b7488",
        "TICK": "#626b82",
        "PINK": "#ff66aa",
        "PINK_SOFT": "#c2185b",
        "GREEN": "#197a3d",
        "YELLOW": "#9a6700",
        "RED": "#c62828",
        "BLUE": "#2463c9",
        "PURPLE": "#6f42c1",
        "MEDIAN": "#b45309",
        "TRACK": "#e8ecf5",
        "TRACK_BORDER": "#d2d9e8",
        "GRID": "#e8ecf5",
        "GRID_V": "#eef1f8",
        "AXIS": "#c3cbdc",
        "TABLE_HEAD": "#eef1f8",
        "TOPBAR_BG": "rgba(255, 255, 255, 0.86)",
        "INPUT_BG": "#ffffff",
        "HOVER_BG": "#eef1f8",
        "HOVER_BORDER": "#b9c2d6",
        "CARD_A": "rgba(255, 255, 255, 0.94)",
        "CARD_B": "rgba(248, 249, 253, 0.96)",
        "METRIC_BG": "rgba(255, 255, 255, 0.80)",
        "SCROLL": "#c9d1e0",
        "PRIMARY_DISABLED_BG": "#f2c6d8",
        "PRIMARY_DISABLED_FG": "#8f7f86",
        "PILL_BG": "rgba(255, 102, 170, 0.10)",
        "PILL_BORDER": "rgba(255, 102, 170, 0.45)",
        "SELECTION": "rgba(255, 102, 170, 0.22)",
        "MODE_BTN_BG": "#ffffff",
        "SEGMENT_FG": "#ffffff",
        "WARN_TEXT": "#7a5b12",
        "BANNER_TEXT": "#3b5f96",
        "DIST_BG": "rgba(255, 255, 255, 0.65)",
        "DIST_BORDER": "rgba(221, 227, 238, 0.90)",
        "SKILL_ROW_BG": "rgba(255, 255, 255, 0.70)",
        "SKILL_ROW_BORDER": "rgba(221, 227, 238, 0.90)",
        "RADAR_GRID": "#e3e8f2",
        "RADAR_OUTLINE": "#efc2d7",
        "RADAR_FILL": "rgba(255, 102, 170, 0.06)",
        "GLOW_PINK": "rgba(255, 102, 170, 0.06)",
        "GLOW_BLUE": "rgba(102, 204, 255, 0.06)",
        "GLOW_GREEN": "rgba(126, 231, 135, 0.04)",
    },
}

_name = "dark"
# module-level colour constants (kept for existing `theme.X` references)
for _key, _value in PALETTES[_name].items():
    globals()[_key] = _value


def palette() -> dict[str, str]:
    return PALETTES[_name]


def current_theme() -> str:
    return _name


def set_theme(name: str) -> str:
    """Switch the active palette; returns the applied theme name."""
    global _name
    if name not in PALETTES:
        name = "dark"
    _name = name
    for key, value in PALETTES[name].items():
        globals()[key] = value
    return _name


def rgba(hex_color: str, alpha: float) -> str:
    """'#rrggbb' -> 'rgba(r, g, b, a)' (also passes through rgba() strings)."""
    value = str(hex_color).strip()
    if value.startswith("rgba("):
        return value
    value = value.lstrip("#")
    if len(value) == 3:
        value = "".join(ch * 2 for ch in value)
    try:
        r, g, b = int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16)
    except (ValueError, IndexError):
        return hex_color
    return f"rgba({r}, {g}, {b}, {alpha})"


def qss() -> str:
    p = palette()
    return f"""
* {{ outline: 0; }}
QWidget {{
  color: {p['TEXT']};
  font-family: "Segoe UI", "Microsoft YaHei UI", "Microsoft JhengHei UI", sans-serif;
  font-size: 13px;
}}
QMainWindow, QDialog {{ background: {p['BG']}; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {p['SCROLL']}; border-radius: 5px; min-height: 36px; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar:horizontal {{ background: transparent; height: 10px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {p['SCROLL']}; border-radius: 5px; min-width: 36px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}

QPushButton#brandButton {{
  border: none;
  background: transparent;
  padding: 0;
  margin: 0;
}}
QPushButton#brandButton:hover {{ background: transparent; }}

QFrame#card {{
  background: {p['PANEL']};
  border: none;
  border-radius: 14px;
}}
QFrame#profileTabs {{
  background: {p['FLOOR']}; border: none; border-radius: 9px;
}}
QPushButton[role="smallTab"] {{
  padding: 4px 10px; font-size: 12px; color: {p['MUTED']};
  border: 1px solid transparent; border-radius: 7px;
}}
QPushButton[role="smallTab"]:checked {{
  background: {p['SCROLL']}; color: {p['TEXT']}; font-weight: 650;
}}
QPushButton[role="smallTab"]:hover {{ color:{p['ACCENT']}; }}
QPushButton[role="quiet"] {{
  padding: 5px 7px; border-radius: 7px; border: 1px solid transparent;
  color: {p['MUTED']}; font-size: 13px;
}}
QPushButton[role="quiet"]:hover {{ background: {p['HOVER_BG']}; color: {p['ACCENT']}; }}
QLabel[role="legend"] {{ color: {p['MUTED']}; font-size:14px; }}
QLabel[role="numeric"] {{ font-size: 17px; font-weight: 700; }}
QFrame#metric {{
  background: {p['METRIC_BG']};
  border: 1px solid {p['LINE']};
  border-radius: 13px;
}}
QFrame#localBanner {{
  background: {rgba(p['BLUE'], 0.07)};
  border: 1px solid {rgba(p['BLUE'], 0.35)};
  border-radius: 12px;
}}
QFrame#warnCard {{ border-color: {rgba(p['YELLOW'], 0.40)}; }}
QFrame#segmented {{
  border: 1px solid {p['LINE']};
  border-radius: 10px;
  background: transparent;
}}
QFrame#distPanel {{
  background: {p['DIST_BG']};
  border: 1px solid {p['DIST_BORDER']};
  border-radius: 10px;
}}
QFrame#skillRow {{
  background: {p['SKILL_ROW_BG']};
  border: 1px solid {p['SKILL_ROW_BORDER']};
  border-radius: 9px;
}}
QFrame#setupRow {{
  background: {p['PANEL_DARK']};
  border: 1px solid {p['LINE']};
  border-radius: 10px;
}}
QFrame#modRow {{
  background: {p['PANEL_DARK']};
  border: 1px solid {p['LINE']};
  border-radius: 10px;
}}
QFrame#modRow[active="true"] {{ border-color: {rgba(p['PINK'], 0.50)}; }}
QFrame#setupSection {{ border-top: 1px solid {p['LINE']}; }}

QLabel {{ background: transparent; }}
QLabel[role="muted"] {{ color: {p['MUTED']}; font-size: 12px; }}
QLabel[role="tiny"] {{ color: {p['MUTED']}; font-size: 12px; }}
QLabel[role="brand"] {{ font-size: 18px; font-weight: 800; }}
QLabel[role="cardTitle"] {{ color: {p['TEXT']}; font-size: 16px; font-weight: 700; }}
QLabel[role="metricTitle"] {{ color: {p['TEXT']}; font-size: 11px; font-weight: 500; }}
QLabel[role="metricValue"] {{ color: {p['TEXT']}; font-size: 19px; font-weight: 750; }}
QLabel[role="metricSub"] {{ color: {p['MUTED_DARK']}; font-size: 11px; }}
QLabel[role="playerName"] {{ color: {p['TEXT']}; font-size: 27px; font-weight: 800; }}
QLabel[role="playerSub"] {{ color: {p['MUTED']}; font-size: 13px; }}
QLabel[role="ppValue"] {{ color: {p['PINK_SOFT']}; font-size: 42px; font-weight: 800; }}
QLabel[role="ppLabel"] {{ color: {p['MUTED']}; font-size: 11px; }}
QLabel[role="warn"] {{ color: {p['WARN_TEXT']}; font-size: 12px; }}
QLabel[role="setupError"] {{ color: {p['RED']}; font-size: 12px; }}
QLabel[role="setupOk"] {{ color: {p['GREEN']}; font-size: 12px; }}
QLabel[role="heroKicker"] {{ color: {p['PINK']}; font-size: 12px; font-weight: 700; }}
QLabel[role="heroSub"] {{ color: {p['MUTED']}; font-size: 16px; }}
QLabel[role="localTitle"] {{ color: {p['BLUE']}; font-size: 13px; font-weight: 700; }}
QLabel[role="bannerText"] {{ color: {p['BANNER_TEXT']}; font-size: 12px; }}
QLabel[role="panelLabel"] {{ color: {p['MUTED']}; font-size: 11px; font-weight: 700; }}
QLabel[role="skillAxis"] {{ color: {p['TEXT']}; font-size: 14px; font-weight: 750; }}
QLabel[role="skillPct"] {{ color: {p['TEXT']}; font-size: 14px; font-weight: 750; }}
QLabel[role="footnote"] {{ color: {p['TICK']}; font-size: 12px; }}

QLineEdit, QComboBox {{
  background: {p['INPUT_BG']};
  border: 1px solid {p['LINE']};
  border-radius: 10px;
  padding: 9px 12px;
  color: {p['TEXT']};
  selection-background-color: {p['SELECTION']};
  selection-color: {p['TEXT']};
}}
QLineEdit:focus, QComboBox:focus {{ border-color: {rgba(p['PINK'], 0.65)}; }}
QLineEdit#homeInput {{ padding: 14px 18px; border-radius: 12px; font-size: 15px; }}
QComboBox#localSelect {{ padding: 4px 8px; border-radius: 8px; }}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox QAbstractItemView {{
  background: {p['PANEL']};
  color: {p['TEXT']};
  border: 1px solid {p['LINE']};
  selection-background-color: {p['HOVER_BG']};
  outline: 0;
}}

QPushButton {{
  background: transparent;
  border: 1px solid {p['LINE']};
  border-radius: 10px;
  padding: 9px 15px;
  color: {p['TEXT']};
}}
QPushButton:hover {{ border-color: {p['HOVER_BORDER']}; background: {p['HOVER_BG']}; }}
QPushButton:pressed {{ background: {p['HOVER_BG']}; }}
QPushButton[role="primary"] {{
  background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {p['PINK']}, stop:1 #ff4f96);
  border: 1px solid transparent;
  color: #170a10;
  font-weight: 700;
}}
QPushButton[role="primary"]:hover {{ background: #ff7ab5; }}
QPushButton[role="primary"]:pressed {{ background: #ff5aa0; }}
QPushButton[role="primary"]:disabled {{ background: {p['PRIMARY_DISABLED_BG']}; color: {p['PRIMARY_DISABLED_FG']}; }}
QPushButton[role="primarySmall"] {{
  background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {p['PINK']}, stop:1 #ff4f96);
  border: 1px solid transparent;
  color: #170a10;
  font-weight: 700;
  padding: 6px 12px;
  font-size: 12px;
  border-radius: 8px;
}}
QPushButton[role="primarySmall"]:hover {{ background: #ff7ab5; }}
QPushButton[role="big"] {{ padding: 13px 22px; font-size: 16px; border-radius: 10px; }}
QPushButton[role="bigPrimary"] {{
  background: qlineargradient(x1:0, y1:0, x2:1, y2:1, stop:0 {p['PINK']}, stop:1 #ff4f96);
  border: 1px solid transparent;
  color: #170a10;
  font-weight: 700;
  padding: 13px 22px;
  font-size: 16px;
  border-radius: 10px;
}}
QPushButton[role="bigPrimary"]:hover {{ background: #ff7ab5; }}
QPushButton[role="localBig"] {{
  padding: 13px 22px;
  font-size: 16px;
  font-weight: 700;
  border-radius: 10px;
  border: 1px solid {p['LINE']};
  background: {p['PANEL']};
}}
QPushButton[role="localBig"]:hover {{
  border-color: {p['PINK']};
  color: {p['PINK_SOFT']};
  background: {rgba(p['PINK'], 0.07)};
}}
QPushButton[role="icon"] {{
  padding: 0;
  border-radius: 8px;
  min-width: 26px;
  max-width: 26px;
  min-height: 26px;
  max-height: 26px;
  font-size: 13px;
}}
QPushButton[role="closeBig"] {{
  padding: 0;
  border-radius: 999px;
  min-width: 36px;
  max-width: 36px;
  min-height: 36px;
  max-height: 36px;
  font-size: 15px;
}}
QPushButton[role="icon"]:hover, QPushButton[role="closeBig"]:hover {{
  border-color: {p['PINK']};
  color: {p['PINK_SOFT']};
  background: {rgba(p['PINK'], 0.10)};
}}
QPushButton[role="segment"] {{
  border-radius: 8px;
  padding: 4px 10px;
  font-size: 12px;
  border-color: transparent;
  background: {p['MODE_BTN_BG']};
  color: {p['MUTED']};
}}
QPushButton[role="segment"]:hover {{ background: {p['HOVER_BG']}; border-color: transparent; }}
QPushButton[role="segment"]:checked {{
  border-color: transparent;
  color: {p['SEGMENT_FG']};
  font-weight: 750;
  background: {p['BLUE']};
}}
QPushButton[role="topbarButton"] {{ padding: 6px 9px; font-size: 12px; border-radius: 8px; border: 1px solid transparent; color:{p['MUTED']}; }}
QPushButton[role="topbarButton"]:hover {{ color: {p['TEXT']}; }}
QPushButton[role="topbarButton"]:checked {{ color:{p['ACCENT']}; background:{p['HOVER_BG']}; }}
QPushButton[role="topbarButton"]::menu-indicator {{ image: none; width: 0px; }}
QPushButton[role="modPick"] {{
  padding: 0;
  min-width: 30px;
  max-width: 30px;
  min-height: 28px;
  max-height: 28px;
  border-radius: 8px;
  font-size: 13px;
  color: {p['MUTED']};
}}
QPushButton[role="modPick"][kind="in"]:hover {{ border-color: {rgba(p['GREEN'], 0.6)}; color: {p['GREEN']}; }}
QPushButton[role="modPick"][kind="out"]:hover {{ border-color: {rgba(p['RED'], 0.6)}; color: {p['RED']}; }}
QPushButton[role="modPick"][kind="in"]:checked {{
  background: {rgba(p['GREEN'], 0.16)};
  border-color: {p['GREEN']};
  color: {p['GREEN']};
}}
QPushButton[role="modPick"][kind="out"]:checked {{
  background: {rgba(p['RED'], 0.15)};
  border-color: {p['RED']};
  color: {p['RED']};
}}
QPushButton[role="platform"] {{
  padding: 12px 10px;
  border-radius: 10px;
  font-weight: 700;
  font-size: 13px;
  background: {p['METRIC_BG']};
}}
QPushButton[role="platform"]:hover {{ border-color: {p['PINK']}; color: {p['PINK_SOFT']}; }}
QPushButton[role="platform"]:checked {{
  background: {rgba(p['BLUE'], 0.12)};
  border-color: {p['BLUE']};
  color: {p['BLUE']};
}}
QFrame#sectionBar {{ background: transparent; border: none; }}
QPushButton[role="nav"], QPushButton[role="inline"] {{
  padding: 7px 9px;
  font-size: 13px;
  font-weight: 600;
  border-radius: 8px;
  border: 1px solid transparent;
  color: {p['MUTED']};
}}
QPushButton[role="inline"] {{ color: {p['PINK_SOFT']}; }}
QPushButton[role="nav"]:hover {{ color: {p['TEXT']}; background: {p['HOVER_BG']}; }}
QPushButton[role="nav"]:checked {{
  color: {p['TEXT']};
  border-bottom: 3px solid {p['ACCENT']};
  border-radius: 0px;
}}
QPushButton[role="activity"] {{
  color: {p['BLUE']};
  font-size: 13px;
  background: {rgba(p['BLUE'], 0.06)};
  border-color: {rgba(p['BLUE'], 0.24)};
  padding: 5px 12px;
}}
QPushButton[role="activity"]:hover {{ background: {rgba(p['BLUE'], 0.14)}; }}
QPushButton:focus, QPushButton[role]:focus {{ border-color: {p['PINK_SOFT']}; }}
QPushButton:disabled {{ color: {p['MUTED_DARK']}; border-color: {p['LINE']}; }}

QMenu {{
  background: {p['PANEL']};
  color: {p['TEXT']};
  border: 1px solid {p['LINE']};
  padding: 4px;
}}
QMenu::item {{ padding: 6px 18px 6px 10px; border-radius: 6px; }}
QMenu::item:selected {{ background: {p['HOVER_BG']}; }}
QMenu::item:disabled {{ color: {p['MUTED_DARK']}; }}
QMenu::indicator {{ width: 12px; height: 12px; }}
QMenu::indicator:checked {{ background: {p['PINK']}; border-radius: 3px; border: 1px solid {p['PINK']}; }}
QMenu::indicator:unchecked {{ background: transparent; border-radius: 3px; }}

QProgressBar {{
  background: {p['TRACK']};
  border: 1px solid {p['TRACK_BORDER']};
  border-radius: 5px;
  height: 8px;
  text-align: center;
  color: transparent;
}}
QProgressBar::chunk {{
  border-radius: 4px;
  background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 {p['PINK']}, stop:1 #ff4f96);
}}

QTableWidget {{
  background: transparent;
  border: none;
  gridline-color: transparent;
  color: {p['TEXT']};
  selection-background-color: {rgba(p['PINK'], 0.10)};
  selection-color: {p['TEXT']};
  outline: 0;
}}
/* No per-item color here: QSS would override QTableWidgetItem foreground
   roles (pink pp / red miss / green-yellow accuracy). */
QTableWidget::item {{ padding: 4px 6px; border-bottom: 1px solid {rgba(p['LINE'], 0.55)}; }}
QHeaderView {{ background: transparent; }}
QHeaderView::section {{
  background: transparent;
  color: {p['MUTED']};
  border: none;
  border-bottom: 1px solid {p['LINE']};
  padding: 8px 6px;
  font-size: 11px;
  font-weight: 600;
}}
QHeaderView::section:hover {{ color: {p['TEXT']}; }}
QTableCornerButton::section {{ background: transparent; border: none; }}

QToolTip {{
  background: {p['PANEL']};
  color: {p['TEXT']};
  border: 1px solid {p['LINE']};
  border-radius: 6px;
  padding: 5px 8px;
  font-size: 12px;
}}
QMessageBox {{ background: {p['PANEL']}; }}
"""
