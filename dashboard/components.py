"""Reusable rendering: cards, tables, charts and the page furniture around them.

Everything here takes a frame or a figure and draws it. Nothing here decides what a
number means -- that is `metrics` -- so a view can be restyled without touching a total.
"""
from __future__ import annotations

import html
import os
import re
import textwrap
from datetime import datetime
from pathlib import Path

import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from dashboard.config import DESCRIPTIONS, PAGE_KICKERS
from dashboard.styles import BLUE_RAMP, CAT_SLATE, RED_BLUE, ROOT_COLOURS, TAGS, UNKNOWN_OWNER, esc
from dashboard.taxonomy import COUNTRY_ISO, COUNTRY_LATLON, GLOBAL, plural, shorten




def page_header(title):
    kicker, accent = PAGE_KICKERS.get(title, ("Dashboard", "#8ab4f8"))
    st.markdown(
        f"<div class='page-hero' style='--accent:{accent}'><div class='page-kicker'><span class='dot'></span>{kicker}</div>"
        f"<h1>{title}</h1><p>{DESCRIPTIONS.get(title,'')}</p></div>",
        unsafe_allow_html=True,
    )


def add_section(title, desc="", accent="#8ab4f8"):
    # An empty `desc` used to render an empty `<p>`, which the card's flex gap then
    # spaces as though it held a sentence. A heading with no description is a heading.
    body = f"<p>{desc}</p>" if desc else ""
    st.markdown(f"<div class='section-card' style='--accent:{accent}'><h3>{title}</h3>{body}</div>", unsafe_allow_html=True)


def kpis(items, columns=None):
    """A row of cards, on one row. `columns` sizes the grid to the count.

    The default five-column grid is right for the KPI strips, which are always five
    cards. Everything else is a variable count, and both auto-fitting and assuming five
    get it wrong: auto-fit wrapped a five-card row to four-plus-one on any window
    narrower than about 1200px, and a fixed five leaves a hole when there are four.
    Passing the count keeps the row a row at any width the dashboard is read at.
    """
    cards = [kpi_card(l, v, f, a) for l, v, f, a in items]
    style = f" style='grid-template-columns:repeat({columns},minmax(0,1fr))'" if columns else ""
    st.markdown("<div class='kpi-grid'" + style + ">" + "".join(cards) + "</div>", unsafe_allow_html=True)


def kpi_card(label, value, foot, accent):
    """One card's markup. The single source for it, so the plain grid above and the
    clickable row below cannot drift into two slightly different cards."""
    return (f"<div class='kpi' style='--accent:{accent}'><div class='kpi-label'>{esc(label)}</div>"
            f"<div class='kpi-num'>{esc(value)}</div><div class='kpi-foot'>{esc(foot)}</div></div>")


def clickable_kpis(items, keys, row, available=()):
    """A row of cards where the WHOLE CARD is the click target, not a button beside it.

    Returns the key of the card clicked this run, or None.

    Streamlit cannot attach a callback to arbitrary HTML, so the first cut put a small
    button under each card. The owner's answer was that the card itself should open its
    own breakdown, which leaves two ways to do it and only one that is safe.

    A plain `<a href="?card=...">` would make the card clickable with no widget at all,
    and it is the wrong answer here: a real anchor navigates the page, Streamlit hands
    back a fresh session, and every sidebar filter resets. The filters are the one thing
    on this dashboard that has already cost a round of "I had to constantly refresh the
    tab", so a popup that silently clears them is a worse bug than the one it fixes.

    So: a real `st.button` per card, laid over the card and made invisible. The click
    stays inside the session, the filter state is untouched, and the button keeps its
    label in the accessibility tree -- the text is hidden with `color:transparent` and a
    zero font size rather than by removing it, so a screen reader still announces which
    card it is opening. Each card sits in its own `st.container(key=...)`, which is what
    the stylesheet positions the overlay against.

    A card with no payload (the filter left it nothing to break down) renders as a plain
    card with no overlay, rather than a click that opens an empty panel.
    """
    clicked = None
    with st.container(key=f"kpi-row-{row}"):
        for column, (item, key) in zip(st.columns(len(items)), zip(items, keys)):
            label, value, foot, accent = item
            with column:
                if key not in available:
                    st.markdown(kpi_card(label, value, foot, accent), unsafe_allow_html=True)
                    continue
                with st.container(key=f"kpi-hit-{key}"):
                    st.markdown(kpi_card(label, value, foot, accent), unsafe_allow_html=True)
                    if st.button(f"Break down {label}", key=f"kpi-open-{key}", width="stretch"):
                        clicked = key
    return clicked


def excel_bar_table(df, label_col, value_col="Records", extras=None, label_head=None,
                    value_head="Total emails", height=None, total_row=True, variant=None,
                    totals=None, wrap=(), raw=(), classes=None, caption=None):
    """A ranked table whose last-but-one column is a bar drawn inside the cell.

    `extras` are the columns carried between the label and the bar; the default picks
    up the complaint/inquiry split wherever a table has it. `height` caps the table and
    scrolls it in place -- which is how a full list of every account stays on an
    executive page without either truncating it or costing thirty rows of scroll. It is
    a scroll box rather than a collapsed expander on purpose: a collapsed expander is
    laid out at zero height, so `innerText` reads empty and `audit_pages.py` stops
    reconciling every row it hides.

    `wrap` names the columns that hold a sentence rather than a value. Without it the
    `wide` variant sets `white-space:nowrap` on every cell, so a column of explanations
    pushed the table sideways off the panel and the reader scrolled horizontally to
    read a sentence -- the single worst thing on this page. A wrapped column is
    left-aligned and bounded, and the rest of the table keeps its one-line rows.

    `raw` names the columns whose value is already HTML and must not be escaped -- the
    owner pills, and nothing else. Everything a customer or an analyst typed goes
    through `esc()`; only strings this module builds itself may skip it.
    """
    if df.empty or label_col not in df.columns or value_col not in df.columns:
        st.info("No data available for this view."); return
    max_v = max(float(df[value_col].max()), 1)
    extra = [c for c in (extras if extras is not None
                         else ("Complaints", "Inquiries", "Misses", "Reported timely"))
             if c in df.columns]
    wrap = tuple(wrap); raw = tuple(raw); classes = classes or {}
    klass_of = {}
    for c in extra:
        names = (["wrap"] if c in wrap else []) + ([classes[c]] if c in classes else [])
        klass_of[c] = f" class='{' '.join(names)}'" if names else ""
    rows = []
    for _, r in df.iterrows():
        width = float(r[value_col]) / max_v * 100
        cells = "".join(f"<td{klass_of[c]}>{r[c] if c in raw else esc(r[c])}</td>" for c in extra)
        rows.append(f"<tr><td>{esc(r[label_col])}</td>{cells}"
                    f"<td class='bar-cell'><div class='bar-box' style='--w:{width:.1f}%'><span>{esc(r[value_col])}</span></div></td>"
                    f"<td>{esc(r.get('% of Total',''))}</td></tr>")
    if total_row and len(df):
        # Summed here rather than by a generic helper, because the share column is a
        # formatted string: "29.5%" cannot be added up after the fact, and the total of
        # a column of shares is 100% of whatever base the table was built from, not the
        # sum of the strings in it.
        #
        # `totals` overrides a column's sum with the true figure, for the one table whose
        # rows deliberately double-count: an email naming two accounts appears on both
        # their rows, so the columns add to more than the tracker holds. Adding the
        # column up there would print a total that contradicts every other number on the
        # page, which is exactly what a total row exists to prevent.
        def foot(col):
            if totals and col in totals:
                return int(totals[col])
            if pd.api.types.is_numeric_dtype(df[col]):
                return int(pd.to_numeric(df[col], errors="coerce").fillna(0).sum())
            return None
        sums = "".join(f"<td{klass_of[c]}>{esc(v)}</td>" if (v := foot(c)) is not None
                       else f"<td{klass_of[c]}></td>" for c in extra)
        grand = foot(value_col)
        rows.append(f"<tr class='total'><td>Total</td>{sums}<td>{esc(grand)}</td>"
                    f"<td>{'100%' if '% of Total' in df.columns else ''}</td></tr>")
    heads = "".join(f"<th{klass_of[c]}>{esc(c)}</th>" for c in extra)
    box = f" style='max-height:{int(height)}px;overflow-y:auto'" if height else ""
    if height and total_row:
        variant = f"{variant} stickytotal" if variant else "stickytotal"
    klass = "excel-table" + (f" {variant}" if variant else "")
    st.markdown(f"<div class='table-wrap'{box}><table class='{klass}'><thead><tr>"
                f"<th>{esc(label_head or label_col)}</th>" + heads +
                f"<th>{esc(value_head)}</th><th>% of Total</th></tr></thead><tbody>" + "".join(rows) +
                "</tbody></table></div>", unsafe_allow_html=True)
    if caption:
        st.caption(caption)


def cell(v):
    """One display string per value.

    A date column read from the CSV arrives as a Timestamp, and str() on that prints
    "2026-01-09 00:00:00" -- a midnight time on every row of the tracker that means
    nothing and crowds the column. Whole floats lose their trailing ".0" for the same
    reason, and a missing value renders as empty rather than "nan".
    """
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    # pd.NaT satisfies isinstance(v, datetime) as well as the Timestamp check above,
    # and strftime raises on it -- so both date branches have to guard, not just one.
    # Nothing rendered a date column containing blanks until Resolution Date arrived,
    # which is why this only surfaced now.
    if isinstance(v, (pd.Timestamp, datetime)):
        return "" if pd.isna(v) else v.strftime("%d-%b-%Y")
    if isinstance(v, float) and v == int(v):
        return str(int(v))
    text = str(v)
    return "" if text in {"nan", "NaT", "None"} else text


def styled_table(df, max_rows=None, height=None, variant=None, wrap=(), styles=None,
                 total_row=False):
    """Render any dataframe as a clean bordered table matching the Excel dashboard's table style.

    `variant="wide"` is for a grid with more columns than fit the panel -- the tracker's
    eighteen. The default table is `width:100%`, which squeezes those columns until every
    multi-word cell wraps and the rows come out two and three lines tall; the wide variant
    sizes to its content and scrolls sideways instead, so each row is one line.
    `variant="record"` is the one-record card: two columns, left-aligned and wrapping,
    because centring a paragraph of Comments across half the page is unreadable.
    `variant="wide grid"` adds the Complaint Tracker's restyle on top of `wide`: hairline
    row separators instead of a full box grid, top-aligned cells and a sticky first column.
    `wrap` names the columns that may wrap inside a bounded width rather than being held
    to one line, so a long value is shown whole instead of cut. `styles` gives a column one
    more cell class -- `num` for tabular figures so dates line up down the column, `key` for
    the monospace Jira key.
    """
    if df is None or df.empty:
        st.info("No data available for this view."); return
    show = df.head(max_rows) if max_rows else df
    styles = styles or {}
    klasses = []
    for c in show.columns:
        names = (["wrap"] if c in wrap else []) + ([styles[c]] if c in styles else [])
        klasses.append(f" class='{' '.join(names)}'" if names else "")
    head = "".join(f"<th{k}>{esc(c)}</th>" for c, k in zip(show.columns, klasses))
    # A wrapped cell's text goes inside a div, because `max-height` on a `td` is advisory
    # -- the cell still grows to its content. The div is what the grid variant caps.
    wrapped = [c in wrap for c in show.columns]
    last = len(show) - 1
    mark = " class='total'"
    body = "".join(
        "<tr" + (mark if total_row and i == last else "") + ">" + "".join(
            f"<td{k}><div class='cell'>{esc(cell(v))}</div></td>" if w else f"<td{k}>{esc(cell(v))}</td>"
            for v, k, w in zip(row, klasses, wrapped)) + "</tr>"
        for i, row in enumerate(show.itertuples(index=False))
    )
    wrap_style = f" style='max-height:{height}px;overflow-y:auto'" if height else ""
    klass = f"excel-table {variant}" if variant else "excel-table"
    st.markdown(f"<div class='table-wrap'{wrap_style}><table class='{klass}'><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>", unsafe_allow_html=True)
    if max_rows and len(df) > max_rows:
        st.caption(f"Showing {max_rows} of {len(df)} rows — use the download button below for the full set.")


def chart(df, label_col, value_col="Records", title="", x_title="Records"):
    if df.empty or label_col not in df.columns or value_col not in df.columns:
        st.info(f"Chart cannot be rendered because required fields are missing: {label_col}, {value_col}."); return None
    # When the table carries the complaint/inquiry split, stack it so the bar shows what
    # the total is made of rather than hiding it behind one number.
    parts = [c for c in ("Complaints", "Inquiries") if c in df.columns]
    keep = [label_col, value_col] + parts
    data = df[keep].dropna(subset=[label_col, value_col]).head(20).copy()
    if data.empty: st.info("No chartable records available for this view."); return None
    data[label_col] = data[label_col].astype(str)
    if parts:
        fig = px.bar(data, x=parts, y=label_col, orientation="h", text_auto=True, title=title,
                     color_discrete_map={"Complaints": "#8ab4f8", "Inquiries": "#f6c177"})
        fig.update_layout(barmode="stack", legend_title_text="",
                          legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0))
    else:
        fig = px.bar(data, x=value_col, y=label_col, orientation="h", text=value_col, title=title, color_discrete_sequence=["#8ab4f8"])
    fig.update_yaxes(categoryorder="total ascending", tickfont=dict(size=13, color="#f3f4f6"), gridcolor="#303846", title="")
    fig.update_xaxes(tickfont=dict(size=12, color="#f3f4f6"), gridcolor="#303846", title=x_title)
    fig.update_traces(opacity=.92, cliponaxis=False, marker_line_width=0)
    if not parts: fig.update_traces(textposition="outside")
    fig.update_layout(template="plotly_dark", plot_bgcolor="#1b1f26", paper_bgcolor="#1b1f26", font=dict(color="#f3f4f6", size=13), margin=dict(l=20, r=60, t=64 if parts else 44, b=28), height=max(360, min(760, len(data) * 38 + 150)), showlegend=bool(parts))
    st.plotly_chart(fig, width="stretch")
    return fig


def heatmap(grid, title="", unit="record"):
    """A grid of magnitudes wants a heatmap, not sixteen coloured bars.

    Sixteen sub-types is far past the point where categorical colour stays readable, and
    a single sequential hue also shows the *sparsity* -- People and Product barely
    overlap -- which a ranked bar chart cannot say at all.

    **A sequential ramp is legal HERE and banned on the nominal bars**, which is worth
    saying because the two look like the same decision. `z` is a quantity and the grid
    is a matrix, so the ramp encodes the number rather than restating a bar's own
    length; `text_auto` prints that number in every cell, so nothing rests on colour
    alone and a reader who cannot separate two steps still has the figure.

    `unit` names what one cell counts, because the hover is read on its own and
    "12 record(s)" over a grid of confirmed misses is a different claim from 12 misses.
    """
    if grid is None or grid.empty:
        st.info("Chart cannot be rendered because required fields are missing: Sub-type, Root Cause.")
        return None
    fig = px.imshow(grid.values, x=list(grid.columns), y=list(grid.index),
                    color_continuous_scale=BLUE_RAMP, aspect="auto", text_auto=True, title=title)
    fig.update_traces(xgap=2, ygap=2,  # the 2px surface gap between fills
                      hovertemplate="%{y} · %{x}<br>%{z} " + unit + "(s)<extra></extra>")
    fig.update_xaxes(side="top", tickfont=dict(size=13, color="#f3f4f6"), title="")
    fig.update_yaxes(tickfont=dict(size=12, color="#f3f4f6"), title="")
    fig.update_layout(template="plotly_dark", plot_bgcolor="#1b1f26", paper_bgcolor="#1b1f26",
                      font=dict(color="#f3f4f6", size=13), coloraxis_showscale=False,
                      margin=dict(l=20, r=30, t=70, b=30),
                      height=max(380, len(grid.index) * 32 + 150))
    st.plotly_chart(fig, width="stretch")
    return fig


def proportion_bar(frame, label_col, part_col, whole_col, part_name, rest_name, title=""):
    """A ratio per row, drawn to a common 100% width.

    These are ratios, not categories: a two-slice pie is the classic wrong answer and a
    grouped bar makes the reader divide. Rows share a baseline, so a glance ranks them.
    """
    if frame is None or frame.empty:
        st.info(f"Chart cannot be rendered because required fields are missing: {label_col}.")
        return None
    data = frame.copy()
    data["_part"] = data[part_col] / data[whole_col] * 100
    data["_rest"] = 100 - data["_part"]
    part_hue, rest_hue = RED_BLUE
    fig = go.Figure()
    fig.add_trace(go.Bar(y=data[label_col], x=data["_part"], orientation="h", name=part_name,
                         marker=dict(color=part_hue, line=dict(width=2, color="#1b1f26")),
                         text=[f"{v:.0f}%" for v in data["_part"]], textposition="inside",
                         insidetextanchor="middle", textfont=dict(color="#1b1f26", size=12),
                         customdata=data[[part_col, whole_col]].values,
                         hovertemplate="%{y}<br>%{customdata[0]} of %{customdata[1]}<extra></extra>"))
    fig.add_trace(go.Bar(y=data[label_col], x=data["_rest"], orientation="h", name=rest_name,
                         marker=dict(color=rest_hue, line=dict(width=2, color="#1b1f26")),
                         hoverinfo="skip"))
    fig.update_xaxes(ticksuffix="%", range=[0, 100], tickfont=dict(size=12, color="#f3f4f6"),
                     gridcolor="#303846", title="")
    fig.update_yaxes(tickfont=dict(size=13, color="#f3f4f6"), title="")
    fig.update_layout(barmode="stack", template="plotly_dark", plot_bgcolor="#1b1f26",
                      paper_bgcolor="#1b1f26", font=dict(color="#f3f4f6", size=13), title=title,
                      legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0), legend_title_text="",
                      margin=dict(l=20, r=40, t=70, b=30),
                      height=max(320, len(data) * 40 + 150))
    st.plotly_chart(fig, width="stretch")
    return fig


def downloads(df, name, fig=None):
    # The plotly toolbar hint used to print beside every download row, including the many
    # that sit under a table with no chart anywhere near them.
    c1, c2 = st.columns([1, 1]) if fig is not None else (st.container(), None)
    # The Owner column carries pill markup for the screen. A CSV full of "<span class=..."
    # is not a download anybody can open in Excel, so the tags come off on the way out
    # and the cell reads "Product 12 People 3".
    export = df.copy()
    for col in export.columns:
        if export[col].dtype == object:
            export[col] = export[col].map(
                lambda v: TAGS.sub(" ", v).strip() if isinstance(v, str) and "<" in v else v)
    c1.download_button("Download table CSV", export.to_csv(index=False).encode(), f"{name}.csv", "text/csv", key=f"csv_{name}")
    if fig is not None:
        c2.download_button("Download chart HTML", fig.to_html().encode(), f"{name}_chart.html", "text/html", key=f"chart_{name}")


def add_rule():
    """A full-width hairline between sections.

    The heading card alone was not enough separation: on a page this long the eye lost
    which chart a table belonged to, and two adjacent sections read as one.
    """
    st.markdown("<div class='section-rule'></div>", unsafe_allow_html=True)


def driver_bar(frame, colour, title="", slots=None, xmax=None):
    """A compact bar of one root cause's drivers, all in that root's colour.

    One hue per chart on purpose: the root cause is already named on the card above, so
    colouring the drivers against each other would say a difference that is not there.

    **The meaning is a second line under each driver, not only a hover.** It was on the
    hover alone, and when the month chart's tooltip was cut back to counts the reasons
    had to land somewhere that stays still -- a hover inside a dialog is the same
    transient thing one level down. The driver carries the row in full size and the
    reason sits under it quieter and smaller, which is the `fault-why` arrangement the
    delivered-but-wrong rows already use. The hover keeps it too, for the count and the
    share.
    """
    if frame is None or frame.empty:
        st.caption("No confirmed miss for this root cause in the current filter.")
        return None
    data = frame.copy()
    # Plotly's hover label does not wrap and is not clipped to the panel, so a long
    # meaning ran off both edges of a third-width column and lost its own ends. Wrapping
    # it here is the only thing that keeps the tooltip inside the card.
    data["_hover"] = data["What it means"].map(
        lambda t: "<br>".join(textwrap.wrap(str(t), 44)) or "")
    data["_count"] = data["Misses"].map(lambda n: plural(int(n), "confirmed miss", "confirmed misses"))
    # The tick label is two lines. `automargin` sizes the gutter to whichever is wider,
    # so neither is clipped. The cap is 56 because the longest `CAUSE_WHY` is 48: at 46
    # it cut two of them mid-word ("captured, but it never reached the analyst...") and
    # a sentence that stops mid-thought is the fault this repo already records against
    # ellipsis truncation. It is a guard against a future long entry, not a trim of the
    # current ones -- nothing is shortened today.
    data["_tick"] = [
        f"{esc(str(d))}<br><span style='font-size:10.5px;color:#808894'>"
        f"{esc(shorten(str(w), 56))}</span>" if str(w).strip() else esc(str(d))
        for d, w in zip(data["Driver"], data["What it means"])]
    fig = px.bar(data, x="Misses", y="_tick", orientation="h", text="Misses",
                 title=title, color_discrete_sequence=[colour],
                 custom_data=["_hover", "% of Total", "_count", "Driver"],
                 category_orders={"_tick": list(data["_tick"])})
    fig.update_traces(opacity=.93, marker_line_width=0, cliponaxis=False,
                      textposition="outside", textfont=dict(size=12, color="#f3f4f6"),
                      # `%{y}` is now the two-line HTML label, so the hover reads the
                      # plain driver out of customdata instead of repeating the markup.
                      hovertemplate="<b>%{customdata[3]}</b> — %{customdata[2]}, "
                                    "%{customdata[1]}<br>%{customdata[0]}<extra></extra>")
    fig.update_yaxes(tickfont=dict(size=12.5, color="#f3f4f6"), gridcolor="#303846", title="",
                     automargin=True, ticklabelposition="outside")
    # One x scale across all three panels. Each chart used to autoscale, so Process's
    # 2-miss bar drew almost as long as Product's 24 -- three panels side by side are
    # read as a comparison whether or not they are labelled one, and bar length is the
    # thing a reader takes from a bar chart before the number beside it. The axis stays
    # hidden; the count still rides on the end of every bar.
    fig.update_xaxes(visible=False, range=[0, (xmax or float(data["Misses"].max())) * 1.16])
    # `slots` pads the axis to the longest of the three lists rather than stretching this
    # one's bars to fill the panel: three charts of equal height whose bars are three
    # different thicknesses compare their own shapes, not their numbers. The padding is
    # empty space below the last bar, which reads as "this root cause has fewer kinds".
    rows = max(slots or len(data), len(data))
    # px numbers the categories from the bottom, so the padded slots have to be added
    # below the shortest list rather than above it -- otherwise a root cause with two
    # drivers draws them at the foot of an empty panel.
    fig.update_yaxes(range=[len(data) - rows - 0.5, len(data) - 0.5])
    # hovermode "y" so the tooltip fires anywhere along the row, not only on the bar:
    # a one-miss bar is fourteen pixels wide, and the rows a reader most wants explained
    # -- Other, Needs Review -- are exactly the short ones.
    fig.update_layout(template="plotly_dark", plot_bgcolor="#1b1f26", paper_bgcolor="#1b1f26",
                      font=dict(color="#f3f4f6", size=12), showlegend=False, hovermode="y",
                      hoverlabel=dict(bgcolor="#11151b", bordercolor=colour, align="left",
                                      font=dict(color="#f3f4f6", size=12)),
                      margin=dict(l=0, r=40, t=8, b=6),
                      # 46 a row, not 38: every tick is two lines now.
                      height=max(180, rows * 46 + 36))
    st.plotly_chart(fig, width="stretch")
    return fig


def stacked_bar(frame, label_col, parts, colours, title="", x_title="Records", rows=8):
    """A ranked horizontal bar broken into named parts.

    `chart()` stacks the complaint/inquiry split and nothing else; this takes any set of
    part columns, which is what lets one account's bar say *why* it was missed rather
    than only how often.
    """
    parts = [c for c in parts if c in frame.columns]
    if frame.empty or label_col not in frame.columns or not parts:
        st.info(f"Chart cannot be rendered because required fields are missing: {label_col}.")
        return None
    data = frame.head(rows).copy()
    data[label_col] = data[label_col].astype(str)
    fig = px.bar(data, x=parts, y=label_col, orientation="h", title=title,
                 color_discrete_map=colours)
    # Eleven series wrap the legend onto three rows. Above the plot those rows land on
    # the title; below the axis they have the whole bottom margin to themselves.
    rows_of_legend = max(1, (len(parts) + 3) // 4)
    fig.update_layout(barmode="stack", legend_title_text="",
                      legend=dict(orientation="h", yanchor="top", y=-0.13, x=0))
    fig.update_yaxes(categoryorder="total ascending", tickfont=dict(size=13, color="#f3f4f6"),
                     gridcolor="#303846", title="")
    fig.update_xaxes(tickfont=dict(size=12, color="#f3f4f6"), gridcolor="#303846", title=x_title)
    fig.update_traces(opacity=.92, cliponaxis=False, marker_line_width=0,
                      hovertemplate="%{y}<br>%{fullData.name}: %{x}<extra></extra>")
    fig.update_layout(template="plotly_dark", plot_bgcolor="#1b1f26", paper_bgcolor="#1b1f26",
                      font=dict(color="#f3f4f6", size=13),
                      margin=dict(l=20, r=40, t=56, b=46 + 26 * rows_of_legend),
                      height=max(360, min(780, len(data) * 40 + 190 + 26 * rows_of_legend)))
    st.plotly_chart(fig, width="stretch")
    return fig


# The two entry-stage gaps already have one colour each on this dashboard: the
# miss-bucket chart gives `Source Coverage` BLUE_RAMP[4] and `Keyword Update` the step
# below it, as one family, because both mean "it never reached a person". They are read
# from `styles` here rather than from `MISS_BUCKETS`, which is `metrics` -- and
# `metrics` imports `components`, so reaching back for it would close the import loop
# this package has no cycle in. That is the rule applied, not worked around: a segment
# colour is a DRAWING decision, which is why `RATE_PARTS` already sits here and takes
# its two steps from the same place. Marker sizes ride along, because the larger one
# has to be the source dot for a tie to nest rather than hide.
# The keyword dot is HOLLOW rather than a second filled hue, which a screenshot forced.
# Two steps of one ramp read as two bars on the miss-bucket chart and as one colour at
# 10px: the swatches in the legend were barely distinguishable, so SIZE was carrying the
# whole distinction and a reader meeting the chart cold had nothing to learn it from.
# An outline is a shape, not a hue, so it costs the one-palette rule nothing -- and it
# nests exactly on a tie, where the small ring sits inside the large disc and both
# values are visible at one point. Five rows need that today.
GAP_PARTS = (("Source gap", BLUE_RAMP[4], 15, True), ("Keyword gap", BLUE_RAMP[3], 11, False))


def gap_dumbbell(grid, title="", x_title="Confirmed misses"):
    """One ROW per event type, two dots: the source gap and the keyword gap.

    **Not a bar, on the owner's ask of 06-Dec-2026, and not a heatmap either** -- the
    grid was built first and refused. What is left after both is the classic form for
    two values on one category, and it happens to be the one that answers this block's
    question directly: the dot that sits further right is the gap to spend against, and
    the DISTANCE between them is how lopsided that choice is. A bar pair makes a reader
    compare two lengths from a shared origin; here the gap itself is the finding.

    **It also survives the data that killed the scatter.** Five event types sit on
    (0, 1) and two more on (1, 1), which collides as points on a plane -- but each type
    owns a row here, so a tie is two dots on ONE line and nothing is hidden. The source
    marker is drawn larger than the keyword one so that where the two values are equal
    the smaller nests inside rather than vanishing behind it.

    **Every row prints both counts at its right edge**, which is `flow_bar()`'s outside
    total applied to the same problem for the same reason: a 0 and a 1 are about eight
    percent of this axis apart, so labels beside the dots would collide on exactly the
    rows a reader most wants to check. The words name which is which, so the row reads
    without the legend and nothing rests on colour alone.
    """
    if grid is None or grid.empty:
        st.info("Chart cannot be rendered because required fields are missing: Event type.")
        return None
    rows = list(grid.index.astype(str))
    src = [int(v) for v in grid["Source gap"]]
    kwd = [int(v) for v in grid["Keyword gap"]]
    fig = go.Figure()
    # The connector first, so the dots sit on top of it rather than under it.
    for name, a, b in zip(rows, src, kwd):
        fig.add_trace(go.Scatter(x=[min(a, b), max(a, b)], y=[name, name], mode="lines",
                                 line=dict(color="#303846", width=3),
                                 hoverinfo="skip", showlegend=False))
    for (label, hue, size, filled), values in zip(GAP_PARTS, (src, kwd)):
        fig.add_trace(go.Scatter(
            x=values, y=rows, mode="markers", name=label,
            marker=dict(color=hue if filled else "#1b1f26", size=size,
                        line=dict(width=0 if filled else 2.4, color=hue)),
            hovertemplate="%{y}<br>" + label + ": %{x}<extra></extra>"))
    widest = max(src + kwd + [1])
    fig.add_trace(go.Scatter(
        x=[widest * 1.04] * len(rows), y=rows, mode="text",
        text=[f"{a} source · {b} keyword" for a, b in zip(src, kwd)],
        textposition="middle right", textfont=dict(size=12, color="#b6beca"),
        hoverinfo="skip", showlegend=False))
    # The axis is padded to the right to hold the end labels, and its TICKS are capped
    # at the data instead of running on through that padding. Left to plotly the scale
    # printed 14 and 16 under a chart whose largest value is 12, which reads as room the
    # data could occupy -- a reader judging how bad Bankruptcy is against an axis that
    # goes further than anything ever has.
    step = 1 if widest <= 6 else 2
    fig.update_xaxes(range=[-widest * .05, widest * 1.44], tickfont=dict(size=12, color="#f3f4f6"),
                     tickmode="array", tickvals=list(range(0, widest + 1, step)),
                     gridcolor="#303846", title=x_title, zeroline=False)
    fig.update_yaxes(autorange="reversed", tickfont=dict(size=13, color="#f3f4f6"),
                     gridcolor="#303846", title="")
    fig.update_layout(template="plotly_dark", plot_bgcolor="#1b1f26", paper_bgcolor="#1b1f26",
                      font=dict(color="#f3f4f6", size=13), title=title,
                      title_y=.985, title_yanchor="top", title_x=0,
                      legend=dict(orientation="h", y=1.02, yanchor="bottom", x=0,
                                  font=dict(size=12)),
                      hovermode="closest",
                      margin=dict(l=20, r=30, t=92 if title else 30, b=36),
                      height=max(340, len(rows) * 36 + 140))
    # Drawn here and returned, which is `heatmap()`'s contract and not an accident:
    # every chart function in this module renders itself and hands the figure back for
    # `downloads()` to attach. Returning without drawing cost a smoke_app failure --
    # both pages came up one chart short, which is exactly what that minimum is for.
    st.plotly_chart(fig, width="stretch")
    return fig


def ranked_bar(frame, label_col, value_col, colours=None, title="", x_title="Records",
               height_per=38):
    """One bar per category, longest first, each in its own colour.

    A donut stops working past about six slices, and there are eleven kinds of miss once
    the residue bucket is gone. A ranked bar takes as many categories as the taxonomy
    has, keeps every name readable on the axis, and still shows the share -- which is
    what the ring was for.
    """
    if frame is None or frame.empty or label_col not in frame.columns:
        st.info(f"Chart cannot be rendered because required fields are missing: {label_col}.")
        return None
    data = frame.copy()
    data[label_col] = data[label_col].astype(str)
    fig = px.bar(data, x=value_col, y=label_col, orientation="h", title=title,
                 text=value_col, color=label_col,
                 color_discrete_map=colours or {},
                 category_orders={label_col: list(data[label_col])})
    fig.update_yaxes(tickfont=dict(size=13, color="#f3f4f6"), gridcolor="#303846", title="")
    fig.update_xaxes(tickfont=dict(size=12, color="#f3f4f6"), gridcolor="#303846", title=x_title)
    fig.update_traces(opacity=.92, cliponaxis=False, marker_line_width=0,
                      textposition="outside", textfont=dict(size=13, color="#f3f4f6"),
                      hovertemplate="%{y}<br>%{x}<extra></extra>")
    fig.update_layout(template="plotly_dark", plot_bgcolor="#1b1f26", paper_bgcolor="#1b1f26",
                      font=dict(color="#f3f4f6", size=13), showlegend=False,
                      margin=dict(l=20, r=70, t=56 if title else 20, b=34),
                      height=max(320, len(data) * height_per + 130))
    st.plotly_chart(fig, width="stretch")
    return fig


def grouped_bar(frame, label_col, series, colours, title="", x_title="Customer emails"):
    """Two bars per row, so "how many, and how many of those went wrong" is one picture.

    The sunburst that stood here was two rings of unequal wedges, and past the biggest
    four every label was too small to print. This says the same thing in a form a reader
    does not have to be taught: every sub-type on the axis, nothing folded away.
    """
    series = [c for c in series if c in frame.columns]
    if frame is None or frame.empty or not series:
        st.info(f"Chart cannot be rendered because required fields are missing: {label_col}.")
        return None
    data = frame.copy()
    data[label_col] = data[label_col].astype(str)
    fig = px.bar(data, x=series, y=label_col, orientation="h", barmode="group", title=title,
                 text_auto=True, color_discrete_map=colours,
                 category_orders={label_col: list(data[label_col])})
    fig.update_yaxes(tickfont=dict(size=12, color="#f3f4f6"), gridcolor="#303846", title="")
    fig.update_xaxes(tickfont=dict(size=12, color="#f3f4f6"), gridcolor="#303846", title=x_title)
    fig.update_traces(opacity=.92, cliponaxis=False, marker_line_width=0,
                      textfont=dict(size=11), textposition="outside",
                      hovertemplate="%{y}<br>%{fullData.name}: %{x}<extra></extra>")
    fig.update_layout(template="plotly_dark", plot_bgcolor="#1b1f26", paper_bgcolor="#1b1f26",
                      font=dict(color="#f3f4f6", size=13), legend_title_text="",
                      legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0),
                      margin=dict(l=20, r=70, t=86, b=34),
                      height=max(420, len(data) * 46 + 180))
    st.plotly_chart(fig, width="stretch")
    return fig



def detail_panel(card):
    """Draw one card popup from the payload `metrics.card_details()` built.

    One anatomy on all eight, because eight panels that each invent their own shape are
    eight things a reader has to learn: the chain that says where the figure sits in the
    funnel, the question, the figure with its base, one short sentence, a rule, the stat
    cards, a rule, and one footer line carrying the arithmetic and the single caveat.

    The number leads on every card and its label sits under it. The panels this replaced
    put each figure at the right edge of a line of prose, which is the arrangement where
    the words are read and the number is not.

    Drawing only. Every number arrives formatted; nothing here adds, divides or rounds.
    """
    chain = " <span class='pop-sep'>&rsaquo;</span> ".join(
        f"<span class='{'pop-here' if here else ''}'>{esc(str(t))}</span>" for t, here in card.get("chain", []))
    out = [f"<div class='pop'><div class='pop-chain'>{chain}</div>",
           f"<div class='pop-q'>{esc(card['question'])}</div>",
           f"<div class='pop-hero'><div class='pop-num'>{esc(card['hero'])}</div>"
           f"<div class='pop-base'>{card.get('base', '')}</div></div>"]
    if card.get("lead"):
        out.append(f"<div class='pop-lead' style='--accent:{card['accent']}'>{card['lead']}</div>")
    out.append("<div class='pop-rule'></div>")

    # The shape bar. Widths come from the counts the cards print, so the bar and the
    # cards cannot disagree; a 2px gap in the surface colour separates the segments
    # rather than a border, which would add ink that is not data.
    stack = [(n, c) for n, c in card.get("stack", []) if n]
    if stack:
        out.append("<div class='pop-stack'>"
                   + "".join(f"<span style='flex:{n};background:{c}'></span>" for n, c in stack)
                   + "</div>")
    if card.get("legend"):
        out.append("<div class='pop-keys'>"
                   + "".join(f"<span class='pop-key'><i style='background:{c}'></i>{esc(t)}</span>"
                             for t, c in card["legend"]) + "</div>")

    for i, block in enumerate(card.get("blocks", [])):
        if not block["items"]:
            continue
        if i:
            out.append("<div class='pop-rule'></div>")
        cells = "".join(
            f"<div class='pop-stat' style='--c:{s['colour']}'>"
            f"<div class='pop-sv'>{esc(s['value'])}</div>"
            f"<div class='pop-sl'>{s['label']}</div>"
            + (f"<div class='pop-sn'>{s['note']}</div>" if s.get("note") else "")
            + "</div>" for s in block["items"])
        out.append(f"<div class='pop-stats' style='--cols:{block['cols']}'>{cells}</div>")

    # The records behind the panel, on the owner's instruction, directly under the
    # breakdown. A stat card says `7 the analyst overlooked it` and a reader who wants
    # to take that to a customer call has nowhere to go -- the tickets are not on the
    # panel and the figure cannot be checked. These are those rows: ticket, title and
    # the record's own cause line from `what_happened()`.
    #
    # **Every record is listed and the box scrolls**, rather than a top N with nothing
    # on screen saying the list ended early -- the silent head this dashboard refuses
    # everywhere else. The count above the box is the full count, so a reader can see
    # at once whether it matches the figure the panel leads with.
    #
    # Dates and tickets wear tabular figures so they line up down the column, and the
    # ticket is monospace, the same treatment the record grid gives those two columns.
    recs = card.get("records") or []
    if recs:
        out.append("<div class='pop-rule'></div>"
                   f"<div class='pop-recs-head'>All {plural(len(recs), 'record')} behind this figure</div>"
                   "<div class='pop-recs-wrap'><table class='pop-recs'>"
                   "<thead><tr><th>Date</th><th>Ticket</th><th>Customer</th>"
                   "<th>Event</th><th>What the record says went wrong</th></tr></thead><tbody>")
        for r in recs:
            out.append(f"<tr><td class='pop-rd'>{esc(r['date'])}</td>"
                       f"<td class='pop-rk'>{esc(r['ticket'])}</td>"
                       f"<td>{esc(r['customer'])}</td>"
                       f"<td>{esc(r['title'])}</td>"
                       f"<td class='pop-rr'>{esc(r['rca'])}</td></tr>")
        out.append("</tbody></table></div>")

    # The monthly bars, on the one panel about movement. Each carries its own base,
    # because a rate quoted bare invites a reader to lean on a month that will move.
    if card.get("bars"):
        out.append("<div class='pop-rule'></div><div class='pop-bars'>")
        for b in card["bars"]:
            out.append(f"<div class='pop-bar'><span class='pop-bname'>{esc(b['name'])}</span>"
                       f"<span class='pop-track'><span class='pop-fill' "
                       f"style='width:{max(float(b['width']), 2):.1f}%;background:{b['colour']}'></span></span>"
                       f"<b class='pop-bval'>{esc(str(b['value']))}</b>"
                       f"<span class='pop-bnote'>{esc(str(b['note']))}</span></div>")
        out.append("</div>")

    out.append(f"<div class='pop-foot'><span class='pop-eq'>{esc(card.get('foot_left', ''))}</span>"
               f"<span>{esc(card.get('foot_right', ''))}</span></div></div>")
    st.markdown("".join(out), unsafe_allow_html=True)


# Bottom to top, the order a reader works down the funnel: the two miss owners first,
# then the stage nobody owns, then the emails that were never a failure. Colour carries
# the one thing it carries everywhere on this dashboard -- who investigates it --
# straight from `ROOT_COLOURS`, so a Product miss is the same blue here as on the cards.
#
# `--red` against `--amber` is the weak colourblind pair at dE 13.9 and they would sit
# adjacent in this stack the day the first Process miss lands. Every segment prints its
# own count and the table beneath carries all of them, which is the secondary encoding
# that makes the pair legal -- but it is a real constraint, not a non-issue.
# **Four segments, not five: the graphs draw COMPLAINTS and the inquiry segment is
# gone.** The owner's call -- a VP does not want inquiries in the charts. They are not
# dropped from the tracker, from any table or from the KPI cards, where the email total
# still prints with its complaint and inquiry split; they are simply not drawn. The
# earlier instruction this sits next to still holds and is not contradicted: inquiries
# were never to be dropped from the data, "because it tells how many customer emails we
# receive and all of them are not complains or our fault".
#
# **The consequence is that a bar is no longer an email count.** Every chart built from
# this tuple sums to complaints, so `monthly_stack()` scales to `Complaints` and titles
# its axis with it, `flow_bar()` does the same, and `monthly_note()` says which figure
# the picture carries and which the table does. A chart whose segments add to one total
# under a caption naming another is the fault this file keeps recording in other words.
# **A meaning says what happened to the customer, never who investigates it.** These
# read "Product & Platform investigate it" and "EventWatch Ops investigate it" until
# the owner named the fault: that is `Routed To`, an internal routing field filled in
# after the investigation, and it answers a question no reader of a bar is asking. The
# fourth read "Reported in time, and something about it was wrong", which is the
# vaguest line this page ever carried -- eighteen records over ten distinct failures
# under one sentence, leaving the obvious "wrong how?" unanswered.
#
# On the month chart these are now only the FALLBACK: `metrics.month_causes()` names
# the failures actually inside each month's segment and the hover prints those. They
# still carry the event-type chart, which pools the year and has no per-row hover.
MONTH_PARTS = (
    ("Product", ROOT_COLOURS["Product"], "Our systems never got the event to them"),
    ("Analyst", ROOT_COLOURS["People"], "A person had it, and it did not go out"),
    ("Process", ROOT_COLOURS["Process"], "The workflow or the guideline itself was at fault"),
    ("Wrong", CAT_SLATE, "Delivered in time, and the scope or the detail was wrong"),
)
# The three stage labels and colours of `rate_bar()` are the nested RINGS' own, so a
# reader meets no new word and no new hue in that block -- only the rate. `Never
# reached us` and `Failed in the system` are two steps of BLUE_RAMP and `An analyst
# saw it` is the People hue, exactly as `inbox_rings()` paints them. It sits here
# beside MONTH_PARTS rather than in `metrics`, because a segment colour is a drawing
# decision and `metrics` does arithmetic: putting it there would have had the module
# that computes a total also choose how it looks.
RATE_PARTS = (("Never reached us", BLUE_RAMP[4]),
              ("Failed in the system", BLUE_RAMP[3]),
              ("An analyst saw it", ROOT_COLOURS["People"]))

MONTH_NAMES = {"Wrong": "Reported, but wrong", "Product": "Product miss", "Analyst": "Analyst miss",
               "Process": "Process miss"}
# A leadership panel does not print "9 product miss". The legend keeps the singular,
# which is what names a segment; the hover counts records, so it takes the plural.
MONTH_PLURAL = {"Wrong": "Reported, but wrong", "Product": "Product misses",
                "Analyst": "Analyst misses", "Process": "Process misses"}


def monthly_stack(frame, key=None, causes=None):
    """One bar per month, split by where that month's emails ended up.

    The grouped complaint-against-inquiry pair this replaced was volume only: it said
    how many arrived and nothing about how many we got wrong, which is the whole of what
    the block was asked for. Five segments in one bar carry the same total and the
    failure split with it.

    Returns `(figure, clicked month or None)`. With a `key` the bars are a click target
    and the chart reports which month the reader opened; without one it is a plain chart,
    which is what the download helper and any future caller that owns no dialog want.

    **`causes` is `metrics.month_causes()` and it is what makes the hover specific.**
    The arithmetic stays out of this module, as everything else here does: the caller
    computes the lines off the frame on screen and passes them in, so a segment can be
    reworded without a number moving and a number cannot move on a styling edit. A
    month or segment missing from it falls back to that segment's own `MONTH_PARTS`
    meaning rather than drawing an empty hover.

    **The miss rate rides above each bar**, so the chart answers "is it getting worse"
    without the reader going to the table. A month under `THIN_MONTH` emails prints its
    rate muted: Jan is 3 of 4, where one record moves the figure 25 points, and a rate
    that thin sitting in the same white as a 19-email month invites a comparison that
    is not there.
    """
    if frame is None or frame.empty:
        st.info("Chart cannot be rendered because required fields are missing: Month.")
        return None, None
    months = list(frame["Month"])
    # Complaints, not Emails: the inquiry segment is not drawn, so the tallest bar is
    # the biggest complaint month and scaling to the email count would leave a band of
    # empty plot above every bar the size of that month's inquiries.
    top = max([int(v) for v in frame["Complaints"]] or [1])
    # A segment under about a sixteenth of the tallest bar is too short to hold its own
    # label: plotly clips the digit vertically rather than dropping it, and a clipped
    # "1" reads as a stray mark on the bar. `uniformtext` does not catch it, because the
    # text fits horizontally. The count is still on the hover and in the table.
    floor = max(top * 0.06, 2)
    fig = go.Figure()
    # `part`, not `key`. This loop variable was named `key` and shadowed the parameter
    # of the same name on the line above: after it ran, `key` was always "Inquiries" --
    # the last entry in MONTH_PARTS -- whatever the caller passed. Two things broke
    # silently. The `if not key` guard below could never fire, so the plain
    # non-clickable chart was unreachable code and every caller got a click handler;
    # and the chart's widget key was the literal string "Inquiries" rather than the
    # caller's, so the one piece of session state this function documents as belonging
    # to exactly one page was filed under a name no page chose. Only one page draws the
    # chart today, which is why neither had a visible symptom yet.
    for part, colour, meaning in MONTH_PARTS:
        values = [int(v) for v in frame[part]]
        if not any(values):
            continue
        fig.add_bar(
            x=months, y=values, name=MONTH_NAMES.get(part, part),
            marker=dict(color=colour, line=dict(width=0)),
            text=[str(v) if v >= floor else "" for v in values], textposition="inside",
            insidetextanchor="middle", textfont=dict(size=12, color="#1b1f26"),
            # `hovermode="x unified"` already prints the month as the box's header, so a
            # row that repeats it reads "May 2026 · 9 product miss" under a heading that
            # says May 2026.
            # The segment name, then whatever `month_causes()` appends -- either
            # " - one cause" or a short indented list, count first. The formatting
            # decision lives there because it is about the vocabulary; this line only
            # joins. The fallback meaning keeps the dash: it is one clause, not a list.
            customdata=[
                esc((MONTH_NAMES if v == 1 else MONTH_PLURAL).get(part, part).lower())
                + ((causes or {}).get(m, {}).get(part)
                   or " \u2014 " + esc(meaning))
                for m, v in zip(months, values)],
            hovertemplate="%{y} %{customdata}<extra></extra>")
    for _, r in frame.iterrows():
        fig.add_annotation(
            x=r["Month"], y=int(r["Complaints"]) + top * 0.04, showarrow=False,
            text=f"{float(r['Miss %']):.0f}%",
            font=dict(size=12, color="#808894" if bool(r["Thin"]) else "#f3f4f6"))
    fig.update_layout(
        barmode="stack", template="plotly_dark", plot_bgcolor="#1b1f26",
        paper_bgcolor="#1b1f26", font=dict(color="#f3f4f6", size=13),
        margin=dict(l=20, r=30, t=46, b=28), height=440, legend_title_text="",
        legend=dict(orientation="h", yanchor="bottom", y=1.02, x=0, traceorder="normal"),
        uniformtext=dict(minsize=10, mode="hide"), hovermode="x unified")
    fig.update_xaxes(categoryorder="array", categoryarray=months,
                     tickfont=dict(size=12, color="#f3f4f6"), gridcolor="#303846", title="")
    fig.update_yaxes(tickfont=dict(size=12, color="#f3f4f6"), gridcolor="#303846",
                     title="Customer complaints", range=[0, top * 1.16])
    if not key:
        st.plotly_chart(fig, width="stretch")
        return fig, None
    # The affordance lives inside the plot, because there is nowhere else to put it: a
    # plotly bar takes no CSS hover rule the way `clickable_kpis()`'s cards do, and a
    # line of prose under the chart is the commentary the owner removed.
    fig.add_annotation(xref="paper", yref="paper", x=1, y=1.14, showarrow=False,
                       xanchor="right", text="Click a month for its breakdown \u2192",
                       font=dict(size=11, color="#808894"))
    # Plotly's modebar floats over the top-right of the graph on hover, which is exactly
    # where the hint sits. Docked vertically it runs down the right edge instead and the
    # two stop overlapping -- cheaper than hiding the modebar, which would take the
    # download and zoom buttons with it.
    fig.update_layout(modebar=dict(orientation="v"))
    # Selected and unselected both at full opacity -- **the bars AND their labels.**
    # A plotly selection dims every unselected point, and the first cut of this pinned
    # `marker` and left `textfont` alone. So the bars stayed solid, the twenty-two
    # in-bar counts dropped to `fill-opacity: 0.2`, and they STAYED faded after the
    # dialog closed: the reader clicked one month and the numbers on every other month
    # vanished off a chart that otherwise looked fine. Measured, not inferred -- 21 of
    # 22 labels at 0.2 with the bars at 1.
    #
    # **A half-pinned selection is worse than an unpinned one**, because the half that
    # still works hides the half that does not. Anything added to this trace that can
    # be dimmed (text, error bars, a marker line) has to be named here too.
    text_colour = "#1b1f26"
    fig.update_traces(
        selected=dict(marker=dict(opacity=1), textfont=dict(color=text_colour)),
        unselected=dict(marker=dict(opacity=1), textfont=dict(color=text_colour)))
    event = st.plotly_chart(fig, width="stretch", key=key, on_select="rerun",
                            selection_mode="points")
    points = (event or {}).get("selection", {}).get("points", []) if event else []
    return fig, (str(points[0]["x"]) if points else None)


def _rgba(colour, alpha):
    r, g, b = (int(colour[i:i + 2], 16) for i in (1, 3, 5))
    return f"rgba({r},{g},{b},{alpha})"


def nested_donut(ring):
    """One ring of the inbox nest: the parent split on the inside, its parts outside.

    **This replaces a Sankey, which replaced three stacked bars called a funnel.** The
    thing all three were trying to draw is the same: the eight cards are three wholes
    nested inside each other, and a reader should not have to add 42 and 9 and 35 to
    check they make 86. The bars left the join implicit. The Sankey drew the join
    honestly and the owner's verdict, twice, was that it was not worth looking at.

    Two nested rings draw the join by containment instead: the outer band sits bodily
    inside the inner slice it belongs to, so 86 and 17 are visibly the two parts of the
    103 beneath them. `inbox_rings()` is what guarantees the arithmetic; this only draws
    it, and the equation is printed under the pair so the guarantee is checkable rather
    than claimed.

    **Plotly merges slices that share a label inside one trace**, which silently added
    two slices into one the first time this was built. The inner and outer rings are
    separate traces, and no two slices within either carry the same label.
    """
    if not ring or not sum(v for _, v, _ in ring["outer"]):
        st.info("Chart cannot be rendered because required fields are missing: Issue Type.")
        return None
    base = max(sum(v for _, v, _ in ring["outer"]), 1)
    fig = go.Figure()
    # The OUTER ring is drawn first so the inner one lands on top of it; plotly draws
    # traces in order and the inner ring's slice borders should sit above the outer.
    fig.add_trace(go.Pie(
        labels=[label for label, _, _ in ring["outer"]],
        values=[value for _, value, _ in ring["outer"]],
        marker=dict(colors=[colour for *_, colour in ring["outer"]],
                    line=dict(color="#1b1f26", width=2)),
        # A thin outer band -- it is the ring that carries the meaning, and a fat one
        # would swallow the parent it is supposed to sit outside of.
        hole=0.78, sort=False, direction="clockwise", rotation=0,
        text=[f"{label}<br>{value} · {value / base * 100:.0f}%"
              for label, value, _ in ring["outer"]],
        textinfo="text", textposition="outside",
        textfont=dict(size=12, color="#f3f4f6"),
        hovertemplate="<b>%{label}</b><br>%{value} of " + str(base) + "<extra></extra>",
        showlegend=False, domain=dict(x=[0, 1], y=[0, 1])))
    fig.add_trace(go.Pie(
        labels=[label for label, _, _ in ring["inner"]],
        values=[value for _, value, _ in ring["inner"]],
        marker=dict(colors=[colour for *_, colour in ring["inner"]],
                    line=dict(color="#1b1f26", width=2)),
        # A fat inner ring with a small hole: the first cut left 0.42 and the two
        # labels collided with the centre total, which is the one figure on the chart
        # that must be legible from across a room.
        hole=0.30, sort=False, direction="clockwise", rotation=0,
        # Wrapped at ten characters rather than rotated. Tangential text fits and is
        # read at an angle, which is a cost paid on the one ring a VP reads first; a
        # short label broken over two lines fits horizontally in the band's own
        # thickness and is read straight.
        text=[f"{'<br>'.join(textwrap.wrap(label, 10))}<br><b>{value}</b>"
              for label, value, _ in ring["inner"]],
        textinfo="text", textposition="inside", insidetextorientation="horizontal",
        # Per fill rather than per chart: the inner slices are deep and the outer ones
        # are not, and a label colour chosen once for the figure strands one of them.
        textfont=dict(size=12, color="#f3f4f6"),
        hovertemplate="<b>%{label}</b><br>%{value}<extra></extra>",
        showlegend=False, domain=dict(x=[0.17, 0.83], y=[0.17, 0.83])))
    total, unit = ring["centre"]
    # The unit rides in the title, not under the number. Two lines of centre text in a
    # hole this size pushed the inner ring's own labels out onto the slice borders.
    fig.add_annotation(text=f"<b>{total}</b>", x=0.5, y=0.5, showarrow=False,
                       font=dict(size=24, color="#f3f4f6"))
    fig.update_layout(
        template="plotly_dark", plot_bgcolor="#1b1f26", paper_bgcolor="#1b1f26",
        font=dict(color="#f3f4f6", size=12), height=400,
        # Room on all four sides for the outer ring's labels, which sit outside the arc.
        margin=dict(l=96, r=96, t=58, b=58),
        # **`mode="hide"`, not plotly's default shrink.** Left to itself plotly scales a
        # label down until it fits its slice, which on the 35-slice produced 6px text --
        # present, unreadable, and worse than absent because it looks like a rendering
        # fault. A label that will not fit is dropped and its hover still carries it.
        uniformtext=dict(minsize=10, mode="hide"),
        title=dict(text=f"{ring['title']} · {total} {unit}", x=0.5, xanchor="center",
                   font=dict(size=14, color="#b6beca")))
    st.plotly_chart(fig, width="stretch")
    return fig


def _pill_title(cust, owner, label, note, notes):
    """The text of one pill's native tooltip, newline-escaped for a title attribute.

    A `title` attribute is plain text, so the structure has to come from line breaks
    (`&#10;`) rather than markup, and every value goes through `esc()` because a
    customer name or an event title is text a human typed. The failure line is dropped
    when the group carries no meaning -- the bug group prints the defects themselves
    rather than a category -- so the tooltip never opens with a dangling dash.
    """
    head = [f"{esc(cust)} &#183; {esc(owner)} fixes it"]
    if note:
        head.append(f"{esc(label)} &#8212; {esc(note)}")
    else:
        head.append(esc(label))
    blocks = []
    for stamp, title, what in notes:
        block = [esc(stamp)]
        if title:
            block.append(esc(title))
        if what:
            block.append(esc(what))
        blocks.append("&#10;".join(block))
    return "&#10;".join(head) + "&#10;&#10;" + "&#10;&#10;".join(blocks)


def fault_pills(groups, colours):
    """One tapered pill per complaint, grouped by what went wrong.

    **Seventeen records is not a bar chart.** A bar of 3 against a bar of 1 exaggerates
    a difference of two emails, and nine bars of which five are a single record is a
    table drawn as shapes -- both were built and both were rejected on sight. A pill
    per record cannot lie about length: you count them. It also carries the customer
    name for free, which is what turns the block from a count into a finding -- Eaton
    on four of the nine failures is visible here and in no aggregate.

    **The hover names the complaint, not the row it is already sitting in.** The first
    cut printed the failure, the owner and the customer -- the failure is the label at
    the head of the row and the customer is written on the pill, so two of its three
    lines told a reader what they were already looking at. It now opens with the
    account and who fixes it, then the failure and its meaning, then one block per
    complaint folded into that pill: the date the customer wrote in, the ticket to
    open, the event, and what the record says went wrong. Every line is a column, so
    none of it can go stale.

    `metrics.bulletin_errors()` draws one pill per ACCOUNT, so a slashed row such as
    `Eaton/Ford` contributes two, and folds a repeated (account, owner) into one chip
    with a count. The number on the right of each row is the record count throughout.
    """
    if not groups:
        st.info("No complaint in this view was reported and then found wrong.")
        return
    rows = []
    for label, note, pills, n in groups:
        chips = "".join(
            f"<span class='fault-pill' style='--c:{colour}' "
            f"title='{_pill_title(cust, owner, label, note, notes)}'>"
            f"{esc(cust)}{f'<b>&times;{k}</b>' if k > 1 else ''}</span>"
            for cust, owner, colour, k, notes in pills)
        # **The reason is a line, not a hover.** It was the `title` attribute only, so
        # "Not visible on portal" and "Platform bug" sat on the page as bare terms and
        # the owner asked, twice, what they meant. A term that needs a hover to be
        # understood is a term nobody scans. The hover stays for the per-complaint
        # detail on the pills themselves, which is what a `title` is good for.
        rows.append(f"<div class='fault-row'>"
                    f"<div class='fault-name'>{esc(label)}"
                    f"<span class='fault-why'>{esc(note)}</span></div>"
                    f"<div class='fault-pills'>{chips}</div>"
                    f"<div class='fault-count'>{n}</div></div>")
    key = "".join(f"<div class='fault-key'><span class='fault-swatch' style='--c:{c}'></span>"
                  f"{esc(name)}</div>" for name, c in colours)
    st.markdown("".join(rows) + f"<div class='fault-legend'>{key}</div>", unsafe_allow_html=True)


def _on_fill(colour):
    """`--panel` or `--ink` for a label sitting ON a fill, whichever has the contrast.

    The house rule is that an in-bar label wears `--panel` -- white on `--red` is 2.2:1
    where dark is 6.9:1. That is right for every light fill and exactly wrong for a dark
    one, and these charts carry both. Deciding per fill rather than per chart means a
    palette edit cannot silently strand a label on a fill it no longer suits.
    """
    try:
        r, g, b = (int(colour[i:i + 2], 16) / 255 for i in (1, 3, 5))
    except (ValueError, IndexError):
        return "#1b1f26"
    chan = [c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in (r, g, b)]
    lum = 0.2126 * chan[0] + 0.7152 * chan[1] + 0.0722 * chan[2]
    return "#f3f4f6" if (lum + 0.05) / 0.062 < 0.945 / (lum + 0.05) else "#1b1f26"


def rate_bar(frame, title="", x_title="Share of that type's emails that were a miss"):
    """Miss RATE per event type, split by where the miss stopped.

    The chart beneath this one is the same categories by COUNT, which is a different
    question: that one says what we see a lot of, this one says what we are worst at.
    They are deliberately not drawn in the same grammar, because two ranked bars of one
    population side by side is the exact block the owner said confused them -- here the
    x axis is a PERCENTAGE and the axis title says whose.

    **Every bar carries its own base on the end**, as `15 of 17`, so the question a
    rate always raises is answered on the row rather than in a caption a reader has to
    hold. That is the same device the KPI cards use when they print `86 of 127` instead
    of a bare 68%.

    Colours and segment names are the nested rings' own, so nothing new is taught here
    except the rate itself.
    """
    if frame is None or frame.empty:
        st.info("Chart cannot be rendered because required fields are missing: Event type.")
        return None
    rows = list(frame["Event type"].astype(str))
    # The floor is measured on the SHARE, because that is what the bar draws. A segment
    # under about four and a half points is a few pixels wide and plotly clips the digit
    # rather than dropping it, which reads as a stray mark -- the same fault recorded
    # against the country bar, in the units this chart happens to use.
    floor = 0.045
    fig = go.Figure()
    for part, colour in RATE_PARTS:
        if part not in frame.columns:
            continue
        counts = [int(v) for v in frame[part]]
        shares = [c / max(int(e), 1) for c, e in zip(counts, frame["Emails"])]
        if not any(counts):
            continue
        fig.add_bar(
            y=rows, x=shares, orientation="h", name=part,
            marker=dict(color=colour, line=dict(width=0)),
            text=[str(c) if sh >= floor else "" for c, sh in zip(counts, shares)],
            textposition="inside", insidetextanchor="middle",
            textfont=dict(size=12, color=_on_fill(colour)),
            customdata=counts,
            hovertemplate="%{customdata} of this type's emails — "
                          + esc(part.lower()) + "<extra></extra>")
    # The base on the end of every bar, and the thin flag beside it. A type under
    # THIN_TYPE emails is still drawn in full and still ranked, below the rule -- the
    # alternative is the silent `top=N` this dashboard refuses everywhere else.
    #
    # A thin type with NO misses reads `none missed`, never `few emails`. The flag is a
    # warning that one record would move the rate by a fifth, which is true of a thin
    # type running at 60% and says nothing about one running at zero: `0 of 3 · few
    # emails` reads as a figure the page could not establish, on a chart titled which
    # events we are worst at, when the honest reading is that we got all three right.
    ends = [f"  {int(m)} of {int(e)}"
            + ("  · none missed" if not int(m)
               else "  · few emails" if bool(t) else "")
            for m, e, t in zip(frame["Misses"], frame["Emails"], frame["Thin"])]
    fig.add_scatter(y=rows, x=[float(r) for r in frame["Rate"]], mode="text", text=ends,
                    textposition="middle right", cliponaxis=False,
                    textfont=dict(size=12, color="#9aa4b2"),
                    showlegend=False, hoverinfo="skip")
    fig.update_layout(
        barmode="stack", template="plotly_dark", plot_bgcolor="#1b1f26",
        paper_bgcolor="#1b1f26", font=dict(color="#f3f4f6", size=13),
        title=dict(text=title, y=1.0, yanchor="top", yref="container", pad=dict(t=10)),
        margin=dict(l=20, r=150, t=92, b=34), legend_title_text="",
        legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0, traceorder="normal"),
        uniformtext=dict(minsize=9, mode="hide"), hovermode="y unified",
        height=max(340, min(1180, len(rows) * 30 + 150)))
    fig.update_yaxes(autorange="reversed", showgrid=False, ticksuffix="  ")
    # Fixed 0-1, never autoscaled: a rate axis that stops at the worst row makes 88%
    # look like the whole bar and a reader cannot see how much room is left.
    fig.update_xaxes(range=[0, 1], tickformat=".0%", title_text=x_title,
                     showgrid=True, gridcolor="#2a2f3a", zeroline=False)
    st.plotly_chart(fig, width="stretch", config={"displaylogo": False})
    return fig


def flow_bar(frame, label_col, title="", x_title="Customer complaints", top=None,
             scale_col="Complaints"):
    """A horizontal bar split the way the month chart splits a month.

    Same four segments, same colours, same order, straight off `MONTH_PARTS` -- so a
    Product miss is the same blue here, on the month chart and on the cards, and a
    reader who has learned the month chart has already learned this one. It replaced
    two bar charts of the same categories ranked two different ways, which is a block
    that asks the reader to do the join the chart should have done.
    """
    if frame is None or frame.empty:
        st.info(f"Chart cannot be rendered because required fields are missing: {label_col}.")
        return None
    rows = list(frame[label_col].astype(str))
    # The bar's own total, which is what the in-bar label floor is measured against.
    # It is `Complaints` on the month and event-type charts, for the reason
    # `monthly_stack()` scales to them: no inquiry segment. The geography block is
    # scoped to confirmed misses and has no Complaints column, so the caller names it.
    widest = max([int(v) for v in frame[scale_col]] or [1])
    floor = max(widest * 0.045, 1.5)
    fig = go.Figure()
    for part, colour, meaning in MONTH_PARTS:
        if part not in frame.columns:
            continue
        values = [int(v) for v in frame[part]]
        if not any(values):
            continue
        fig.add_bar(
            y=rows, x=values, orientation="h", name=MONTH_NAMES.get(part, part),
            marker=dict(color=colour, line=dict(width=0)),
            text=[str(v) if v >= floor else "" for v in values],
            textposition="inside", insidetextanchor="middle",
            textfont=dict(size=12, color=_on_fill(colour)),
            hovertemplate="%{x} " + esc(MONTH_NAMES.get(part, part).lower())
                          + f" — {esc(meaning)}<extra></extra>")
    fig.update_layout(
        barmode="stack", template="plotly_dark", plot_bgcolor="#1b1f26",
        paper_bgcolor="#1b1f26", font=dict(color="#f3f4f6", size=13),
        # **The title and the legend were drawn in the same 54px margin and overlapped on
        # every full-width caller.** The note that used to sit here said the collision
        # happened only in a narrow column, where the legend wraps -- that was the case
        # it was found in, not the case it was limited to: the title sat at paper y
        # 0.985 and the legend's foot at 1.02, so on a tall chart the two occupied the
        # same strip and the legend printed straight through the title. Caught on a
        # screenshot of the live page months after the first note was written.
        #
        # They are stacked now rather than tuned apart. The title is anchored to the
        # CONTAINER, so it rides at the top of the figure whatever the plot height, and
        # the legend keeps its paper anchor just above the plot; the margin holds both.
        # `top` survives for a caller that wants more room still.
        title=dict(text=title, y=1.0, yanchor="top", yref="container", pad=dict(t=10)),
        margin=dict(l=20, r=58, t=top or 92, b=28), legend_title_text="",
        legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0, traceorder="normal"),
        uniformtext=dict(minsize=9, mode="hide"), hovermode="y unified",
        # The cap was 760px when this drew a top twelve. It draws all twenty-six now,
        # and 760 squeezed them to 24px a row with the labels colliding. A long ranked
        # list is the honest shape -- the alternative was the silent head this replaced.
        height=max(340, min(1180, len(rows) * 30 + 150)))
    # Longest bar at the top. Plotly builds a category axis bottom-up, so the frame's
    # own order (already sorted by misses) is reversed here rather than in the data.
    # **Every row prints its own total on the end, because the in-bar labels do not.**
    # `floor` hides a segment's number once it is under about a twenty-second of the
    # longest bar, which is right on its own terms -- plotly clips a digit rather than
    # dropping it, and a clipped `1` reads as a stray mark. The cost stayed invisible
    # until the chart drew twenty-six countries against a longest bar of 26: **ten rows
    # showed no number anywhere**, so Austria at 1 and Croatia at 2 were a few pixels
    # apart and unreadable, and the short rows a reader most wants to check were exactly
    # the ones the chart refused to label. The outside total is not the in-bar figures
    # again -- on the United States it is the 26 a reader otherwise gets by adding 10
    # and 16.
    parts = [p for p, _, _ in MONTH_PARTS if p in frame.columns]
    totals = [int(sum(int(frame[p].iloc[i]) for p in parts)) for i in range(len(rows))]
    # The leading space is the gap. Without it the outside total butts against the
    # last in-bar label and Germany reads "8 2 10" as "810".
    fig.add_scatter(y=rows, x=totals, mode="text", text=[f" {t}" for t in totals],
                    textposition="middle right", cliponaxis=False,
                    textfont=dict(size=12, color="#b6beca"),
                    showlegend=False, hoverinfo="skip")
    fig.update_yaxes(categoryorder="array", categoryarray=list(reversed(rows)),
                     tickfont=dict(size=12, color="#f3f4f6"), gridcolor="#303846", title="")
    fig.update_xaxes(tickfont=dict(size=12, color="#f3f4f6"), gridcolor="#303846",
                     title=x_title, range=[0, max(totals or [1]) * 1.08])
    st.plotly_chart(fig, width="stretch")
    return fig


# The map's fills, in the Executive Summary's own vocabulary. `ROOT_COLOURS` is the one
# source, so a Product country is the same blue as a Product miss on the cards, on the
# month chart and on the event-type bars. `UNKNOWN_OWNER` holds the countries that sent
# emails and no confirmed miss -- it says "nothing failed here", which is a real state
# and not a missing value, and it must never take an owner hue.
GEO_FILLS = (
    ("Product", ROOT_COLOURS["Product"], "Mostly Product misses — the event never reached them"),
    ("People", ROOT_COLOURS["People"], "Mostly Analyst misses — a person had it and it did not go out"),
    ("Process", ROOT_COLOURS["Process"], "Mostly Process misses — the workflow or guideline was at fault"),
    # Unreachable while the block is scoped to confirmed misses -- every country drawn
    # has at least one. Kept because the scope is the caller's choice, not this
    # function's, and a frame that ever carries a miss-free country must not crash.
    (UNKNOWN_OWNER, CAT_SLATE, "Emails from here, no confirmed miss"),
)
GEO_FILL_NAMES = {"Product": "Product", "People": "Analyst", "Process": "Process",
                  UNKNOWN_OWNER: "No miss here"}

# How many missed-event titles a country's hover prints before it stops counting. Six
# fills a hover box without running it off the panel; the rest are reachable in the
# table's own column, which lists every one of them. It is a DISPLAY cap and lives here
# rather than beside `country_titles()` in `metrics`: reading it from there would add a
# components -> metrics edge for a symbol that belongs on this side of the graph.
TITLES_ON_HOVER = 6


# The regions the map can zoom to, as explicit lat/lon windows.
#
# **This exists to solve a LABEL problem, not to be a feature.** Screenshotted at world
# scope with every missed country named, Austria, Czechia, Croatia, Bosnia, Switzerland
# and Slovenia sit inside about fifteen pixels of each other and their labels print on
# top of one another -- six countries rendered as one illegible smear, in the region
# carrying the second-largest block of misses. Shrinking the font does not fix a
# collision, and labelling only the big ones is the silent `top=N` this file refuses.
#
# So the rule is cartographic rather than arbitrary: **names where there is room,
# numbers where there is not.** At world scale every missed country carries its count
# and the names live on the bar beside it at the same eye level; pick a region and the
# map fills the panel with that window, where every name fits at full size.
#
# **It is a WINDOW and not plotly's `scope`, and that is a correction a screenshot
# forced.** `scope="europe"` draws a conic projection whose clip rendered as a dark
# triangle with Europe a thumbnail inside it -- and, worse, `scope` does not touch the
# `scattergeo` label trace at all, so China, India and South Africa went on printing
# their names over the empty corners of a map of Europe. A window keeps the natural
# earth projection the world view already uses, and the labels are filtered to it here
# rather than left to plotly to clip.
# **The world window is cropped to WHERE EVENTS HAPPEN, and the crop is what makes the
# map fill its block.** Plotly fits a lat/lon window into the panel preserving the
# projection's aspect, so a window wider than the panel letterboxes: the old
# `(-165, 180)` spans 345 degrees of longitude against 118 of latitude, nearly 3:1, and
# in a half-width column that drew the land as a thin strip with dead bands above and
# below it -- the "short map". **Two thirds of that longitude was empty Pacific**: the
# tracker's westernmost event is in Mexico and its easternmost in Japan, so the ocean
# either side of the dateline carried nothing and cost half the panel's height.
#
# Each window is now sized to its own content, and `geo_height()` gives the panel the
# height that window's own aspect asks for, so the map fills the block rather than
# floating in one. **Do not widen a window to "show more of the world"** -- an empty
# degree of longitude is paid for in map height, which is the only dimension a reader
# judges a country's shape in.
GEO_WINDOWS = {
    "World": ((-38, 70), (-128, 148)),
    "Europe": ((35, 70), (-11, 42)),
    "Asia": ((-11, 56), (56, 151)),
    "North America": ((8, 72), (-128, -52)),
    "South America": ((-56, 14), (-83, -33)),
    "Africa": ((-36, 38), (-20, 53)),
}

# The width a full-bleed Streamlit column gets at the width this dashboard is read at,
# measured rather than assumed, and the bounds that stop a tall narrow window (Africa,
# South America) from running past a screen or a wide flat one from drawing a letterbox.
GEO_PANEL_W, GEO_H_MIN, GEO_H_MAX = 1150, 430, 720

# Half a label's box, as a fraction of the window, per character and in height. Measured
# off the rendered panel rather than derived: a 12px digit is about 8px wide on a 1040px
# panel, which is 0.008 of it, and a line is about 15px of a 500px map.
LABEL_BOX_W, LABEL_BOX_H = 0.008, 0.030


def geo_height(region):
    """The panel height this window's own aspect asks for, plus room for the title.

    A map that does not fill its box is not a styling complaint: the empty bands are
    panel the countries could have been drawn in, and at world scale Austria and Czechia
    are a few pixels each. Derived from `GEO_WINDOWS` so a window edited above cannot
    leave a height tuned for the old one behind it.
    """
    (lat0, lat1), (lon0, lon1) = GEO_WINDOWS[region]
    # natural earth compresses longitude towards the poles; 0.82 is the fraction that
    # matched the rendered land box across all six windows.
    drawn = GEO_PANEL_W * ((lat1 - lat0) / max(lon1 - lon0, 1)) / 0.82
    return int(min(max(drawn, GEO_H_MIN), GEO_H_MAX)) + 56


def country_map(frame, titles, region="World", title=""):
    """Where the events were, filled by WHO OWNS that country's misses.

    **It was a `BLUE_RAMP` choropleth shaded by count, and the owner rejected it --
    correctly, and on this file's own rule.** The law here is *colour carries one thing
    and nothing else: who fixes it*, and *nothing is shaded by its own size*. A ramp
    keyed on the count spends the only free channel restating a number the label and the
    bar beside it both already print, and it makes the map speak a palette that appears
    nowhere else on the dashboard. Filled by owner, the map answers something the bar
    cannot: whether a region's problem is Product's or EventWatch Ops'.

    One trace per owner rather than one trace with a colour axis, because that is what
    gives the legend the owner's own name -- a continuous colour bar reading 10 to 40
    was the old version's only key, and it named nobody.

    **The codes are explicit and that is the whole reason this is not a one-liner.**
    `locationmode="country names"` matches by name and drops a name it does not
    recognise SILENTLY -- no exception, no warning, just a country missing from the map
    while its row sits in the table below saying otherwise. `COUNTRY_ISO` is the map,
    `validate.py`'s `country_iso` rule fails on a tracker value with no entry in it, and
    anything that still fails to resolve here is RETURNED rather than swallowed.

    `Global` is not drawn. It is a stated value on eleven records and it is not a place;
    painting it would mean picking a country for it, which is the invention this column
    exists to avoid.
    """
    if frame is None or frame.empty:
        st.info("Chart cannot be rendered because required fields are missing: Country.")
        return None, [], []
    data = frame[frame["Country"] != GLOBAL].copy()
    if data.empty:
        st.info("No email in this filter carries a country.")
        return None, [], []
    data["_iso"] = data["Country"].map(COUNTRY_ISO)
    unmapped = sorted(data.loc[data["_iso"].isna(), "Country"].unique())
    data = data.dropna(subset=["_iso"])
    if data.empty:
        st.info("No country in this filter resolves to a map location.")
        return None, unmapped, []
    fig = go.Figure()
    for owner, colour, meaning in GEO_FILLS:
        here = data[data["Owner"] == owner]
        if here.empty:
            continue
        hover = []
        for _, row in here.iterrows():
            found = titles.get(row["Country"], [])
            head = (f"<b>{esc(str(row['Country']))}</b><br>"
                    f"{int(row['Misses'])} confirmed miss(es)<br>"
                    f"{int(row['Product'])} product · {int(row['Analyst'])} analyst<br>"
                    f"<i>{esc(meaning)}</i>")
            if found:
                shown = [f"• {esc(shorten(t, 62))}" for t in found[:TITLES_ON_HOVER]]
                rest = len(found) - len(shown)
                head += "<br><br><b>What we missed here</b><br>" + "<br>".join(shown)
                if rest > 0:
                    head += f"<br>…and {rest} more, listed in the table"
            hover.append(head)
        fig.add_trace(go.Choropleth(
            locations=list(here["_iso"]), z=[1] * len(here),
            colorscale=[[0, colour], [1, colour]], showscale=False,
            name=GEO_FILL_NAMES.get(owner, owner), showlegend=True,
            marker_line_color="#12151a", marker_line_width=0.6,
            text=hover, hovertemplate="%{text}<extra></extra>"))
    # The label layer. Plotly draws a filled country from its ISO code and has no text of
    # its own, so the names ride on a scattergeo trace anchored at `COUNTRY_LATLON`.
    # Only countries with a confirmed miss are labelled: all twenty-eight collide
    # illegibly across Europe, and a country with nothing missed is not what a reader
    # came to this map to find. It is not a silent `top=N` -- every country, missed or
    # not, is a bar on the chart beside it and a row in the table under it.
    marked = data[data["Misses"] > 0]
    if len(marked):
        coords = marked["Country"].map(COUNTRY_LATLON)
        keep = coords.notna()
        marked, coords = marked[keep], coords[keep]
    if len(marked):
        # Filtered to the window rather than left to plotly: a label outside the view is
        # not clipped reliably and printed its name over the empty corner of a zoomed map.
        (lat0, lat1), (lon0, lon1) = GEO_WINDOWS[region]
        inside = [lat0 <= c[0] <= lat1 and lon0 <= c[1] <= lon1 for c in coords]
        marked, coords = marked[inside], coords[inside]
    crowded: list[str] = []
    if len(marked):
        named = region != "World"
        # **Labels are placed where one FITS, biggest first, and what will not fit is
        # REPORTED rather than shrunk or hidden.** At world scale the European anchors
        # sit within a few pixels of each other, so Austria, Czechia, Croatia, Bosnia,
        # Serbia and Switzerland printed their counts on top of one another -- and that
        # was with the counts alone, the names having already been dropped at this zoom
        # for the same reason. Shrinking the font does not fix a collision; it makes an
        # unreadable label smaller.
        #
        # Three things were tried before this. Rotating the labels put them at an angle
        # on the one view a VP reads first. Labelling only the big ones is the silent
        # `top=N` this file refuses, and worse here than usual: the crowded region
        # carries the second-largest block of misses. An **inset of Europe in the
        # corner** was built and reverted -- the corner the world window leaves empty is
        # the one the OLD uncropped window left empty, and once the longitude was
        # cropped to where events actually happen, the south-east corner holds India,
        # Thailand and Indonesia. It covered Asia. **Measure the corner before putting
        # anything in it.**
        #
        # What this does instead: project each anchor into panel fractions, walk the
        # countries in descending miss order, and keep a label only where its box clears
        # every box already placed. The biggest numbers therefore always survive, and
        # `render_geography()` prints the names of the ones that did not beside a
        # pointer to the region zoom, where they fit in full. **An omission that names
        # itself and says where to see the rest is not the silent head** -- every one of
        # them is also a full-size row on the bar directly below the map.
        # `coords` is still a Series here, so indexing it by position would be a LABEL
        # lookup against the frame's own index -- a KeyError the moment the frame has
        # been filtered, which it always has been. Take the values once.
        anchors = list(coords)
        names = list(marked["Country"].astype(str))
        counts = [int(v) for v in marked["Misses"]]
        (wlat0, wlat1), (wlon0, wlon1) = GEO_WINDOWS[region]
        order = sorted(range(len(anchors)), key=lambda i: -counts[i])
        placed: list[tuple[float, float]] = []
        keep: list[int] = []
        for i in order:
            lat, lon = anchors[i]
            fx = (lon - wlon0) / max(wlon1 - wlon0, 1)
            fy = (lat - wlat0) / max(wlat1 - wlat0, 1)
            width = LABEL_BOX_W * ((len(names[i]) + 3) if named else 2)
            if any(abs(fx - px) < width and abs(fy - py) < LABEL_BOX_H for px, py in placed):
                crowded.append(names[i])
                continue
            placed.append((fx, fy))
            keep.append(i)
        keep.sort()
        if keep:
            fig.add_trace(go.Scattergeo(
                lat=[anchors[i][0] for i in keep], lon=[anchors[i][1] for i in keep],
                mode="text",
                text=[(f"{names[i]} {counts[i]}" if named else str(counts[i])) for i in keep],
                textfont=dict(size=11 if named else 12, color="#f3f4f6",
                              family="Inter, sans-serif"),
                textposition="middle center", showlegend=False, hoverinfo="skip"))
    # Two framing facts, both measured rather than reasoned about. Plotly's default
    # rotation put the DATELINE in the middle, so Europe -- ten of the countries on this
    # map -- was squashed against the left edge while the United States sat against the
    # right and the Atlantic was cut in half. And the latitude range is clipped because
    # the tracker holds no event below Johannesburg or above Sweden, and the uncropped
    # projection spent a third of the panel on the Southern Ocean and Antarctica.
    geo = dict(showframe=False, showcoastlines=False, showcountries=True,
               countrycolor="#262c36", landcolor="#1b1f26", lakecolor="#12151a",
               bgcolor="#1b1f26", showocean=True, oceancolor="#12151a")
    # One projection for every region. Plotly's default rotation put the DATELINE in the
    # middle, so Europe -- ten of the countries on this map -- was squashed against the
    # left edge while the United States sat against the right and the Atlantic was cut in
    # half. The world window is clipped north and south because the tracker holds no
    # event below Johannesburg or above Sweden, and the uncropped projection spent a
    # third of the panel on the Southern Ocean and Antarctica.
    (lat0, lat1), (lon0, lon1) = GEO_WINDOWS[region]
    geo.update(projection_type="natural earth", projection_rotation_lon=0,
               lataxis_range=[lat0, lat1], lonaxis_range=[lon0, lon1])
    fig.update_geos(**geo)
    fig.update_layout(template="plotly_dark", paper_bgcolor="#1b1f26", plot_bgcolor="#1b1f26",
                      font=dict(color="#f3f4f6", size=13), title=title,
                      margin=dict(l=0, r=0, t=56, b=0), height=geo_height(region),
                      legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0,
                                  traceorder="normal", bgcolor="rgba(0,0,0,0)"))
    st.plotly_chart(fig, width="stretch")
    return fig, unmapped, crowded
