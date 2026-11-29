"""Shared CSS resources and ordered stylesheet composition."""

from typing import cast

from rcssmin import cssmin


def compact_css(css: str, *, compact: bool) -> str:
    """Minify CSS syntax only when compact output is requested."""
    return cast(str, cssmin(css)) if compact else css


BASE_CSS_TEMPLATE = """@page {
  margin-top: 5pt;
  margin-bottom: 5pt;
}
body {
  font-size: 1em;
  margin: 0 5pt;
  padding: 0;
}
h1, h2 {
  font-weight: bold;
  line-height: 1.2;
  text-align: center;
  text-indent: 0;
  page-break-after: avoid;
}
h1 {
  font-size: 2em;
  margin: 1em 0;
}
h2 {
  font-size: 1.5em;
  margin: 0.8em 0;
}
p {
  line-height: 1.5;
  text-indent: $text_indent;
  margin: 0 0 0.5em;
  padding: 0;
}
"""

COVER_CSS = """
      @page { margin: 0; padding: 0; }
      html, body { margin: 0; padding: 0; height: 100%; }
      svg { display: block; }
    """

LEFT_HEADING_CSS = """h2 {
  text-align: left;
}
"""

DECORATED_HEADING_CSS = """h2 .chapter-number, h2 .chapter-title {
  display: block;
}
h2.chapter-heading {
  font-size: 1.25em;
  font-weight: normal;
  line-height: 1.2;
  margin: 1.2em 0 1.5em;
  page-break-inside: avoid;
}
.chapter-number {
  font-size: 0.82em;
  font-weight: normal;
  letter-spacing: 0.12em;
  padding-left: 0.12em;
  opacity: 0.65;
}
.chapter-rule {
  display: block;
  width: 6.5em;
  max-width: 60%;
  height: 1px;
  margin: 0.5em auto 0.55em;
  opacity: 0.5;
}
.chapter-title {
  font-size: 1.2em;
  font-weight: bold;
  line-height: 1.25;
  letter-spacing: 0.05em;
  padding-left: 0.05em;
}
"""

FADE_LINE_CSS = """.chapter-rule {
  background: currentColor;
  background: linear-gradient(to right, transparent, currentColor 50%, transparent);
}
"""

DIAMOND_RULE_CSS = """.chapter-rule {
  position: relative;
  height: 0.4em;
}
.chapter-rule:before, .chapter-rule:after {
  content: "";
  position: absolute;
  top: 50%;
  width: 40%;
  border-top: 1px solid;
}
.chapter-rule:before {
  left: 0;
}
.chapter-rule:after {
  right: 0;
}
"""

DIAMOND_LINE_CSS = (
    DIAMOND_RULE_CSS
    + """.chapter-diamond {
  position: absolute;
  top: 50%;
  left: 50%;
  width: 0.30em;
  height: 0.30em;
  margin: -0.15em 0 0 -0.15em;
  border: 1px solid;
  box-sizing: border-box;
  transform: rotate(45deg);
}
"""
)


def stylesheet(indent: bool, *append: str, compact: bool = False) -> str:
    """Compose base CSS followed by overrides in caller-supplied order."""
    base = BASE_CSS_TEMPLATE.replace('$text_indent', '2em' if indent else '0')
    return compact_css(base + ''.join(append), compact=compact)
