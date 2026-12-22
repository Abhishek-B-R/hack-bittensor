"""JSON and static HTML reports."""

from .build import SCHEMA, build_report, price_comparison
from .html import render_html

__all__ = ["SCHEMA", "build_report", "price_comparison", "render_html"]
