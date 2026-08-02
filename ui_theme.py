"""
Cyber-terminal theme for the AI Stock Analyst UI.

Holds the global CSS and a set of small pure functions that build the HTML
fragments (banner, signal matrix, probability bars, forecast, timeline, news
feed, scan terminal). Kept separate from ``streamlit_app.py`` so the app file
stays about layout and data flow.
"""

from __future__ import annotations

import html

NEON = {"Buy": "#00ff9c", "Hold": "#ffcf3f", "Sell": "#ff3b6b"}
VERDICT_COLOR = {"Bullish": "#00ff9c", "Bearish": "#ff3b6b", "Neutral": "#7d8bab"}
SENTIMENT_COLOR = {"Positive": "#00ff9c", "Negative": "#ff3b6b", "Neutral": "#7d8bab"}
TYPE_ICON = {
    "earnings": "▣", "dividend": "❖", "move": "⟁", "news": "✦", "event": "◇",
}


def _esc(text) -> str:
    return html.escape(str(text if text is not None else ""))


# ---------------------------------------------------------------------------
# Global CSS
# ---------------------------------------------------------------------------

CYBER_CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Orbitron:wght@500;700;900&family=Share+Tech+Mono&family=JetBrains+Mono:wght@400;600&display=swap');

:root{
  --bg:#05070d; --panel:rgba(14,20,34,0.72); --line:rgba(0,229,255,0.16);
  --green:#00ff9c; --cyan:#00e5ff; --red:#ff3b6b; --amber:#ffcf3f; --purple:#b388ff;
  --txt:#cdd8ee; --muted:#6b7a99;
}

/* hide default Streamlit chrome for a full-screen terminal feel */
[data-testid="stHeader"], .stAppHeader{
  background:transparent !important; background-color:transparent !important;
}
[data-testid="stToolbar"], [data-testid="stDecoration"], #MainMenu, footer{
  visibility:hidden !important; height:0 !important;
}

.stApp{
  background:
    radial-gradient(1100px 600px at 15% -10%, rgba(0,229,255,0.08), transparent 60%),
    radial-gradient(900px 500px at 100% 0%, rgba(179,136,255,0.07), transparent 55%),
    #05070d;
  color:var(--txt);
  font-family:'JetBrains Mono','Share Tech Mono',monospace;
}
/* animated grid + scanline overlay */
.stApp::before{
  content:''; position:fixed; inset:0; pointer-events:none; z-index:0;
  background-image:
    linear-gradient(rgba(0,229,255,0.05) 1px, transparent 1px),
    linear-gradient(90deg, rgba(0,229,255,0.05) 1px, transparent 1px);
  background-size:44px 44px;
  animation:gridmove 18s linear infinite; opacity:.5;
}
.stApp::after{
  content:''; position:fixed; inset:0; pointer-events:none; z-index:1;
  background:repeating-linear-gradient(0deg, rgba(0,0,0,0.12) 0 2px, transparent 2px 4px);
  mix-blend-mode:overlay; opacity:.35;
}
@keyframes gridmove{from{background-position:0 0,0 0}to{background-position:44px 44px,44px 44px}}
.main .block-container{position:relative; z-index:2; max-width:1280px; padding-top:1.2rem;}

h1,h2,h3,h4{font-family:'Orbitron',sans-serif; letter-spacing:.04em;}

/* ---- header ---- */
.cy-header{margin:.2rem 0 1.1rem;}
.cy-title{
  font-family:'Orbitron',sans-serif; font-weight:900; font-size:2.5rem; line-height:1;
  background:linear-gradient(90deg,#00e5ff,#00ff9c 55%,#b388ff);
  -webkit-background-clip:text; background-clip:text; -webkit-text-fill-color:transparent;
  text-shadow:0 0 26px rgba(0,229,255,0.35); animation:flicker 4.5s infinite;
}
.cy-sub{color:var(--muted); font-size:.9rem; margin-top:.35rem; letter-spacing:.16em;}
.cy-sub .dot{color:var(--green);}
@keyframes flicker{0%,19%,21%,100%{opacity:1}20%{opacity:.72}55%{opacity:.9}}

/* ---- section titles ---- */
.sec-title{
  font-family:'Orbitron',sans-serif; font-size:.82rem; letter-spacing:.22em;
  color:var(--cyan); margin:1.3rem 0 .55rem; text-shadow:0 0 12px rgba(0,229,255,.4);
  border-bottom:1px solid var(--line); padding-bottom:.35rem;
}

/* ---- generic card ---- */
.cyber-card{
  background:var(--panel); border:1px solid var(--line); border-radius:10px;
  padding:16px 18px; backdrop-filter:blur(6px);
  box-shadow:0 0 0 1px rgba(255,255,255,0.02), inset 0 0 30px rgba(0,229,255,0.03);
}

/* ---- rating banner ---- */
.rating-banner{
  display:flex; flex-wrap:wrap; align-items:center; gap:22px;
  border:1px solid var(--line); border-radius:12px; padding:20px 24px; margin:.4rem 0 .6rem;
  background:linear-gradient(120deg, rgba(14,20,34,0.9), rgba(8,12,22,0.65));
  position:relative; overflow:hidden;
}
.rating-banner::before{
  content:''; position:absolute; left:0; top:0; bottom:0; width:6px;
}
.rb-id{flex:1 1 260px;}
.rb-ticker{font-family:'Orbitron',sans-serif; font-size:2rem; font-weight:900; color:#fff;}
.rb-name{color:var(--muted); font-size:.86rem; margin-top:2px;}
.rb-tags{margin-top:8px;}
.rb-tag{font-size:.68rem; letter-spacing:.12em; color:var(--muted);
  border:1px solid var(--line); border-radius:20px; padding:2px 10px; margin-right:6px;}
.rb-price{text-align:right;}
.rb-price .val{font-family:'Share Tech Mono',monospace; font-size:1.9rem; color:#fff;}
.rb-price .chg{font-size:.95rem; font-family:'Share Tech Mono',monospace;}
.rb-verdict{text-align:center; min-width:180px;}
.rb-rating{font-family:'Orbitron',sans-serif; font-weight:900; font-size:1.9rem;
  text-transform:uppercase; letter-spacing:.05em;}
.rb-conf{font-size:.72rem; letter-spacing:.18em; color:var(--muted); margin-top:2px;}
.rb-live{font-size:.66rem; letter-spacing:.16em; padding:3px 10px; border-radius:4px;
  display:inline-block; margin-bottom:6px;}
.rb-live.on{color:#03110b; background:var(--green); box-shadow:0 0 14px rgba(0,255,156,.5);}
.rb-live.sim{color:#1a1405; background:var(--amber);}
.blink{animation:blink 1.3s steps(2,start) infinite;}
@keyframes blink{to{opacity:.25}}

/* ---- signal matrix ---- */
.sig-table{width:100%; border-collapse:collapse; font-size:.82rem;}
.sig-table td{padding:9px 8px; border-bottom:1px solid rgba(120,150,200,0.08);}
.sig-name{color:var(--txt);}
.sig-val{color:var(--muted); font-family:'Share Tech Mono',monospace; text-align:right; white-space:nowrap;}
.sig-bar-wrap{width:130px;}
.sig-bar-track{position:relative; height:7px; background:rgba(120,150,200,.12); border-radius:4px;}
.sig-bar-mid{position:absolute; left:50%; top:-2px; bottom:-2px; width:1px; background:rgba(255,255,255,.18);}
.sig-bar-fill{position:absolute; top:0; bottom:0; border-radius:4px;}
.sig-pill{font-size:.66rem; letter-spacing:.08em; padding:2px 9px; border-radius:20px;
  border:1px solid currentColor; white-space:nowrap;}

/* ---- probability bars ---- */
.pb-row{margin:10px 0;}
.pb-head{display:flex; justify-content:space-between; font-size:.78rem; margin-bottom:4px;}
.pb-track{height:12px; background:rgba(120,150,200,.1); border-radius:6px; overflow:hidden;}
.pb-fill{height:100%; border-radius:6px; transition:width .6s;}

/* ---- forecast ---- */
.fc-move{font-family:'Share Tech Mono',monospace; font-size:2rem; font-weight:600;}
.fc-row{display:flex; justify-content:space-between; font-size:.8rem; color:var(--muted); margin-top:8px;}
.fc-row b{color:var(--txt); font-family:'Share Tech Mono',monospace;}
.fc-band{height:8px; border-radius:5px; margin:12px 0 4px;
  background:linear-gradient(90deg, rgba(255,59,107,.5), rgba(255,207,63,.5), rgba(0,255,156,.5));}

/* ---- timeline ---- */
.tl{list-style:none; margin:0; padding:0;}
.tl li{position:relative; padding:8px 0 8px 26px; border-left:1px solid var(--line); margin-left:6px;}
.tl li .node{position:absolute; left:-7px; top:12px; width:12px; height:12px; border-radius:50%;
  background:#0a0e17; border:2px solid var(--cyan);}
.tl li.future .node{border-color:var(--green); box-shadow:0 0 10px var(--green);}
.tl-date{font-family:'Share Tech Mono',monospace; font-size:.72rem; color:var(--muted);}
.tl-label{font-size:.9rem; color:var(--txt);}
.tl-detail{font-size:.76rem; color:var(--muted);}
.tl-flag{font-size:.6rem; letter-spacing:.14em; padding:1px 7px; border-radius:10px; margin-left:8px;}
.tl-flag.future{color:#03110b; background:var(--green);}
.tl-flag.past{color:var(--muted); border:1px solid var(--line);}

/* ---- news feed ---- */
.nf{display:flex; flex-direction:column; gap:2px;}
.nf-item{display:flex; gap:12px; align-items:flex-start; padding:11px 4px;
  border-bottom:1px solid rgba(120,150,200,0.08);}
.nf-tag{font-size:.6rem; letter-spacing:.08em; padding:2px 8px; border-radius:4px;
  border:1px solid currentColor; margin-top:2px; white-space:nowrap;}
.nf-body a{color:var(--txt); text-decoration:none; font-size:.9rem;}
.nf-body a:hover{color:var(--cyan);}
.nf-meta{font-size:.7rem; color:var(--muted); font-family:'Share Tech Mono',monospace; margin-top:2px;}

/* ---- brief / landing ---- */
.brief p{color:var(--txt); font-size:.92rem; line-height:1.55;}
.brief .brief-reason{color:var(--muted); font-size:.86rem; margin-top:8px;}
.landing .landing-title{font-family:'Orbitron',sans-serif; color:var(--cyan);
  letter-spacing:.2em; margin-bottom:10px;}
.landing p{color:var(--txt); line-height:1.6;}
.landing-grid{display:grid; grid-template-columns:1fr 1fr; gap:14px; margin-top:16px;}
.landing-grid div{background:rgba(0,229,255,0.04); border:1px solid var(--line); border-radius:8px;
  padding:12px 14px; font-size:.85rem; color:var(--txt);}
.landing-grid span{display:block; font-family:'Orbitron',sans-serif; color:var(--green);
  font-size:1.1rem; margin-bottom:4px;}

.mini-metric{font-size:.74rem; color:var(--muted); text-align:center; letter-spacing:.08em; margin-top:-6px;}
.mini-metric b{color:var(--cyan); font-family:'Share Tech Mono',monospace;}

/* ---- scan terminal ---- */
.scan{background:#03060c; border:1px solid var(--line); border-radius:10px; padding:18px 20px;
  font-family:'Share Tech Mono',monospace; box-shadow:inset 0 0 40px rgba(0,229,255,0.05);}
.scan-head{color:var(--cyan); font-size:.8rem; letter-spacing:.16em; margin-bottom:10px;}
.scan-line{font-size:.84rem; margin:3px 0; color:var(--txt);}
.scan-line .ok{color:var(--green);} .scan-line .scan-t{color:var(--cyan);}
.scan-line .calc{color:var(--amber);} .scan-line .done{color:var(--purple);}
.scan-cursor{display:inline-block; width:9px; height:15px; background:var(--green);
  margin-left:3px; animation:blink 1s steps(2) infinite; vertical-align:middle;}

.disclaimer{margin-top:2.4rem; padding-top:1rem; border-top:1px solid var(--line);
  color:var(--muted); font-size:.74rem; line-height:1.5;}

/* ---- Streamlit widget theming ---- */
section[data-testid="stSidebar"]{background:#070a12; border-right:1px solid var(--line);}
.side-brand{font-family:'Orbitron',sans-serif; font-weight:900; font-size:1.35rem; color:var(--cyan);
  letter-spacing:.06em; text-shadow:0 0 16px rgba(0,229,255,.4);}
.side-brand span{color:var(--green);}
.side-clock{font-family:'Share Tech Mono',monospace; color:var(--muted); font-size:.78rem; margin:.3rem 0 1rem;}
.side-label{font-family:'Orbitron',sans-serif; font-size:.68rem; letter-spacing:.2em; color:var(--muted);
  margin:1.1rem 0 .5rem;}
.wl-row{background:rgba(0,229,255,0.04); border-radius:6px; padding:6px 10px; margin:5px 0; font-size:.8rem;}
.wl-price{color:var(--muted); font-family:'Share Tech Mono',monospace;}
.wl-conf{float:right; color:var(--cyan); font-family:'Share Tech Mono',monospace;}
.side-foot{color:var(--muted); font-size:.68rem; margin-top:1.6rem; line-height:1.5;}

.stTextInput input{
  background:#03060c !important; color:var(--green) !important;
  border:1px solid var(--line) !important; border-radius:8px !important;
  font-family:'Share Tech Mono',monospace !important; letter-spacing:.04em;
}
.stTextInput input:focus{border-color:var(--green) !important; box-shadow:0 0 14px rgba(0,255,156,.25) !important;}

.stButton>button, .stFormSubmitButton>button{
  background:rgba(0,229,255,0.06) !important; color:var(--cyan) !important;
  border:1px solid var(--line) !important; border-radius:8px !important;
  font-family:'Orbitron',sans-serif !important; letter-spacing:.08em; font-weight:600;
  transition:all .18s;
}
.stButton>button:hover, .stFormSubmitButton>button:hover{
  background:var(--cyan) !important; color:#03060c !important;
  box-shadow:0 0 18px rgba(0,229,255,.5) !important; border-color:var(--cyan) !important;
}
.streamlit-expanderHeader, details summary{color:var(--cyan) !important;}
[data-testid="stExpander"]{background:var(--panel); border:1px solid var(--line) !important; border-radius:10px;}
[data-testid="stExpander"] *{color:var(--txt);}
</style>
"""


# ---------------------------------------------------------------------------
# HTML builders
# ---------------------------------------------------------------------------

def header_html() -> str:
    return """
<div class='cy-header'>
  <div class='cy-title'>AI STOCK ANALYST</div>
  <div class='cy-sub'>CYBER INTELLIGENCE TERMINAL <span class='dot'>●</span>
  LIVE MARKET SCRAPING · SIGNAL ENGINE · PROBABILISTIC RATINGS</div>
</div>
"""


def scan_terminal_html(ticker: str, lines: list[tuple[str, str]]) -> str:
    cls = {"[ OK ]": "ok", "[SCAN]": "scan-t", "[CALC]": "calc", "[DONE]": "done"}
    body = ""
    for tag, msg in lines:
        c = cls.get(tag, "ok")
        body += f"<div class='scan-line'><span class='{c}'>{_esc(tag)}</span> {_esc(msg)}</div>"
    body += "<div class='scan-line'><span class='ok'>root@market:~$</span>" \
            "<span class='scan-cursor'></span></div>"
    return (
        f"<div class='scan'><div class='scan-head'>▚ SCANNING TARGET :: "
        f"{_esc(ticker)} :: acquiring intelligence</div>{body}</div>"
    )


def rating_banner_html(*, ticker, company, rating, action, confidence, price,
                       change, change_pct, live, sector, industry) -> str:
    color = NEON.get(action, "#00e5ff")
    price_str = f"${price:,.2f}" if price is not None else "—"
    if change is not None and change_pct is not None:
        chg_color = "#00ff9c" if change >= 0 else "#ff3b6b"
        arrow = "▲" if change >= 0 else "▼"
        chg = (f"<span class='chg' style='color:{chg_color}'>"
               f"{arrow} {change:+,.2f} ({change_pct:+.2f}%)</span>")
    else:
        chg = ""
    live_badge = (
        "<span class='rb-live on'>● LIVE FEED</span>" if live
        else "<span class='rb-live sim'>◐ SIMULATION</span>"
    )
    tags = "".join(
        f"<span class='rb-tag'>{_esc(t)}</span>"
        for t in (sector, industry) if t and t != "Unknown"
    )
    return f"""
<div class='rating-banner' style="--edge:{color}">
  <style>.rating-banner::before{{background:{color}; box-shadow:0 0 22px {color}}}</style>
  <div class='rb-id'>
    <div class='rb-ticker'>{_esc(ticker)}</div>
    <div class='rb-name'>{_esc(company)}</div>
    <div class='rb-tags'>{tags}</div>
  </div>
  <div class='rb-price'>
    {live_badge}
    <div class='val'>{price_str}</div>
    {chg}
  </div>
  <div class='rb-verdict'>
    <div class='rb-rating' style="color:{color}; text-shadow:0 0 20px {color}">{_esc(rating)}</div>
    <div class='rb-conf'>CONFIDENCE <b style="color:{color}">{confidence}%</b></div>
  </div>
</div>
"""


def signal_matrix_html(signals: list[dict]) -> str:
    if not signals:
        return "<div class='cyber-card'>No signals available.</div>"
    rows = ""
    for s in signals:
        color = VERDICT_COLOR.get(s["verdict"], "#7d8bab")
        score = max(-1.0, min(1.0, float(s["score"])))
        half = abs(score) * 50.0
        if score >= 0:
            fill = f"left:50%; width:{half:.0f}%; background:linear-gradient(90deg,{color},{color}); box-shadow:0 0 8px {color}"
        else:
            fill = f"right:50%; width:{half:.0f}%; background:linear-gradient(90deg,{color},{color}); box-shadow:0 0 8px {color}"
        rows += f"""
<tr>
  <td class='sig-name'>{_esc(s['name'])}</td>
  <td class='sig-val'>{_esc(s['value'])}</td>
  <td class='sig-bar-wrap'><div class='sig-bar-track'><div class='sig-bar-mid'></div>
    <div class='sig-bar-fill' style="{fill}"></div></div></td>
  <td style="text-align:right"><span class='sig-pill' style="color:{color}">{_esc(s['verdict'])}</span></td>
</tr>"""
    return f"<div class='cyber-card'><table class='sig-table'>{rows}</table></div>"


def probability_bars_html(probs: dict) -> str:
    order = [("Buy", NEON["Buy"]), ("Hold", NEON["Hold"]), ("Sell", NEON["Sell"])]
    rows = ""
    for label, color in order:
        val = int(probs.get(label, 0))
        rows += f"""
<div class='pb-row'>
  <div class='pb-head'><span style="color:{color}">{label}</span>
    <span style="color:{color};font-family:'Share Tech Mono',monospace">{val}%</span></div>
  <div class='pb-track'><div class='pb-fill'
    style="width:{val}%; background:linear-gradient(90deg,{color}88,{color}); box-shadow:0 0 12px {color}"></div></div>
</div>"""
    return f"<div class='cyber-card'>{rows}</div>"


def forecast_card_html(fc: dict, current_price) -> str:
    move = fc.get("projected_move_pct", 0)
    color = "#00ff9c" if move >= 0 else "#ff3b6b"
    arrow = "▲" if move >= 0 else "▼"
    return f"""
<div class='cyber-card'>
  <div class='fc-move' style="color:{color}; text-shadow:0 0 18px {color}">{arrow} {move:+.2f}%</div>
  <div style="color:var(--muted); font-size:.74rem; letter-spacing:.1em">PROJECTED MOVE · ~21 SESSIONS</div>
  <div class='fc-band'></div>
  <div class='fc-row'><span>Downside</span><b>${fc.get('low', 0):,.2f}</b></div>
  <div class='fc-row'><span>Target</span><b style="color:{color}">${fc.get('target_price', 0):,.2f}</b></div>
  <div class='fc-row'><span>Upside</span><b>${fc.get('high', 0):,.2f}</b></div>
  <div class='fc-row'><span>1σ band</span><b>±{fc.get('band_pct', 0):.1f}%</b></div>
</div>"""


def timeline_html(timeline: list[dict]) -> str:
    if not timeline:
        return "<div class='cyber-card'>No timeline events available.</div>"
    items = ""
    for e in timeline:
        future = e.get("when") == "future"
        icon = TYPE_ICON.get(e.get("type", "event"), "◇")
        flag = ("<span class='tl-flag future'>UPCOMING</span>" if future
                else "<span class='tl-flag past'>PAST</span>")
        items += f"""
<li class="{'future' if future else 'past'}">
  <span class='node'></span>
  <span class='tl-date'>{_esc(e.get('date',''))}</span>{flag}
  <div class='tl-label'>{icon} {_esc(e.get('label',''))}</div>
  <div class='tl-detail'>{_esc(e.get('detail',''))}</div>
</li>"""
    return f"<div class='cyber-card'><ul class='tl'>{items}</ul></div>"


def news_feed_html(news: list[dict]) -> str:
    if not news:
        return "<div class='cyber-card'>No recent headlines located.</div>"
    items = ""
    for a in news:
        sent = a.get("sentiment", "Neutral")
        color = SENTIMENT_COLOR.get(sent, "#7d8bab")
        src = (a.get("source") or {}).get("name", "") if isinstance(a.get("source"), dict) else ""
        when = _esc(a.get("publishedAt", ""))
        url = a.get("url", "#")
        title = _esc(a.get("title", ""))
        link = f"<a href='{_esc(url)}' target='_blank'>{title}</a>" if url and url != "#" else title
        items += f"""
<div class='nf-item'>
  <span class='nf-tag' style="color:{color}">{_esc(sent).upper()}</span>
  <div class='nf-body'>{link}
    <div class='nf-meta'>{when}{' · ' + _esc(src) if src else ''}</div></div>
</div>"""
    return f"<div class='cyber-card'><div class='nf'>{items}</div></div>"
