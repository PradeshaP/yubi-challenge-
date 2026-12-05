from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_dashboard_source_uses_safe_react_rendering_and_real_api_routes():
    source = (ROOT / "frontend" / "src" / "main.jsx").read_text(encoding="utf-8")
    assert "dangerouslySetInnerHTML" not in source
    for route in ("/api/overview", "/api/results", "/api/policies", "/api/performance"):
        assert route in source


def test_dashboard_build_output_exists_after_verified_build():
    assert (ROOT / "frontend" / "dist" / "index.html").exists()


def test_dashboard_build_includes_the_declared_favicon():
    source = (ROOT / "frontend" / "index.html").read_text(encoding="utf-8")
    assert 'href="/favicon.svg"' in source
    assert (ROOT / "frontend" / "dist" / "favicon.svg").exists()
