"""Centralized dark-glass theme constants and Qt stylesheet for Boltu."""

from __future__ import annotations

PALETTE = {
    "bg_primary": "#0A0E17",
    "bg_secondary": "#111827",
    "bg_card": "#161F30",
    "bg_input": "#0F1522",
    "border": "#26324A",
    "text_primary": "#F1F5F9",
    "text_muted": "#94A3B8",
    "accent_bn_en": "#10B981",
    "accent_bn_en_glow": "#06B6D4",
    "accent_en_bn": "#8B5CF6",
    "accent_en_bn_glow": "#EC4899",
    "accent_warn": "#F59E0B",
    "accent_danger": "#EF4444",
}

APP_STYLESHEET = f"""
QMainWindow, QWidget#DashboardRoot {{
    background-color: {PALETTE["bg_primary"]};
    color: {PALETTE["text_primary"]};
    font-family: "Segoe UI", "Noto Sans Bengali", sans-serif;
    font-size: 13px;
}}
QFrame#HeaderBar, QFrame#GlassCard {{
    background-color: {PALETTE["bg_card"]};
    border: 1px solid {PALETTE["border"]};
    border-radius: 12px;
}}
QLabel#TitleLabel {{
    font-size: 20px;
    font-weight: 700;
    color: {PALETTE["text_primary"]};
}}
QLabel#SubtitleLabel {{
    font-size: 12px;
    color: {PALETTE["text_muted"]};
}}
QLabel#PillBadge {{
    background-color: {PALETTE["bg_secondary"]};
    border: 1px solid {PALETTE["border"]};
    border-radius: 10px;
    padding: 4px 10px;
    font-size: 11px;
    font-weight: 600;
    color: {PALETTE["text_primary"]};
}}
QTabWidget::pane {{
    border: 1px solid {PALETTE["border"]};
    border-radius: 12px;
    background-color: {PALETTE["bg_secondary"]};
    padding: 8px;
}}
QTabBar::tab {{
    background-color: {PALETTE["bg_card"]};
    color: {PALETTE["text_muted"]};
    border: 1px solid {PALETTE["border"]};
    border-bottom: none;
    border-top-left-radius: 8px;
    border-top-right-radius: 8px;
    padding: 8px 16px;
    margin-right: 4px;
    font-weight: 600;
}}
QTabBar::tab:selected {{
    background-color: {PALETTE["bg_secondary"]};
    color: {PALETTE["text_primary"]};
    border-color: {PALETTE["accent_bn_en"]};
}}
QPushButton {{
    background-color: #1E293B;
    color: {PALETTE["text_primary"]};
    border: 1px solid {PALETTE["border"]};
    border-radius: 8px;
    padding: 8px 14px;
    font-weight: 600;
}}
QPushButton:hover {{
    background-color: #293548;
    border-color: #3B4C6B;
}}
QPushButton#PrimaryBnEn {{
    background-color: #059669;
    border-color: #10B981;
}}
QPushButton#PrimaryBnEn:hover {{
    background-color: #10B981;
}}
QPushButton#PrimaryEnBn {{
    background-color: #7C3AED;
    border-color: #8B5CF6;
}}
QPushButton#PrimaryEnBn:hover {{
    background-color: #8B5CF6;
}}
QPushButton#DangerBtn {{
    background-color: #B91C1C;
    border-color: #EF4444;
}}
QLineEdit, QComboBox, QSpinBox, QPlainTextEdit, QListWidget {{
    background-color: {PALETTE["bg_input"]};
    color: {PALETTE["text_primary"]};
    border: 1px solid {PALETTE["border"]};
    border-radius: 8px;
    padding: 6px 10px;
    selection-background-color: #059669;
}}
QCheckBox {{
    spacing: 8px;
    color: {PALETTE["text_primary"]};
}}
"""
