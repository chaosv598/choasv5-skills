"""Bundle the dashboard into one self-contained HTML file.

The generated file inlines CSS, Chart.js, dashboard data and app logic, so it
can be copied anywhere and opened directly via file:// with no server or
external network access.
"""

from __future__ import annotations

import re
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT_DIR = ROOT / "dist"
OUT_FILE = OUT_DIR / "vllm-ascend-nightly-dashboard.html"


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def inline_safe(text: str, tag: str) -> str:
    if re.search(rf"</{tag}", text, re.I):
        raise ValueError(f"inline {tag} content contains closing </{tag}> tag")
    return text


def main() -> None:
    html = read("index.html")
    css = inline_safe(read("assets/css/style.css"), "style")
    chart_js = inline_safe(read("assets/vendor/chart.umd.min.js"), "script")
    data_js = inline_safe(read("data/dashboard.js"), "script")
    app_js = inline_safe(read("assets/js/app.js"), "script")

    html = re.sub(
        r'<link\s+rel="stylesheet"\s+href="assets/css/style\.css"\s*/?>',
        lambda _m: "<style>\n" + css + "\n  </style>",
        html,
        count=1,
    )
    html = re.sub(
        r'<script\s+src="data/dashboard\.js"\s*></script>',
        lambda _m: "<script>\n" + data_js + "\n  </script>",
        html,
        count=1,
    )
    html = re.sub(
        r'<script\s+src="assets/vendor/chart\.umd\.min\.js"\s*></script>',
        lambda _m: "<script>\n" + chart_js + "\n  </script>",
        html,
        count=1,
    )
    html = re.sub(
        r'<script\s+src="assets/js/app\.js"\s*></script>',
        lambda _m: "<script>\n" + app_js + "\n  </script>",
        html,
        count=1,
    )

    if re.search(r'(?:src|href)="(?:assets/|data/)', html):
        raise ValueError("standalone bundle still references local assets")
    if "window.__DASHBOARD_DATA__" not in html:
        raise ValueError("standalone bundle is missing embedded dashboard data")

    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    html = html.replace(
        "<head>",
        f"<head>\n  <!-- Standalone bundle generated {stamp}. Open directly in a browser; no server needed. -->",
        1,
    )
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    OUT_FILE.write_text(html, encoding="utf-8")
    size_kb = OUT_FILE.stat().st_size / 1024
    print(f"wrote {OUT_FILE} ({size_kb:.1f} KiB)")


if __name__ == "__main__":
    main()
