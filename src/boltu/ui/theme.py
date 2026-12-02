"""Charcoal dark theme palette and stylesheet for Boltu."""

from __future__ import annotations

PALETTE = {
    "bg_sidebar": "#101013",
    "bg_canvas": "#18181C",
    "bg_card": "#202026",
    "bg_card_alt": "#1B1B20",
    "bg_input": "#121216",
    "border": "#2C2C35",
    "border_subtle": "#24242C",
    "text_primary": "#F4F4F5",
    "text_muted": "#A1A1AA",
    "accent_bn_en": "#2EC4B6",
    "accent_en_bn": "#8B5CF6",
    "accent_bn_bn": "#F59E0B",
    "accent_en_en": "#3B82F6",
    "accent_brand": "#7B5CFF",
    "accent_warn": "#F59E0B",
    "accent_danger": "#EF4444",
}

DIRECTION_COLORS: dict[str, str] = {
    "bn_to_en": PALETTE["accent_bn_en"],
    "en_to_bn": PALETTE["accent_en_bn"],
    "bn_to_bn": PALETTE["accent_bn_bn"],
    "en_to_en": PALETTE["accent_en_en"],
}

APP_STYLESHEET = f"""
QMainWindow, QWidget#MainCanvas {{
    background-color: {PALETTE["bg_canvas"]};
    color: {PALETTE["text_primary"]};
    font-family: "Segoe UI", "Noto Sans Bengali", sans-serif;
    font-size: 13px;
}}
QFrame#Sidebar {{
    background-color: {PALETTE["bg_sidebar"]};
    border-right: 1px solid {PALETTE["border_subtle"]};
}}
QFrame#Card, QFrame#DictationItem {{
    background-color: {PALETTE["bg_card"]};
    border: 1px solid {PALETTE["border"]};
    border-radius: 12px;
}}
QFrame#ChecklistCard {{
    background-color: #0D0D10;
    border: 1px solid {PALETTE["border_subtle"]};
    border-radius: 12px;
}}
QFrame#HeroBanner {{
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0,
        stop:0 #26203A, stop:0.55 #202331, stop:1 #1A2B2C);
    border: 1px solid #35304D;
    border-radius: 14px;
}}
QLabel#PageTitle {{
    font-size: 21px;
    font-weight: 700;
    color: {PALETTE["text_primary"]};
}}
QLabel#SectionTitle {{
    font-size: 11px;
    font-weight: 700;
    letter-spacing: 0.8px;
    color: {PALETTE["text_muted"]};
}}
QLabel#MutedLabel {{
    font-size: 12px;
    color: {PALETTE["text_muted"]};
}}
QLabel#StatNumber {{
    font-size: 20px;
    font-weight: 700;
    color: {PALETTE["text_primary"]};
}}
QLabel#BadgePill {{
    background-color: {PALETTE["bg_card"]};
    border: 1px solid {PALETTE["border"]};
    border-radius: 10px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 600;
    color: {PALETTE["text_primary"]};
}}
QPushButton {{
    background-color: #27272F;
    color: {PALETTE["text_primary"]};
    border: 1px solid {PALETTE["border"]};
    border-radius: 8px;
    padding: 7px 14px;
    font-weight: 600;
}}
QPushButton:hover {{
    background-color: #32323D;
    border-color: #3E3E4B;
}}
QPushButton#NavBtn {{
    background-color: transparent;
    border: none;
    border-radius: 8px;
    padding: 9px 12px;
    text-align: left;
    color: {PALETTE["text_muted"]};
    font-weight: 600;
}}
QPushButton#NavBtn:hover {{
    background-color: #1B1B21;
    color: {PALETTE["text_primary"]};
}}
QPushButton#NavBtn:checked {{
    background-color: #23232B;
    color: {PALETTE["text_primary"]};
}}
QPushButton#ModePill {{
    background-color: {PALETTE["bg_card_alt"]};
    border: 1px solid {PALETTE["border"]};
    border-radius: 16px;
    padding: 6px 14px;
    color: {PALETTE["text_muted"]};
    font-size: 12px;
    font-weight: 600;
}}
QPushButton#ModePill:hover {{
    color: {PALETTE["text_primary"]};
    border-color: #424250;
}}
QPushButton#ModePill:checked {{
    background-color: #2A2542;
    border-color: {PALETTE["accent_brand"]};
    color: #FFFFFF;
}}
QPushButton#PrimaryAction {{
    background-color: {PALETTE["accent_brand"]};
    border-color: #937BFF;
    color: #FFFFFF;
    border-radius: 9px;
    padding: 8px 16px;
}}
QPushButton#PrimaryAction:hover {{
    background-color: #8A6EFF;
}}
QPushButton#DangerAction {{
    background-color: #B91C1C;
    border-color: #EF4444;
    color: #FFFFFF;
    border-radius: 9px;
    padding: 8px 16px;
}}
QPushButton#GhostBtn {{
    background-color: transparent;
    border: 1px solid {PALETTE["border"]};
    border-radius: 7px;
    padding: 4px 10px;
    font-size: 11px;
    color: {PALETTE["text_muted"]};
}}
QPushButton#GhostBtn:hover {{
    color: {PALETTE["text_primary"]};
    background-color: #27272F;
}}
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit {{
    background-color: {PALETTE["bg_input"]};
    color: {PALETTE["text_primary"]};
    border: 1px solid {PALETTE["border"]};
    border-radius: 8px;
    padding: 6px 10px;
    selection-background-color: {PALETTE["accent_brand"]};
}}
QScrollArea {{
    border: none;
    background: transparent;
}}
QCheckBox {{
    spacing: 8px;
    color: {PALETTE["text_primary"]};
}}
"""
