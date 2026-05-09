# coding: utf-8
from typing import Optional, List

from PyQt5.QtCore import QSettings
from PyQt5.QtWidgets import QApplication
from PyQt5.QtGui import QFont, QFontDatabase

DEFAULT_BASE_FONT_SIZE = 9
DEFAULT_FONT_FAMILIES: List[str] = [
    "Microsoft YaHei",
    "SimHei",
    "SimSun",
    "Arial Unicode MS",
    "DejaVu Sans",
]


def _get_auto_font_scale() -> float:
    """根据屏幕分辨率自动推断字体缩放倍率"""
    app = QApplication.instance()
    if app is None:
        return 1.0

    screen = app.desktop().screenGeometry()
    width = screen.width()

    if width >= 3840:  # 4K及以上分辨率
        return 1.8
    if width >= 2560:  # 2K分辨率
        return 1.4
    if width >= 1920:  # 1080P分辨率
        return 1.0
    return 0.8


def get_ui_font_scale(settings: Optional[QSettings] = None) -> float:
    """获取UI字体缩放倍率（0表示自动）"""
    app = QApplication.instance()
    if settings is None:
        settings = QSettings('KHQuant', 'StockAnalyzer')

    try:
        scale = settings.value('ui_font_scale', 0.0, type=float)
    except Exception:
        scale = 0.0

    if scale and scale > 0:
        effective_scale = float(scale)
    else:
        effective_scale = None
        if app is not None:
            cached_auto = app.property("ui_font_scale_auto")
            try:
                if cached_auto is not None:
                    effective_scale = float(cached_auto)
            except Exception:
                effective_scale = None
        if effective_scale is None:
            effective_scale = _get_auto_font_scale()
            if app is not None:
                app.setProperty("ui_font_scale_auto", effective_scale)

    if app is not None:
        app.setProperty("ui_font_scale_effective", effective_scale)
    return effective_scale


def apply_app_font(
    scale: Optional[float] = None,
    base_size: int = DEFAULT_BASE_FONT_SIZE,
    families: Optional[List[str]] = None
) -> Optional[QFont]:
    """应用全局字体设置并返回已设置的字体"""
    app = QApplication.instance()
    if app is None:
        return None

    if scale is None:
        scale = get_ui_font_scale()

    point_size = max(8, int(round(base_size * float(scale))))
    families = families or DEFAULT_FONT_FAMILIES

    font = None
    db = QFontDatabase()
    try:
        available_families = set(db.families())
    except Exception:
        available_families = set()

    for family in families:
        if family in available_families:
            font = QFont(family, point_size)
            break

    if font is None:
        font = QFont()
        font.setPointSize(point_size)

    app.setFont(font)
    app.setProperty("ui_font_scale_effective", scale)
    return font

