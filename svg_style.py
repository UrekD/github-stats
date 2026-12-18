#!/usr/bin/python3
"""
Shared SVG scaffolding for the extra stat cards.

Follows the same theming trick as templates/overview.svg: the root element
carries id="gh-dark-mode-only", and the README references the file with a
#gh-dark-mode-only / #gh-light-mode-only fragment so GitHub can pick the right
variant per theme. The :target selector flips the palette in dark mode.
"""

BASE_STYLE = """
svg {
  font-family: -apple-system, BlinkMacSystemFont, Segoe UI, Helvetica, Arial,
    sans-serif, Apple Color Emoji, Segoe UI Emoji;
  font-size: 14px;
  line-height: 21px;
  color: rgb(88, 96, 105);
}

#background {
  width: calc(100% - 10px);
  height: calc(100% - 10px);
  fill: white;
  stroke: rgb(225, 228, 232);
  stroke-width: 1px;
  rx: 6px;
  ry: 6px;
}

#gh-dark-mode-only:target #background {
  fill: #0d1117;
  stroke: #30363d;
}

.title {
  font-size: 14px;
  font-weight: 600;
  fill: rgb(3, 102, 214);
}

#gh-dark-mode-only:target .title {
  fill: #58a6ff;
}

.label {
  font-size: 12px;
  fill: rgb(88, 96, 105);
}

#gh-dark-mode-only:target .label {
  fill: #c9d1d9;
}

.value {
  font-size: 12px;
  font-weight: 600;
  fill: rgb(3, 102, 214);
}

#gh-dark-mode-only:target .value {
  fill: #58a6ff;
}

.muted {
  font-size: 11px;
  fill: rgb(140, 149, 157);
}

.bar-track {
  fill: rgb(235, 238, 240);
  rx: 3px;
  ry: 3px;
}

#gh-dark-mode-only:target .bar-track {
  fill: #21262d;
}

.bar {
  fill: rgb(3, 102, 214);
  rx: 3px;
  ry: 3px;
}

#gh-dark-mode-only:target .bar {
  fill: #58a6ff;
}

.grid-line {
  stroke: rgb(225, 228, 232);
  stroke-width: 1px;
}

#gh-dark-mode-only:target .grid-line {
  stroke: #21262d;
}

.cell-0 {
  fill: rgb(235, 238, 240);
}

#gh-dark-mode-only:target .cell-0 {
  fill: #161b22;
}

.cell-1 {
  fill: #9be9a8;
}

.cell-2 {
  fill: #40c463;
}

.cell-3 {
  fill: #30a14e;
}

.cell-4 {
  fill: #216e39;
}
"""


def card(width: int, height: int, title: str, body: str) -> str:
    """
    Wrap a body fragment in a themed card.

    :param width: SVG width in pixels
    :param height: SVG height in pixels
    :param title: heading text shown at the top of the card
    :param body: raw SVG markup for the card contents
    """
    return f"""<svg id="gh-dark-mode-only" width="{width}" height="{height}" xmlns="http://www.w3.org/2000/svg">
<style>{BASE_STYLE}</style>
<rect id="background" x="5" y="5" />
<text class="title" x="20" y="30">{title}</text>
{body}
</svg>
"""
