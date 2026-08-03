"""
Theme and HTML components for the AI Stock Analyst terminal.

Design language: a restrained, dense equity-research terminal — near-black
slate surfaces, hairline borders, Inter for UI text and IBM Plex Mono for all
figures (tabular numerals). Colour is used sparingly and only where it carries
meaning: green/red for direction, amber for neutral, one cool accent for the
interface itself. No gradients-for-decoration, no glow, no ornament.
"""

from __future__ import annotations

import html

UP = "#2ea043"
DOWN = "#e5484d"
FLAT = "#c99a2e"
ACCENT = "#4b93ff"

DIR_COLOR = {"Buy": UP, "Hold": FLAT, "Sell": DOWN}
VERDICT_COLOR = {"Bullish": UP, "Bearish": DOWN, "Neutral": "#8b97a7"}
SENTIMENT_COLOR = {"Positive": UP, "Negative": DOWN, "Neutral": "#8b97a7"}


def _esc(text) -> str:
    return html.escape(str(text if text is not None else ""))


# ---------------------------------------------------------------------------
# Global CSS
# ---------------------------------------------------------------------------

CYBER_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=IBM+Plex+Mono:wght@400;500;600&display=swap');

:root{
  --bg:#080a0e; --panel:#0e1219; --panel-2:#12171f; --raised:#161c26;
  --line:#1b222d; --line-2:#252e3b;
  --txt:#e7ecf3; --txt-2:#9aa5b3; --txt-3:#5f6b7a;
  --up:#2ea043; --down:#e5484d; --flat:#c99a2e; --accent:#4b93ff;
  --mono:'IBM Plex Mono',ui-monospace,monospace; --ui:'Inter',system-ui,sans-serif;
}

/* strip Streamlit chrome */
[data-testid="stHeader"], .stAppHeader{background:transparent !important;}
[data-testid="stToolbar"], [data-testid="stDecoration"], #MainMenu, footer{
  visibility:hidden !important; height:0 !important;
}

.stApp{
  background:
    radial-gradient(1200px 700px at 50% -20%, rgba(75,147,255,0.05), transparent 60%),
    var(--bg);
  color:var(--txt); font-family:var(--ui); font-size:14px;
}
/* faint static dot-grid — texture, not animation */
.stApp::before{
  content:''; position:fixed; inset:0; pointer-events:none; z-index:0;
  background-image:radial-gradient(rgba(154,165,179,0.05) 1px, transparent 1px);
  background-size:22px 22px;
}
.main .block-container{position:relative; z-index:2; max-width:1220px; padding-top:1.4rem;}

*{-webkit-font-smoothing:antialiased;}
.mono{font-family:var(--mono); font-variant-numeric:tabular-nums;}

/* ---- top bar ---- */
.topbar{display:flex; align-items:baseline; justify-content:space-between;
  border-bottom:1px solid var(--line); padding-bottom:.85rem; margin-bottom:1.1rem;}
.tb-mark{font-weight:700; font-size:1.02rem; letter-spacing:-.01em; color:var(--txt);}
.tb-mark .tag{color:var(--txt-3); font-weight:500; margin-left:.5rem; font-size:.82rem;
  border:1px solid var(--line-2); border-radius:4px; padding:1px 6px;}
.tb-sub{color:var(--txt-2); font-size:.8rem; margin-top:.28rem; letter-spacing:.01em;}
.tb-status{font-family:var(--mono); font-size:.76rem; color:var(--txt-2); text-align:right;}
.tb-status .live{color:var(--up);}
.tb-status .dot{display:inline-block; width:7px; height:7px; border-radius:50%;
  background:var(--up); margin-right:6px; vertical-align:baseline;
  animation:pulse 2.4s ease-in-out infinite;}
@keyframes pulse{0%,100%{opacity:1}50%{opacity:.35}}

/* ---- section labels ---- */
.sec-title{font-size:.7rem; font-weight:600; letter-spacing:.13em; text-transform:uppercase;
  color:var(--txt-3); margin:1.5rem 0 .6rem; display:flex; align-items:center; gap:.6rem;}
.sec-title::after{content:''; flex:1; height:1px; background:var(--line);}

/* ---- cards ---- */
.card{background:var(--panel); border:1px solid var(--line); border-radius:8px; padding:16px 18px;}

/* ---- header / rating strip ---- */
.rstrip{display:grid; grid-template-columns:1.6fr 1fr auto; gap:20px; align-items:center;
  background:var(--panel); border:1px solid var(--line); border-radius:8px;
  padding:18px 20px; margin-top:.3rem;}
.rs-ticker{font-weight:700; font-size:1.7rem; letter-spacing:-.02em; color:var(--txt);}
.rs-name{color:var(--txt-2); font-size:.86rem; margin-top:1px;}
.rs-tags{margin-top:9px; display:flex; gap:6px; flex-wrap:wrap;}
.rs-tag{font-size:.7rem; color:var(--txt-2); border:1px solid var(--line-2);
  border-radius:4px; padding:2px 8px;}
.rs-price{text-align:right;}
.rs-price .p{font-family:var(--mono); font-weight:600; font-size:1.55rem; color:var(--txt);
  font-variant-numeric:tabular-nums;}
.rs-price .c{font-family:var(--mono); font-size:.86rem; margin-top:2px;}
.rs-verdict{text-align:right; padding-left:20px; border-left:1px solid var(--line); min-width:150px;}
.rs-rating{font-weight:700; font-size:1.15rem; letter-spacing:.01em;}
.rs-conf{font-family:var(--mono); font-size:.74rem; color:var(--txt-2); margin-top:4px;}
.rs-conf b{color:var(--txt);}
.rs-feed{font-family:var(--mono); font-size:.68rem; letter-spacing:.06em; margin-bottom:8px;
  display:inline-flex; align-items:center; gap:6px; color:var(--txt-2);}
.rs-feed .d{width:6px; height:6px; border-radius:50%;}
.rs-feed .d.on{background:var(--up);} .rs-feed .d.sim{background:var(--flat);}

/* ---- signal table ---- */
.sig{width:100%; border-collapse:collapse; font-size:.82rem;}
.sig td{padding:10px 6px; border-bottom:1px solid var(--line); vertical-align:middle;}
.sig tr:last-child td{border-bottom:none;}
.sig .n{color:var(--txt); font-weight:500;}
.sig .v{font-family:var(--mono); color:var(--txt-2); text-align:right; white-space:nowrap;
  font-variant-numeric:tabular-nums;}
.sig .barc{width:120px;}
.bar{position:relative; height:4px; background:var(--line-2); border-radius:2px;}
.bar .mid{position:absolute; left:50%; top:-3px; bottom:-3px; width:1px; background:var(--line-2);}
.bar .fill{position:absolute; top:0; bottom:0; border-radius:2px;}
.vd{font-size:.74rem; white-space:nowrap; text-align:right;}
.vd .dot{display:inline-block; width:6px; height:6px; border-radius:50%; margin-right:6px;}

/* ---- confidence ring ---- */
.conf-wrap{display:flex; align-items:center; gap:18px;}
.ring{position:relative; width:104px; height:104px; border-radius:50%; flex:none;
  display:grid; place-items:center;}
.ring::after{content:''; position:absolute; inset:9px; border-radius:50%; background:var(--panel);}
.ring b{position:relative; z-index:1; font-family:var(--mono); font-weight:600;
  font-size:1.45rem; color:var(--txt);}
.conf-meta{font-size:.78rem; color:var(--txt-2); line-height:1.7;}
.conf-meta .k{color:var(--txt-3); font-size:.72rem; text-transform:uppercase; letter-spacing:.08em;}
.conf-meta .val{font-family:var(--mono); color:var(--txt); font-variant-numeric:tabular-nums;}

/* ---- probability stacked bar ---- */
.pstack{display:flex; height:26px; border-radius:5px; overflow:hidden; border:1px solid var(--line);}
.pstack span{display:flex; align-items:center; justify-content:center; font-family:var(--mono);
  font-size:.72rem; color:#0a0c10; font-weight:600;}
.pleg{display:flex; gap:16px; margin-top:10px; font-size:.76rem; color:var(--txt-2);}
.pleg .dot{display:inline-block; width:8px; height:8px; border-radius:2px; margin-right:6px;}
.pleg b{font-family:var(--mono); color:var(--txt);}

/* ---- forecast ---- */
.fc-top{display:flex; align-items:baseline; justify-content:space-between;}
.fc-move{font-family:var(--mono); font-weight:600; font-size:1.7rem;}
.fc-k{font-size:.72rem; text-transform:uppercase; letter-spacing:.08em; color:var(--txt-3);}
.fc-scale{position:relative; height:2px; background:var(--line-2); margin:22px 4px 6px;}
.fc-tick{position:absolute; top:-4px; width:1px; height:10px; background:var(--txt-3);}
.fc-tick.tgt{background:var(--txt); height:14px; top:-6px;}
.fc-tlabel{position:absolute; top:10px; transform:translateX(-50%); font-family:var(--mono);
  font-size:.68rem; color:var(--txt-2); white-space:nowrap;}
.fc-rows{margin-top:26px; font-size:.8rem;}
.fc-rows div{display:flex; justify-content:space-between; padding:4px 0; color:var(--txt-2);}
.fc-rows b{font-family:var(--mono); color:var(--txt); font-variant-numeric:tabular-nums;}

/* ---- timeline ---- */
.tl{list-style:none; margin:0; padding:0;}
.tl li{position:relative; padding:9px 0 9px 22px; border-left:1px solid var(--line); margin-left:5px;}
.tl li:last-child{border-left-color:transparent;}
.tl .node{position:absolute; left:-5px; top:13px; width:9px; height:9px; border-radius:50%;
  background:var(--bg); border:1.5px solid var(--txt-3);}
.tl li.future .node{border-color:var(--accent); background:var(--accent);}
.tl .d{font-family:var(--mono); font-size:.72rem; color:var(--txt-3);}
.tl .flag{font-size:.62rem; letter-spacing:.06em; text-transform:uppercase; margin-left:8px;
  color:var(--txt-3);}
.tl li.future .flag{color:var(--accent);}
.tl .l{font-size:.86rem; color:var(--txt); margin-top:2px;}
.tl .dt{font-size:.76rem; color:var(--txt-2);}

/* ---- news ---- */
.nf-item{display:flex; gap:11px; padding:11px 2px; border-bottom:1px solid var(--line);}
.nf-item:last-child{border-bottom:none;}
.nf-dot{width:7px; height:7px; border-radius:50%; margin-top:6px; flex:none;}
.nf-body a, .nf-body span.t{color:var(--txt); text-decoration:none; font-size:.87rem; line-height:1.4;}
.nf-body a:hover{color:var(--accent);}
.nf-meta{font-family:var(--mono); font-size:.7rem; color:var(--txt-3); margin-top:3px;}

/* ---- brief / landing ---- */
.brief p{color:var(--txt); font-size:.9rem; line-height:1.6; margin:0 0 8px;}
.brief .r{color:var(--txt-2); font-size:.84rem;}
.landing p{color:var(--txt-2); line-height:1.65; font-size:.9rem;}
.landing b{color:var(--txt);}
.lgrid{display:grid; grid-template-columns:1fr 1fr; gap:1px; background:var(--line);
  border:1px solid var(--line); border-radius:8px; overflow:hidden; margin-top:16px;}
.lgrid div{background:var(--panel); padding:16px 18px; font-size:.84rem; color:var(--txt-2);}
.lgrid .n{font-family:var(--mono); color:var(--accent); font-size:.78rem; margin-bottom:6px;}

/* ---- scan log ---- */
.scan{background:var(--panel); border:1px solid var(--line); border-radius:8px; padding:16px 18px;
  font-family:var(--mono); font-size:.82rem;}
.scan .h{color:var(--txt-3); font-size:.72rem; letter-spacing:.08em; text-transform:uppercase;
  margin-bottom:12px; border-bottom:1px solid var(--line); padding-bottom:8px;}
.scan .ln{margin:4px 0; color:var(--txt-2);}
.scan .ln .ok{color:var(--up);} .scan .ln .rn{color:var(--accent);} .scan .ln .dn{color:var(--txt);}
.scan .cur{display:inline-block; width:7px; height:13px; background:var(--txt-2);
  margin-left:2px; vertical-align:middle; animation:pulse 1s steps(2) infinite;}

.disclaimer{margin-top:2.6rem; padding-top:1rem; border-top:1px solid var(--line);
  color:var(--txt-3); font-size:.74rem; line-height:1.55;}

/* ---- sidebar ---- */
section[data-testid="stSidebar"]{background:#0a0d12; border-right:1px solid var(--line);}
.sb-mark{font-weight:700; font-size:.98rem; color:var(--txt); letter-spacing:-.01em;}
.sb-mark span{color:var(--txt-3); font-weight:500;}
.sb-clock{font-family:var(--mono); color:var(--txt-3); font-size:.74rem; margin:.35rem 0 1.3rem;}
.sb-label{font-size:.66rem; font-weight:600; letter-spacing:.13em; text-transform:uppercase;
  color:var(--txt-3); margin:1.3rem 0 .55rem;}
.wl{display:flex; justify-content:space-between; align-items:center; padding:7px 10px;
  border:1px solid var(--line); border-left-width:2px; border-radius:5px; margin:5px 0; font-size:.8rem;}
.wl .tk{font-weight:600; color:var(--txt);}
.wl .rc{font-size:.72rem;}
.wl .pr{font-family:var(--mono); color:var(--txt-2); font-size:.76rem;}
.sb-foot{color:var(--txt-3); font-size:.7rem; margin-top:1.8rem; line-height:1.5;}

/* ---- Streamlit widgets ---- */
.stTextInput input{
  background:#0a0d12 !important; color:var(--txt) !important;
  border:1px solid var(--line-2) !important; border-radius:6px !important;
  font-family:var(--mono) !important; font-size:.9rem !important;
}
.stTextInput input:focus{border-color:var(--accent) !important; box-shadow:none !important;}
.stTextInput input::placeholder{color:var(--txt-3) !important;}

.stButton>button, .stFormSubmitButton>button{
  background:var(--panel-2) !important; color:var(--txt) !important;
  border:1px solid var(--line-2) !important; border-radius:6px !important;
  font-family:var(--ui) !important; font-weight:500 !important; font-size:.82rem !important;
  transition:border-color .15s, background .15s;
}
.stButton>button:hover, .stFormSubmitButton>button:hover{
  border-color:var(--accent) !important; color:var(--txt) !important; background:var(--raised) !important;
}
.stFormSubmitButton>button{background:var(--accent) !important; border-color:var(--accent) !important;
  color:#fff !important; font-weight:600 !important;}
.stFormSubmitButton>button:hover{background:#3d84f0 !important;}
[data-testid="stExpander"]{background:var(--panel); border:1px solid var(--line) !important; border-radius:8px;}
[data-testid="stExpander"] summary{color:var(--txt-2) !important; font-size:.82rem;}
[data-testid="stExpander"] *{color:var(--txt-2);}
</style>
"""


# ---------------------------------------------------------------------------
# Components
# ---------------------------------------------------------------------------

def header_html(clock: str, live_hint: bool = True) -> str:
    return f"""
<div class='topbar'>
  <div>
    <div class='tb-mark'>AI Stock Analyst<span class='tag'>TERMINAL</span></div>
    <div class='tb-sub'>Equity intelligence from live prices, news flow and corporate events</div>
  </div>
  <div class='tb-status'><span class='dot'></span><span class='live'>SESSION LIVE</span>
    &nbsp;·&nbsp; {_esc(clock)} &nbsp;·&nbsp; YAHOO · GOOGLE&nbsp;NEWS</div>
</div>
"""


def scan_terminal_html(ticker: str, lines: list[tuple[str, str]]) -> str:
    cls = {"ok": "ok", "run": "rn", "done": "dn"}
    body = ""
    for kind, msg in lines:
        c = cls.get(kind, "")
        prefix = {"ok": "✓", "run": "›", "done": "■"}.get(kind, "·")
        body += f"<div class='ln'><span class='{c}'>{prefix}</span> {_esc(msg)}</div>"
    body += "<div class='ln'>›<span class='cur'></span></div>"
    return (f"<div class='scan'><div class='h'>Scanning {_esc(ticker)}</div>{body}</div>")


def rating_banner_html(*, ticker, company, rating, action, confidence, price,
                       change, change_pct, live, sector, industry) -> str:
    color = DIR_COLOR.get(action, "#8b97a7")
    price_str = f"{price:,.2f}" if price is not None else "—"
    if change is not None and change_pct is not None:
        cc = UP if change >= 0 else DOWN
        sign = "+" if change >= 0 else ""
        chg = f"<div class='c' style='color:{cc}'>{sign}{change:,.2f} ({sign}{change_pct:.2f}%)</div>"
    else:
        chg = ""
    feed = ("<span class='rs-feed'><span class='d on'></span>LIVE FEED</span>" if live
            else "<span class='rs-feed'><span class='d sim'></span>SIMULATED</span>")
    tags = "".join(f"<span class='rs-tag'>{_esc(t)}</span>"
                   for t in (sector, industry) if t and t != "Unknown")
    return f"""
<div class='rstrip'>
  <div>
    <div class='rs-ticker'>{_esc(ticker)}</div>
    <div class='rs-name'>{_esc(company)}</div>
    <div class='rs-tags'>{tags}</div>
  </div>
  <div class='rs-price'>{feed}<div class='p'>${price_str}</div>{chg}</div>
  <div class='rs-verdict'>
    <div class='rs-rating' style='color:{color}'>{_esc(rating)}</div>
    <div class='rs-conf'>CONF <b>{confidence}%</b></div>
  </div>
</div>
"""


def signal_matrix_html(signals: list[dict]) -> str:
    if not signals:
        return "<div class='card'>No signals available.</div>"
    rows = ""
    for s in signals:
        color = VERDICT_COLOR.get(s["verdict"], "#8b97a7")
        score = max(-1.0, min(1.0, float(s["score"])))
        half = abs(score) * 50.0
        side = (f"left:50%; width:{half:.0f}%" if score >= 0
                else f"right:50%; width:{half:.0f}%")
        rows += f"""
<tr>
  <td class='n'>{_esc(s['name'])}</td>
  <td class='v'>{_esc(s['value'])}</td>
  <td class='barc'><div class='bar'><div class='mid'></div>
    <div class='fill' style="{side}; background:{color}"></div></div></td>
  <td class='vd' style='color:{color}'><span class='dot' style='background:{color}'></span>{_esc(s['verdict'])}</td>
</tr>"""
    return f"<div class='card'><table class='sig'>{rows}</table></div>"


def confidence_ring_html(action, confidence, agreement, composite) -> str:
    color = DIR_COLOR.get(action, ACCENT)
    deg = int(confidence) * 3.6
    return f"""
<div class='card'>
  <div class='conf-wrap'>
    <div class='ring' style="background:conic-gradient({color} {deg}deg, var(--line-2) {deg}deg)">
      <b>{confidence}%</b>
    </div>
    <div class='conf-meta'>
      <div><span class='k'>Rating</span> &nbsp;<span class='val' style='color:{color}'>{_esc(action)}</span></div>
      <div><span class='k'>Signal agreement</span> &nbsp;<span class='val'>{agreement}%</span></div>
      <div><span class='k'>Composite score</span> &nbsp;<span class='val'>{composite:+.2f}</span></div>
    </div>
  </div>
</div>"""


def probability_bar_html(probs: dict) -> str:
    order = [("Buy", DIR_COLOR["Buy"]), ("Hold", DIR_COLOR["Hold"]), ("Sell", DIR_COLOR["Sell"])]
    segs, leg = "", ""
    for label, color in order:
        v = int(probs.get(label, 0))
        segs += (f"<span style='width:{v}%; background:{color}'>{v if v >= 10 else ''}</span>"
                 if v > 0 else "")
        leg += (f"<span><span class='dot' style='background:{color}'></span>"
                f"{label} <b>{v}%</b></span>")
    return f"<div class='card'><div class='pstack'>{segs}</div><div class='pleg'>{leg}</div></div>"


def forecast_card_html(fc: dict, current_price) -> str:
    move = fc.get("projected_move_pct", 0)
    color = UP if move >= 0 else DOWN
    low, high = fc.get("low", 0), fc.get("high", 0)
    tgt = fc.get("target_price", 0)
    span = (high - low) or 1
    tgt_pos = max(2, min(98, (tgt - low) / span * 100))
    sign = "+" if move >= 0 else ""
    return f"""
<div class='card'>
  <div class='fc-top'>
    <div class='fc-move' style='color:{color}'>{sign}{move:.2f}%</div>
    <div class='fc-k'>Projected · ~21 sessions</div>
  </div>
  <div class='fc-scale'>
    <div class='fc-tick' style='left:0'></div>
    <div class='fc-tick tgt' style='left:{tgt_pos:.0f}%'></div>
    <div class='fc-tick' style='left:100%'></div>
    <div class='fc-tlabel' style='left:0'>${low:,.0f}</div>
    <div class='fc-tlabel' style='left:{tgt_pos:.0f}%; color:{color}'>${tgt:,.0f}</div>
    <div class='fc-tlabel' style='left:100%'>${high:,.0f}</div>
  </div>
  <div class='fc-rows'>
    <div><span>Downside</span><b>${low:,.2f}</b></div>
    <div><span>Target</span><b style='color:{color}'>${tgt:,.2f}</b></div>
    <div><span>Upside</span><b>${high:,.2f}</b></div>
    <div><span>1σ band</span><b>±{fc.get('band_pct', 0):.1f}%</b></div>
  </div>
</div>"""


def timeline_html(timeline: list[dict]) -> str:
    if not timeline:
        return "<div class='card'>No events available.</div>"
    items = ""
    for e in timeline:
        future = e.get("when") == "future"
        flag = "Upcoming" if future else "Past"
        items += f"""
<li class="{'future' if future else 'past'}">
  <span class='node'></span>
  <span class='d'>{_esc(e.get('date',''))}</span><span class='flag'>{flag}</span>
  <div class='l'>{_esc(e.get('label',''))}</div>
  <div class='dt'>{_esc(e.get('detail',''))}</div>
</li>"""
    return f"<div class='card'><ul class='tl'>{items}</ul></div>"


def news_feed_html(news: list[dict]) -> str:
    if not news:
        return "<div class='card'>No recent headlines found.</div>"
    items = ""
    for a in news:
        sent = a.get("sentiment", "Neutral")
        color = SENTIMENT_COLOR.get(sent, "#8b97a7")
        src = (a.get("source") or {}).get("name", "") if isinstance(a.get("source"), dict) else ""
        when = _esc(a.get("publishedAt", ""))
        url = a.get("url", "#")
        title = _esc(a.get("title", ""))
        link = (f"<a href='{_esc(url)}' target='_blank'>{title}</a>"
                if url and url != "#" else f"<span class='t'>{title}</span>")
        meta = when + (f" · {_esc(src)}" if src else "") + f" · {_esc(sent)}"
        items += f"""
<div class='nf-item'>
  <span class='nf-dot' style='background:{color}'></span>
  <div class='nf-body'>{link}<div class='nf-meta'>{meta}</div></div>
</div>"""
    return f"<div class='card'>{items}</div>"
