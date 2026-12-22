"""JSON and static HTML reports."""

from .build import SCHEMA, build_report, finite_json, price_comparison
from .html import render_html

__all__ = ["SCHEMA", "build_report", "finite_json", "price_comparison", "render_html"]
