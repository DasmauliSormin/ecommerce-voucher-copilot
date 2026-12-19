"""VoucherWise: dashboard web interaktif (Milestone 5).

Jalankan:  uv run python app.py   lalu buka http://127.0.0.1:7860
"""
import base64
import html
import json
import sys
import time
import traceback
from pathlib import Path
from typing import Any, Dict, List

import gradio as gr

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "src"))

from agent_session import DEFAULT_MODEL, SIMILARITY_THRESHOLD, VoucherWiseEngine  # noqa: E402

LOG_PATH = ROOT / "reports" / "app_logs.jsonl"
ERR_PATH = ROOT / "reports" / "app_errors.log"
MAX_TURNS = 6  # giliran terakhir yang dibawa sebagai konteks multi-turn

EXAMPLES = [
    "Saya belanja Rp 400.000 pakai GOPAY. Kombinasi voucher apa yang paling hemat?",
    "Apakah voucher PAYDAY_BIGSALE_20 dan FLASH_SALE_50K bisa dipakai bersamaan? Jelaskan aturannya.",
    "Berapa batas maksimum diskon voucher platform reguler?",
    "Bagaimana kalau belanjanya Rp 250.000?",
    "Berapa harga saham Apple hari ini?",
]

# Ikon garis tipis (pengganti emoji). Dipasang lewat CSS mask supaya warnanya mengikuti teks dan lolos pembersih HTML Gradio.
_ICONS = {
    "book": '<path d="M2 4h6a4 4 0 0 1 4 4v13a3 3 0 0 0-3-3H2z"/><path d="M22 4h-6a4 4 0 0 0-4 4v13a3 3 0 0 1 3-3h7z"/>',
    "flow": '<circle cx="6" cy="6" r="2.5"/><circle cx="18" cy="12" r="2.5"/><circle cx="6" cy="18" r="2.5"/><path d="M8.5 6h4a3 3 0 0 1 3 3v.5M8.5 18h4a3 3 0 0 0 3-3v-.5"/>',
    "wrench": '<path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.6 2.6-2.4-.6-.6-2.4z"/>',
    "shield": '<path d="M12 3l8 3v6c0 5-3.5 8-8 9-4.5-1-8-4-8-9V6z"/><path d="M8.5 12l2.5 2.5L16 9.5"/>',
    "search": '<circle cx="11" cy="11" r="7"/><path d="M20 20l-4-4"/>',
    "tag": '<path d="M3 12V4h8l10 10-8 8z"/><circle cx="7.5" cy="8.5" r="1.2"/>',
    "filecheck": '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4"/><path d="M9 14l2 2 4-4"/>',
}


def _icon_uri(name: str) -> str:
    from urllib.parse import quote
    svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" '
           'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">' + _ICONS[name] + '</svg>')
    return "data:image/svg+xml," + quote(svg)


def _icon_css() -> str:
    from urllib.parse import quote
    out = [".ic {display:inline-block;width:1.1em;height:1.1em;vertical-align:-.2em;background:currentColor;"
           "-webkit-mask:var(--m) center/contain no-repeat;mask:var(--m) center/contain no-repeat}"]
    for name, body in _ICONS.items():
        svg = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="black" '
               'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">' + body + '</svg>')
        out.append(f'.i-{name} {{--m:url("data:image/svg+xml,{quote(svg)}")}}')
    return "\n".join(out) + "\n"


def _ic(name: str) -> str:
    return f'<span class="ic i-{name}"></span>'


THEME = gr.themes.Soft(primary_hue="teal")

# Font Inter dimuat dari Google Fonts bila ada internet; jika tidak, otomatis memakai Segoe UI atau font sistem.
HEAD = (
    '<link rel="preconnect" href="https://fonts.googleapis.com">'
    '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
    '<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap" rel="stylesheet">'
)

LOGO_SVG = (
    '<svg viewBox="0 0 96 96" xmlns="http://www.w3.org/2000/svg" aria-hidden="true">'
    '<defs><linearGradient id="vwbg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#115e59"/><stop offset="1" stop-color="#14b8a6"/></linearGradient></defs>'
    '<rect width="96" height="96" rx="22" fill="url(#vwbg)"/>'
    '<g transform="rotate(-8 48 48)">'
    '<path d="M18 27h60a5 5 0 0 1 5 5v9a7 7 0 0 0 0 14v9a5 5 0 0 1-5 5H18a5 5 0 0 1-5-5v-9a7 7 0 0 0 0-14v-9a5 5 0 0 1 5-5z" fill="#fff"/>'
    '<path d="M24 49l8 8 15-17" fill="none" stroke="#0d9488" stroke-width="6" stroke-linecap="round" stroke-linejoin="round"/>'
    '<line x1="58" y1="33" x2="58" y2="63" stroke="#99f6e4" stroke-width="2.5" stroke-dasharray="4 4" stroke-linecap="round"/>'
    '<path d="M70 39l2.2 6.3 6.3 2.2-6.3 2.2L70 56l-2.2-6.3-6.3-2.2 6.3-2.2z" fill="#f59e0b"/></g></svg>'
)

LOGO_HERO = (
    '<div class="hero"><div class="hero-top">'
    f'<div class="hero-logo">{LOGO_SVG}</div>'
    '<div class="hero-text">'
    '<div class="brand"><span class="brand-a">Voucher</span><span class="brand-b">Wise</span>'
    '<span class="brand-tag">AI Copilot</span></div>'
    '<p class="sub">Asisten pintar untuk menemukan kombinasi voucher paling hemat di <b>BelanjaHemat</b>. '
    'Jawaban bersumber dari SOP resmi dan dihitung solver CSP. Rekomendasi bersifat saran, keputusan akhir tetap pada Anda.</p>'
    '</div></div>'
    f'<div class="hero-chips"><span class="chip">{_ic("book")}Dikutip dari SOP</span><span class="chip">{_ic("flow")}Jejak penalaran ReAct</span>'
    f'<span class="chip">{_ic("wrench")}Alat MCP transparan</span><span class="chip">{_ic("shield")}Sitasi terverifikasi</span></div></div>'
)

WELCOME_HTML = (
    '<div class="welcome">'
    '<div class="welcome-logo"></div>'
    '<div class="hi">Halo, selamat datang di VoucherWise</div>'
    '<h2>Mau hemat berapa hari ini?</h2>'
    '<p>Ceritakan belanja Anda. Saya carikan kombinasi voucher paling hemat yang tetap sesuai aturan SOP.</p>'
    '</div>'
)

EXAMPLE_CARDS = [
    {"display_text": "Kombinasi hemat\nBelanja Rp 400.000 via GOPAY", "text": EXAMPLES[0]},
    {"display_text": "Validasi kode\nPAYDAY_BIGSALE_20 + FLASH_SALE_50K", "text": EXAMPLES[1]},
    {"display_text": "Aturan SOP\nBatas maksimum diskon platform", "text": EXAMPLES[2]},
]
_EXAMPLE_ICONS = ["tag", "filecheck", "book"]

CSS = """
:root, .gradio-container {--font: "Inter","Segoe UI",system-ui,-apple-system,sans-serif !important}
:root {--teal:#0d9488; --teal-d:#0f766e; --ink:#0f172a; --mute:#64748b; --line:#e2e8f0}
body, .gradio-container {background:linear-gradient(180deg,#ecfdf5 0%,#f8fafc 320px) !important}
.gradio-container {max-width: 1440px !important; margin: 0 auto !important}
footer {display:none !important}

/* Hero */
.hero {background:linear-gradient(115deg,#0f766e 0%,#0d9488 55%,#2dd4bf 100%);border-radius:20px;
  padding:22px 28px;color:#fff;box-shadow:0 14px 34px -14px rgba(15,118,110,.65);margin-bottom:6px}
.hero-top {display:flex;align-items:center;gap:14px}
.hero-logo {font-size:34px;background:rgba(255,255,255,.18);border-radius:14px;width:56px;height:56px;
  display:flex;align-items:center;justify-content:center}
.hero h1 {margin:0;font-size:30px;font-weight:800;letter-spacing:-.5px;color:#fff}
.hero .sub {margin:2px 0 0;font-size:14px;opacity:.95;color:#fff}
.hero-chips {margin-top:14px;display:flex;flex-wrap:wrap;gap:8px}
.chip {background:rgba(255,255,255,.18);border:1px solid rgba(255,255,255,.35);border-radius:999px;
  padding:3px 12px;font-size:12px;font-weight:600;color:#fff}

/* Kartu utama */
#chatbot {border-radius:18px !important;border:1px solid var(--line) !important;
  box-shadow:0 8px 26px -16px rgba(15,23,42,.35) !important;background:#fff !important}
#side {background:#fff;border:1px solid var(--line);border-radius:18px;padding:6px 14px 14px;
  box-shadow:0 8px 26px -16px rgba(15,23,42,.35)}
#inputbar {background:#fff;border:1px solid var(--line);border-radius:16px;padding:6px;
  box-shadow:0 6px 20px -14px rgba(15,23,42,.35)}
#inputbar textarea {font-size:15px !important;border:1px solid var(--line) !important;border-radius:12px !important;box-shadow:none !important}
#inputbar .block, #inputbar .styler {border:none !important;box-shadow:none !important;background:transparent !important}
#inputbar textarea:focus {border-color:var(--teal) !important;box-shadow:0 0 0 3px rgba(20,184,166,.18) !important}
.hero b, .hero p, .hero span {color:#fff !important}
#chatbot .placeholder {padding:0 14px}
#btn-send {background:linear-gradient(120deg,#0f766e,#14b8a6) !important;border:none !important;color:#fff !important;
  font-weight:700 !important;border-radius:12px !important;box-shadow:0 8px 18px -10px rgba(15,118,110,.8)}
#btn-send:hover {filter:brightness(1.06);transform:translateY(-1px)}
#btn-stop, #btn-new {border-radius:12px !important;font-weight:600 !important;border:1px solid var(--line) !important}
#btn-stop:hover {border-color:#f87171 !important;color:#b91c1c !important}
#btn-new:hover {border-color:var(--teal) !important;color:var(--teal-d) !important}

/* Kartu contoh pada layar kosong */
#chatbot .examples, #chatbot [class*="example"] {gap:10px}
#chatbot button[class*="example"], #chatbot .example {border-radius:14px !important;border:1px solid #99f6e4 !important;
  background:linear-gradient(180deg,#f0fdfa,#fff) !important;text-align:left;transition:all .15s ease;
  box-shadow:0 4px 14px -10px rgba(13,148,136,.7)}
#chatbot button[class*="example"]:hover, #chatbot .example:hover {transform:translateY(-2px);border-color:var(--teal) !important;
  box-shadow:0 10px 22px -12px rgba(13,148,136,.8)}

/* Badge, kartu sumber, status */
.badge {display:inline-block;padding:2px 10px;border-radius:999px;font-size:12px;font-weight:600;white-space:nowrap}
.b-ok {background:#d1fae5;color:#065f46} .b-err {background:#fee2e2;color:#991b1b}
.b-run {background:#fef3c7;color:#92400e} .b-idle {background:#e5e7eb;color:#374151}
.src-card {border:1px solid var(--line);border-left:4px solid var(--teal);border-radius:10px;padding:8px 12px;margin:8px 0;background:#fcfffe}
.src-card summary {cursor:pointer;font-size:13px}
.src-card .isi {font-size:13px;margin-top:6px;white-space:pre-wrap;color:#334155}
.warn {color:#991b1b;font-size:13px}
.statusbar {padding:6px 12px;font-size:13px;background:#fff;border:1px solid var(--line);border-radius:999px;
  display:flex;flex-wrap:wrap;gap:6px;align-items:center;width:fit-content;max-width:100%;border-radius:16px;box-sizing:border-box}
.statusbar .badge {font-size:11px;letter-spacing:-.1px;max-width:100%;overflow-wrap:anywhere;white-space:normal;word-break:break-word}
.empty {text-align:center;color:var(--mute);padding:34px 12px;border:2px dashed var(--line);border-radius:14px;margin-top:10px}
.empty b {color:var(--ink)}
table.tools {width:100%;table-layout:fixed;font-size:13px;border-collapse:collapse}
table.tools td, table.tools th {word-break:break-word;padding:6px 8px;border-bottom:1px solid var(--line);text-align:left}
table.tools th {color:var(--mute);font-weight:600;font-size:12px;text-transform:uppercase;letter-spacing:.4px}
.note {font-size:12px;color:var(--mute);text-align:center;margin-top:8px}

/* Latar bertitik halus */
body {background-image:radial-gradient(rgba(13,148,136,.13) 1.2px, transparent 1.2px) !important;background-size:24px 24px !important}

/* Hero & logo */
.hero {background:radial-gradient(circle at 92% 8%, rgba(255,255,255,.30), transparent 38%),
  radial-gradient(circle at 6% 130%, rgba(253,230,138,.32), transparent 42%),
  linear-gradient(115deg,#0f766e 0%,#0d9488 55%,#2dd4bf 100%) !important}
.hero-logo {flex:0 0 auto;width:76px !important;height:76px !important;background:transparent !important;
  border:3px solid rgba(255,255,255,.85);border-radius:24px !important;padding:0;overflow:hidden;
  box-shadow:0 12px 26px -10px rgba(0,0,0,.45)}
.hero-logo svg {width:100%;height:100%;display:block}
.hero-text {min-width:0}
.brand {display:flex;align-items:center;gap:10px;flex-wrap:wrap;line-height:1}
.brand-a {font-size:36px;font-weight:800;letter-spacing:-1px;color:#fff}
.hero .brand-b {font-size:36px;font-weight:800;letter-spacing:-1px;color:#fde68a !important;margin-left:-8px}
.hero .brand-tag {font-size:11px;font-weight:700;letter-spacing:1.2px;text-transform:uppercase;color:#0f766e !important;
  background:#fde68a;border-radius:999px;padding:4px 10px}
.hero .sub {margin:8px 0 0 !important;font-size:14px;line-height:1.5;max-width:900px}

/* Gelembung chat */
#chatbot .message.user {background:linear-gradient(120deg,#0f766e,#14b8a6) !important;border:none !important;
  border-radius:18px 18px 4px 18px !important;box-shadow:0 8px 18px -12px rgba(15,118,110,.8)}
#chatbot .message.user, #chatbot .message.user * {color:#fff !important}
#chatbot .message.bot {background:#fff !important;border:1px solid var(--line) !important;
  border-radius:18px 18px 18px 4px !important;box-shadow:0 8px 20px -16px rgba(15,23,42,.45)}
#chatbot .thought-group {border-left:4px solid #5eead4 !important;border-radius:10px !important;background:#f0fdfa !important}

/* Panel samping */
.side-head {padding:10px 4px 2px}
.side-head b {display:block;font-size:16px;color:var(--ink)}
.side-head span {font-size:12px;color:var(--mute)}
.fineprint {font-size:12px;color:var(--mute);text-align:center;margin:8px 0 2px}

/* Layar sambutan */
.welcome {text-align:center;padding:10px 18px 0}
.welcome-logo {width:64px;height:64px;margin:0 auto 10px;border-radius:20px;overflow:hidden;
  box-shadow:0 12px 24px -12px rgba(15,118,110,.8)}
.welcome h2 {margin:0 0 6px;font-size:24px;font-weight:800;letter-spacing:-.4px;color:#0f172a}
.welcome p {margin:0 auto;max-width:520px;font-size:14px;line-height:1.55;color:#475569}
.wf {display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin:16px auto 6px;max-width:640px}
.wf-item {background:linear-gradient(180deg,#f0fdfa,#fff);border:1px solid #ccfbf1;border-radius:14px;padding:12px 10px}
.wf-item b {display:block;font-size:13px;color:#0f766e}
.wf-item small {display:block;font-size:11.5px;line-height:1.4;color:#64748b;margin-top:2px}
.try {margin-top:14px;font-size:12px;font-weight:700;letter-spacing:.8px;text-transform:uppercase;color:#0d9488}

/* Tipografi: Inter (netral dan mudah dibaca), bobot lebih tenang */
body, .gradio-container, .gradio-container button, .gradio-container input, .gradio-container textarea {font-family:"Inter","Segoe UI",system-ui,-apple-system,sans-serif !important;font-feature-settings:"cv11","ss03";-webkit-font-smoothing:antialiased}
.brand-a, .hero .brand-b {font-weight:700 !important;letter-spacing:-.8px !important}
.welcome h2 {font-weight:700 !important;letter-spacing:-.3px !important}
.hero .brand-tag {font-weight:600 !important;letter-spacing:1px !important}
.chip {font-weight:500 !important;display:inline-flex;align-items:center;gap:6px}
.chip .ic {width:14px;height:14px;vertical-align:0}
.wf-ic {display:inline-flex !important;align-items:center;justify-content:center;width:36px;height:36px;border-radius:11px;
  background:#ccfbf1;color:#0f766e;margin-bottom:6px}
.wf-ic .ic {width:20px;height:20px;vertical-align:0}
.empty .ic {display:block;width:34px;height:34px;margin:0 auto 10px;color:#0d9488;font-size:inherit}
.side-head b .ic {color:#0d9488;margin-right:6px;width:17px;height:17px;vertical-align:-3px}
.statusbar .ic {color:#0d9488;width:16px;height:16px;vertical-align:-3px}

/* Kartu ringkasan hemat */
.sumcard {border:1px solid #99f6e4;background:linear-gradient(180deg,#f0fdfa,#fff);border-radius:16px;padding:14px 16px;margin:6px 0 14px;
  box-shadow:0 10px 24px -18px rgba(13,148,136,.9)}
.sum-head {display:flex;align-items:center;gap:8px;font-weight:700;color:#0f766e;font-size:14px}
.sum-pay {margin-left:auto;font-size:11px;font-weight:600;letter-spacing:.6px;text-transform:uppercase;background:#ccfbf1;color:#0f766e;
  border-radius:999px;padding:3px 10px}
.sum-grid {display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin:12px 0}
.sum-grid > div {background:#fff;border:1px solid var(--line);border-radius:12px;padding:10px 12px}
.sum-grid small {display:block;font-size:11px;color:var(--mute);margin-bottom:2px}
.sum-grid b {font-size:17px;color:var(--ink);letter-spacing:-.3px}
.sum-grid b.good {color:#047857}
.sum-grid .pay {background:linear-gradient(120deg,#0f766e,#14b8a6);border:none}
.sum-grid .pay small, .sum-grid .pay b {color:#fff}
.sum-vouchers {display:flex;flex-wrap:wrap;gap:6px}
.vchip {display:inline-flex;align-items:center;gap:8px;background:#fff;border:1px dashed #5eead4;border-radius:10px;padding:5px 10px;font-size:12px}
.vchip b {color:#0f172a;font-weight:600}.vchip i {font-style:normal;color:#047857;font-weight:600}
.vchip.none {border-style:solid;color:var(--mute)}
.sum-notes {margin:10px 0 0;padding-left:18px;font-size:12px;color:#475569;line-height:1.5}
.sum-foot {margin-top:10px;font-size:11px;color:var(--mute)}

/* Jawaban lebih lega dan masuk dengan halus */
#chatbot .message.bot {font-size:15px;line-height:1.7}
#chatbot .message.bot strong {color:#0f172a}
#chatbot .message {animation:vwrise .28s ease both}
@keyframes vwrise {from {opacity:0;transform:translateY(6px)} to {opacity:1;transform:none}}

/* ===== Tata letak v2: sidebar kiri, sambutan tengah, sidebar kanan transparansi ===== */
html, body, gradio-app, .gradio-container {background:
  radial-gradient(900px 520px at 8% -6%, #fce7f3 0%, transparent 60%),
  radial-gradient(800px 500px at 55% -10%, #ede9fe 0%, transparent 62%),
  radial-gradient(1000px 600px at 70% 112%, #ccfbf1 0%, transparent 60%),
  radial-gradient(700px 420px at 0% 100%, #e0f2fe 0%, transparent 60%), #fbfdff !important;
  background-attachment: fixed !important}
.gradio-container {max-width:none !important;width:100% !important;margin:0 !important}
.gradio-container .main.app, .gradio-container .app, .gradio-container main.fillable {max-width:none !important;width:100% !important;padding-left:20px !important;padding-right:20px !important}
#mainrow {max-width:2000px;width:100%;margin:0 auto;gap:22px;align-items:flex-start;padding:10px 18px}
#sb-left {background:rgba(255,255,255,.72) !important;backdrop-filter:blur(14px);border:1px solid rgba(226,232,240,.9) !important;border-radius:22px !important;padding:16px 14px !important;box-shadow:0 18px 40px -28px rgba(15,23,42,.4) !important}
#center {width:100%;min-width:0;padding-top:8px}
#side {background:rgba(255,255,255,.7) !important;border:1px solid rgba(226,232,240,.95) !important;border-radius:22px !important;padding:12px 16px 16px !important;box-shadow:0 18px 40px -28px rgba(15,23,42,.4) !important;align-self:flex-start}

/* Sidebar */
.sidebar, .sidebar-parent .sidebar {background:rgba(255,255,255,.72) !important;backdrop-filter:blur(14px);
  border:1px solid rgba(226,232,240,.9) !important;border-radius:22px;box-shadow:0 18px 40px -26px rgba(15,23,42,.35)}
.sb-brand {display:flex;align-items:center;gap:10px;padding:4px 2px 10px}
.sb-logo {width:40px;height:40px;border-radius:12px;overflow:hidden;box-shadow:0 8px 16px -8px rgba(15,118,110,.8)}
.sb-logo svg {width:100%;height:100%;display:block}
.sb-name {font-weight:700;font-size:17px;letter-spacing:-.4px;color:#0f172a;line-height:1.1}
.sb-name b {color:#0d9488}
.sb-sub {font-size:11px;color:#64748b;letter-spacing:.3px}
.sb-label {font-size:11px;font-weight:600;letter-spacing:.8px;text-transform:uppercase;color:#94a3b8;margin:14px 2px 6px}
.sb-list {margin:0;padding:0;list-style:none;font-size:13px;color:#334155}
.sb-list li {display:flex;gap:8px;align-items:flex-start;padding:7px 8px;border-radius:10px}
.sb-list li:hover {background:#f1f5f9}
.sb-list .ic {color:#0d9488;margin-top:2px;flex:0 0 auto}
.sb-foot {display:flex;align-items:center;gap:10px;background:#fff;border:1px solid var(--line);border-radius:14px;padding:10px 12px;margin-top:14px}
.sb-avatar {width:34px;height:34px;border-radius:50%;background:linear-gradient(135deg,#0f766e,#2dd4bf);color:#fff;
  display:flex;align-items:center;justify-content:center;font-weight:700;font-size:13px}
.sb-foot b {display:block;font-size:13px;color:#0f172a}.sb-foot small {font-size:11px;color:#64748b}
#btn-new {background:#e6f7f4 !important;color:#0f766e !important;border:none !important;border-radius:12px !important;
  font-weight:600 !important;height:44px;box-shadow:none !important}
#btn-new:hover {background:#ccfbf1 !important}
#btn-new::before {content:"+";font-size:20px;font-weight:400;margin-right:8px;line-height:1}
#sb-right .side-head {padding-top:2px}

/* Chat tengah */
#chatbot {background:transparent !important;border:none !important;box-shadow:none !important}
#chatbot .placeholder {display:flex;flex-direction:column;align-items:center;justify-content:center}
.welcome {padding-top:8px}
.welcome-logo {width:84px !important;height:84px !important;border-radius:26px !important;margin-bottom:14px !important;
  box-shadow:0 24px 44px -18px rgba(13,148,136,.75), 0 0 0 8px rgba(255,255,255,.55) !important}
.welcome .hi {font-size:15px;color:#64748b}
.welcome h2 {font-size:38px !important;font-weight:700 !important;letter-spacing:-1.2px !important;margin:4px 0 8px !important;color:#0f172a}
.welcome p {font-size:14.5px !important;max-width:460px !important;color:#64748b !important}

/* Kartu saran (contoh pertanyaan) */
#chatbot .examples {display:grid !important;grid-template-columns:repeat(3,minmax(0,1fr));gap:14px !important;width:100%;max-width:820px;margin:26px auto 0}
#chatbot .example {display:flex !important;flex-direction:column;align-items:flex-start;gap:10px;min-height:104px;padding:14px !important;min-width:0;overflow:hidden;
  background:rgba(255,255,255,.7) !important;border:1px solid rgba(226,232,240,.95) !important;border-radius:18px !important;
  box-shadow:0 10px 26px -20px rgba(15,23,42,.45) !important;backdrop-filter:blur(8px);text-align:left}
#chatbot .example:hover {transform:translateY(-3px);background:#fff !important;border-color:#99f6e4 !important;
  box-shadow:0 18px 34px -20px rgba(13,148,136,.7) !important}
#chatbot .example::before {content:"";width:22px;height:22px;background:#0f766e;-webkit-mask:var(--m) center/contain no-repeat;mask:var(--m) center/contain no-repeat}
#chatbot .example .example-text {display:block;white-space:pre-line;font-size:13px;color:#64748b;line-height:1.45}
#chatbot .example .example-text::first-line {font-size:15px;font-weight:600;color:#0f172a}

/* Kotak input berbingkai gradasi */
#center > #inputbar {background:linear-gradient(#fff,#fff) padding-box,
  linear-gradient(95deg,#f472b6,#fbbf24 28%,#34d399 55%,#38bdf8 78%,#818cf8) border-box !important;
  border:2px solid transparent !important;border-radius:26px !important;padding:10px 12px 10px !important;
  box-shadow:0 22px 44px -26px rgba(15,23,42,.45) !important;max-width:860px;margin:6px auto 0}
#inputbar #inputbar {background:none !important;border:none !important;box-shadow:none !important;padding:0 !important;margin:0 !important;max-width:none !important;width:100% !important}
#inputbar textarea {border:none !important;font-size:15.5px !important;padding:10px 8px !important;background:transparent !important}
#inputbar textarea:focus {box-shadow:none !important}
#inputrow {align-items:center;gap:8px;flex-wrap:nowrap !important}
.modelpill {display:inline-flex;align-items:center;gap:6px;background:#f1f5f9;border-radius:999px;padding:7px 12px;font-size:12.5px;color:#334155;white-space:nowrap}
.modelpill .ic {color:#0d9488}
#btn-send {min-width:96px !important;height:44px;border-radius:999px !important;background:#0f172a !important;color:#fff !important;
  box-shadow:0 10px 20px -10px rgba(15,23,42,.8) !important;font-weight:600 !important}
#btn-send::after {content:"→";margin-left:8px}
#btn-stop {height:44px;border-radius:999px !important;background:#fff !important;border:1px solid var(--line) !important;color:#475569 !important;min-width:88px !important}
.fineprint {margin-top:10px}

@media (max-width: 900px) {
  #chatbot .examples {grid-template-columns:1fr}
  #sb-left {order:3} #center {order:1} #side {order:2}
  .welcome h2 {font-size:30px !important}
  .modelpill {display:none}
}


.tl-card,.rel,.sumcard {margin-bottom:12px}
.tl-card {background:#fff;border:1px solid var(--line);border-radius:14px;padding:12px 14px}
.tl-title,.src-title {font-size:12px;font-weight:700;letter-spacing:.06em;text-transform:uppercase;color:var(--mute);margin-bottom:8px}
.src-title {margin-top:4px}
.tl {list-style:none;margin:0;padding:0;position:relative}
.tl li {display:flex;gap:10px;padding:0 0 10px 0;position:relative}
.tl li:last-child {padding-bottom:0}
.tl li::before {content:"";position:absolute;left:5px;top:14px;bottom:-2px;width:2px;background:#e2e8f0}
.tl li:last-child::before {display:none}
.tl-dot {width:12px;height:12px;border-radius:50%;background:#cbd5e1;flex:none;margin-top:3px;box-shadow:0 0 0 3px #fff;position:relative;z-index:1}
.tl-ok .tl-dot {background:#14b8a6} .tl-err .tl-dot {background:#ef4444} .tl-run .tl-dot {background:#f59e0b;animation:pulse 1s infinite}
@keyframes pulse {50% {opacity:.35}}
.tl b {display:block;font-size:13.5px;color:var(--ink)}
.tl small {color:var(--mute);font-size:12px} .tl code {font-size:11.5px;background:#f1f5f9;padding:1px 5px;border-radius:5px}
.rel {display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
.rel-i {background:#fff;border:1px solid var(--line);border-radius:12px;padding:8px 10px;border-top:3px solid #cbd5e1}
.rel-i.ok {border-top-color:#14b8a6} .rel-i.warn {border-top-color:#f59e0b}
.rel-i small {display:block;font-size:11px;color:var(--mute)} .rel-i b {font-size:13px;color:var(--ink);line-height:1.3;display:block;margin-top:2px}
.src-card {background:#fff;border:1px solid var(--line);border-radius:12px;padding:10px 12px;margin-bottom:8px}
.src-card.used {border-color:#99f6e4;background:#f0fdfa}
.src-card summary {cursor:pointer;list-style:none}
.src-name {font-weight:600;font-size:13px;color:var(--ink);word-break:break-word}
.src-meta {display:flex;align-items:center;gap:8px;margin-top:6px;flex-wrap:wrap}
.sbar {flex:1;min-width:60px;max-width:120px;height:6px;border-radius:99px;background:#e2e8f0;overflow:hidden}
.sbar i {display:block;height:100%;background:linear-gradient(90deg,#14b8a6,#0d9488);border-radius:99px}
.snum {font-size:12px;color:#334155;font-variant-numeric:tabular-nums}

table.tools th {font-size:11px;letter-spacing:.04em;text-transform:uppercase;white-space:nowrap}
table.tools td .badge {white-space:normal;overflow-wrap:anywhere;word-break:break-word;font-size:11px;line-height:1.3;max-width:100%}
table.tools td {vertical-align:top;overflow-wrap:anywhere}
table.tools td b {font-size:12px}

/* ===== Tema v3: sidebar gelap berwarna merek + aksen warna ===== */
#sb-left {background:linear-gradient(170deg,#0b3b3a 0%,#0f4f4c 48%,#14625e 100%) !important;border:1px solid rgba(255,255,255,.08) !important;
  box-shadow:0 28px 60px -30px rgba(6,60,58,.85), inset 0 1px 0 rgba(255,255,255,.12) !important;position:relative;overflow:hidden}
#sb-left::before {content:"";position:absolute;right:-70px;top:-70px;width:200px;height:200px;border-radius:50%;
  background:radial-gradient(circle,rgba(94,234,212,.28),transparent 68%);pointer-events:none}
#sb-left::after {content:"";position:absolute;left:-60px;bottom:-80px;width:220px;height:220px;border-radius:50%;
  background:radial-gradient(circle,rgba(251,191,36,.16),transparent 66%);pointer-events:none}
#sb-left > * {position:relative;z-index:1}
#sb-left .sb-name {color:#fff} #sb-left .sb-name b {color:#5eead4}
#sb-left .sb-sub {color:#99d5cf}
#sb-left .sb-logo {box-shadow:0 10px 22px -8px rgba(0,0,0,.55)}
#sb-left .sb-label {color:#7fc4bd}
#sb-left .sb-list, #sb-left .sb-list li, #sb-left .sb-list span {color:#d5f3ef !important}
#sb-left .sb-list .ic {background:#5eead4 !important}
#sb-left .sb-list li:hover {background:rgba(255,255,255,.07)}
#sb-left .sb-list .ic {color:#5eead4}
#sb-left .sb-foot {background:rgba(255,255,255,.08);border:1px solid rgba(255,255,255,.14)}
#sb-left .sb-foot b {color:#fff} #sb-left .sb-foot small {color:#a7d9d3}
#sb-left #btn-new {background:linear-gradient(135deg,#2dd4bf,#14b8a6) !important;color:#053b38 !important;font-weight:700 !important;
  box-shadow:0 12px 24px -12px rgba(45,212,191,.9) !important}
#sb-left #btn-new:hover {filter:brightness(1.07);transform:translateY(-1px)}
#sb-left .statusbar {background:rgba(255,255,255,.08);border:1px solid rgba(255,255,255,.16);color:#d5f3ef}
#sb-left .statusbar .ic {color:#5eead4}
#sb-left .statusbar .b-ok {background:rgba(45,212,191,.2);color:#99f6e4}
#sb-left .statusbar .b-err {background:rgba(248,113,113,.2);color:#fecaca}
#sb-left .statusbar .b-run {background:rgba(251,191,36,.2);color:#fde68a}
#sb-left .statusbar .b-idle {background:rgba(255,255,255,.1);color:#cfe9e6}
#sb-left .statusbar span[style] {color:#a7d9d3 !important}
.welcome h2 {background:linear-gradient(100deg,#0f172a 0%,#0f766e 55%,#0891b2 100%);-webkit-background-clip:text;background-clip:text;color:transparent !important}
#chatbot .message.user {background:linear-gradient(135deg,#0f766e,#0891b2) !important}
#btn-send {background:linear-gradient(135deg,#0f172a,#134e4a) !important}
.tl-ok .tl-dot {background:linear-gradient(135deg,#2dd4bf,#0891b2)}

/* ===== Tinggi mengikuti layar: tidak ada ruang kosong di bawah ===== */
#mainrow {align-items:stretch !important;min-height:calc(100vh - 78px)}
#sb-left {display:flex !important;flex-direction:column}
#sb-foot-wrap {margin-top:auto !important}
#sb-left .sb-foot {margin-top:14px}
#side {align-self:stretch !important}
#center {display:flex !important;flex-direction:column;justify-content:flex-end}
#chatbot {height:calc(100vh - 270px) !important;min-height:420px}

/* ===== Panel Transparansi AI: tertutup sampai tombol diklik ===== */
#side {display:none !important}
#mainrow.side-open #side {display:flex !important}
#btn-trans {position:relative;width:100% !important;height:42px;border-radius:12px !important;margin-top:8px;padding:0 14px 0 38px !important;
  font-weight:600 !important;font-size:14px !important;text-align:left;justify-content:flex-start;
  background:rgba(255,255,255,.08) !important;color:#d5f3ef !important;border:1px solid rgba(255,255,255,.22) !important;cursor:pointer}
#btn-trans::before {content:"";position:absolute;left:15px;top:50%;width:10px;height:10px;margin-top:-5px;border-radius:50%;background:rgba(255,255,255,.35);transition:.2s}
#btn-trans.on {background:rgba(94,234,212,.18) !important;color:#fff !important;border-color:#5eead4 !important}
#btn-trans.on::before {background:#5eead4;box-shadow:0 0 0 3px rgba(94,234,212,.3)}
#btn-trans:hover {background:rgba(255,255,255,.16) !important}

/* ===== Tema v4: warna tenang, datar, tanpa efek neon/pelangi ===== */
html, body, gradio-app, .gradio-container {background:#f4f6f5 !important;background-image:none !important}
#sb-left {background:#12403c !important;border:1px solid #0d3532 !important;box-shadow:0 10px 30px -18px rgba(15,23,42,.45) !important}
#sb-left::before, #sb-left::after {display:none !important}
#sb-left .sb-name b {color:#9ad9cf}
#sb-left #btn-new {background:#eaf3f1 !important;color:#12403c !important;box-shadow:none !important}
#sb-left #btn-new:hover {background:#fff !important;filter:none;transform:none}
#sb-left .statusbar, #sb-left .sb-foot {background:rgba(255,255,255,.06);border-color:rgba(255,255,255,.14)}
#sb-left .statusbar .b-ok {background:rgba(154,217,207,.18);color:#bfe9e2}
#sb-left .sb-list .ic {background:#9ad9cf !important}
.welcome h2 {background:none !important;-webkit-background-clip:initial;background-clip:initial;color:#0f172a !important}
.welcome-logo {box-shadow:0 6px 16px -10px rgba(15,23,42,.5) !important}
#chatbot .message.user {background:#12403c !important}
#chatbot .message.bot {box-shadow:none !important}
#center > #inputbar {background:#fff !important;border:1px solid #cfd8d6 !important;box-shadow:0 2px 10px -6px rgba(15,23,42,.25) !important}
#center > #inputbar:focus-within {border-color:#12403c !important;box-shadow:0 0 0 3px rgba(18,64,60,.12) !important}
#btn-send {background:#12403c !important;box-shadow:none !important}
#btn-send:hover {background:#0d3532 !important}
#chatbot .examples .example {background:#fff !important;border:1px solid #dde3e1 !important;box-shadow:0 1px 3px rgba(15,23,42,.05) !important}
#chatbot .examples .example:hover {border-color:#12403c !important;box-shadow:0 6px 16px -10px rgba(15,23,42,.35) !important;transform:translateY(-1px)}
#side {background:#fff !important;border:1px solid #dde3e1 !important;box-shadow:0 10px 30px -22px rgba(15,23,42,.35) !important}
.tl-ok .tl-dot {background:#12403c !important}
.rel-i.ok {border-top-color:#12403c}
.sumcard {background:#f7faf9 !important;border-color:#cfe0dc !important}
.sum-grid .pay {background:#12403c !important}
.src-card.used {background:#f4f9f8;border-color:#bcd6d1}
.sbar i {background:#12403c !important}
.tabs button.selected, button[role="tab"][aria-selected="true"] {color:#12403c !important;border-color:#12403c !important}

/* ===== Sidebar penuh: menempel ke tepi kiri, atas, dan bawah layar ===== */
.gradio-container .main.app, .gradio-container .app, .gradio-container main.fillable {padding:0 !important}
#mainrow {max-width:none !important;width:100% !important;margin:0 !important;padding:0 !important;gap:0 !important;min-height:100vh !important;align-items:stretch !important}
#sb-left {flex:0 0 280px !important;width:280px !important;min-width:280px !important;max-width:280px !important;
  border-radius:0 !important;border:none !important;border-right:1px solid #0d3532 !important;box-shadow:none !important;
  min-height:100vh !important;padding:22px 18px !important}
#center {padding:20px 28px 16px !important;min-width:0}
#side {margin:20px 20px 20px 0 !important;align-self:stretch !important;max-height:calc(100vh - 40px);overflow:auto}
#chatbot {height:calc(100vh - 250px) !important;min-height:420px}
@media (max-width: 768px) {
  #chatbot {height:auto !important;min-height:60vh !important}
  #chatbot .bubble-wrap, #chatbot .placeholder-content {height:auto !important;overflow:visible !important}
  #chatbot .placeholder {padding:40px 8px 0 !important}
  .wf {grid-template-columns:1fr}
  .sum-grid {grid-template-columns:1fr}
  .hero-top {align-items:flex-start}
  .hero {padding:16px 16px;border-radius:16px} .hero .brand-a, .hero .brand-b {font-size:28px} .hero-logo {width:58px !important;height:58px !important;border-radius:18px !important}
  .hero .sub {font-size:13px} .chip {font-size:11px;padding:2px 9px}
}
"""

# Logo layar sambutan dipasang lewat CSS (pembersih HTML Gradio membuang atribut viewBox pada SVG inline).
_LOGO_URI = "data:image/svg+xml;base64," + base64.b64encode(LOGO_SVG.encode("utf-8")).decode("ascii")
CSS += _icon_css()
for _i, _n in enumerate(_EXAMPLE_ICONS, 1):
    CSS += f'#chatbot .examples .example:nth-child({_i}) {{--m:url("{_icon_uri(_n)}")}}\n'
CSS += ".welcome-logo {background:url(\"" + _LOGO_URI + "\") center/cover no-repeat}\n"


def _esc(x: Any) -> str:
    return html.escape(str(x))


def render_tools(info: List[Dict[str, str]], stats: Dict[str, Dict[str, Any]], connected: bool, note: str = "") -> str:
    head = (
        f'<span class="badge {"b-ok" if connected else "b-err"}">'
        f'{"MCP terhubung" if connected else "MCP belum terhubung"}</span> '
        f'<span class="badge b-idle">{len(info)} alat</span>'
    )
    rows = []
    for t in info:
        s = stats.get(t["name"])
        if s is None:
            badge = '<span class="badge b-idle">siap</span>'
            extra = "belum dipanggil"
        else:
            cls = {"running": "b-run", "ok": "b-ok", "err": "b-err"}[s["state"]]
            label = {"running": "berjalan", "ok": s.get("status", "sukses"), "err": "galat"}[s["state"]]
            badge = f'<span class="badge {cls}">{_esc(label)}</span>'
            extra = f'{s["calls"]}× · {s["ms"]:.0f} ms' if s["state"] != "running" else f'{s["calls"]}×'
        rows.append(f"<tr><td><b>{_esc(t['name'])}</b><br><span style='color:#6b7280'>{_esc(t['description'])}</span></td><td>{badge}</td><td>{extra}</td></tr>")
    table = "<table class='tools'><colgroup><col style='width:42%'><col style='width:32%'><col style='width:26%'></colgroup><tr><th>Alat</th><th>Status</th><th>Dipanggil</th></tr>" + "".join(rows) + "</table>" if rows else ""
    return f"<div>{head}</div>{table}<div class='warn'>{_esc(note)}</div>" if note else f"<div>{head}</div>{table}"


def _rp(x: Any) -> str:
    """Format rupiah apa adanya dari angka keluaran solver (tanpa menghitung ulang)."""
    try:
        return "Rp" + f"{int(round(float(x))):,}".replace(",", ".")
    except Exception:
        return "-"


def render_summary(obs: Dict[str, Any] | None) -> str:
    """Kartu ringkasan hasil solver. Semua angka diambil langsung dari keluaran alat optimasi."""
    if not obs or obs.get("status") != "success":
        return ""
    chips = "".join(
        f'<span class="vchip"><b>{_esc(v.get("kode"))}</b><i>{_rp(v.get("penghematan_rp"))}</i></span>'
        for v in obs.get("voucher_terpilih", []) or []
    ) or '<span class="vchip none">Tidak ada voucher yang memenuhi syarat</span>'
    notes = []
    if obs.get("terkena_plafon"):
        notes.append(f'Nilai voucher {_rp(obs.get("nilai_voucher_sebelum_plafon_rp"))} dibatasi plafon subsidi platform '
                     f'{_rp(obs.get("plafon_subsidi_g1_rp"))} (SOP_08).')
    for k in obs.get("voucher_khusus_metode_tidak_diikutkan", []) or []:
        notes.append(f'{_esc(k.get("kode"))} tidak diikutkan karena hanya berlaku untuk metode {_esc(k.get("hanya_untuk_metode"))}.')
    note_html = "".join(f"<li>{n}</li>" for n in notes)
    return (
        '<div class="sumcard">'
        '<div class="sum-head"><span class="ic i-tag"></span>Ringkasan hemat'
        f'<span class="sum-pay">{_esc(obs.get("metode_pembayaran"))}</span></div>'
        '<div class="sum-grid">'
        f'<div><small>Subtotal belanja</small><b>{_rp(obs.get("subtotal_awal_rp"))}</b></div>'
        f'<div><small>Total hemat</small><b class="good">{_rp(obs.get("total_penghematan_rp"))}</b></div>'
        f'<div class="pay"><small>Total bayar</small><b>{_rp(obs.get("total_bayar_akhir_rp"))}</b></div>'
        '</div>'
        f'<div class="sum-vouchers">{chips}</div>'
        + (f'<ul class="sum-notes">{note_html}</ul>' if note_html else "")
        + '<div class="sum-foot">Angka dihitung solver CSP, bukan oleh model bahasa.</div></div>'
    )


_TOOL_LABEL = {
    "search_sop_knowledge_base": "Mencari di SOP",
    "cek_katalog_voucher": "Memeriksa katalog voucher",
    "optimasi_kombinasi_voucher": "Menghitung kombinasi dengan solver CSP",
    "validasi_manual_voucher": "Memvalidasi kode voucher",
}


def render_timeline(steps: List[Dict[str, Any]], done: bool = False, check: Dict[str, Any] | None = None) -> str:
    """Linimasa 'cara jawaban dibuat'. Hanya memuat peristiwa nyata dari satu giliran."""
    if not steps:
        return ""
    items = []
    for st in steps:
        state = st.get("state")
        cls = {"ok": "ok", "err": "err", "running": "run"}.get(state, "idle")
        label = _TOOL_LABEL.get(st.get("name"), st.get("name"))
        meta = "berjalan…" if state == "running" else f'{st.get("ms", 0) / 1000:.1f} dtk'
        items.append(
            f'<li class="tl-{cls}"><span class="tl-dot"></span><div><b>{_esc(label)}</b>'
            f'<small><code>{_esc(st.get("name"))}</code> · {meta}</small></div></li>'
        )
    if done:
        if check and check.get("n_total"):
            lbl = f'Memeriksa sitasi: {check["n_valid"]} dari {check["n_total"]} cocok'
            cls = "ok" if check["n_valid"] == check["n_total"] else "err"
        else:
            lbl, cls = "Jawaban disusun", "ok"
        items.append(f'<li class="tl-{cls}"><span class="tl-dot"></span><div><b>{_esc(lbl)}</b></div></li>')
    return '<div class="tl-card"><div class="tl-title">Cara jawaban dibuat</div><ol class="tl">' + "".join(items) + "</ol></div>"


def render_reliability(contexts: List[Dict[str, Any]], check: Dict[str, Any] | None, solver: Dict[str, Any] | None) -> str:
    """Tiga indikator keandalan yang dapat diperiksa langsung dari data giliran ini."""
    if not check:
        return ""
    n_t, n_v = check.get("n_total", 0), check.get("n_valid", 0)
    cite_ok = n_t > 0 and n_v == n_t
    cite_txt = f"{n_v}/{n_t}" if n_t else "0"
    cite_cls = "ok" if cite_ok else ("warn" if n_t else "idle")
    top = None
    for c in contexts:
        try:
            v = float(c.get("skor_similarity"))
            top = v if top is None else max(top, v)
        except Exception:
            pass
    src_txt = f"{len(contexts)} dokumen" + (f" · skor tertinggi {top:.2f}" if top is not None else "")
    calc = "Solver CSP" if solver else "Tidak ada hitungan"
    return (
        '<div class="rel">'
        f'<div class="rel-i {cite_cls}"><small>Sitasi valid</small><b>{cite_txt}</b></div>'
        f'<div class="rel-i {"ok" if contexts else "idle"}"><small>Sumber SOP</small><b>{_esc(src_txt)}</b></div>'
        f'<div class="rel-i {"ok" if solver else "idle"}"><small>Angka dihitung oleh</small><b>{calc}</b></div>'
        "</div>"
    )


def render_sources(contexts: List[Dict[str, Any]], check: Dict[str, Any] | None, solver: Dict[str, Any] | None = None,
                   timeline: str = "") -> str:
    summary = render_summary(solver)
    if not contexts:
        if summary or timeline:
            return timeline + summary
        return '<div class="empty"><span class="ic i-book"></span><b>Belum ada dokumen yang dirujuk</b><br>Sumber SOP beserta skor kemiripan dan penanda sitasi akan tampil di sini setelah Anda bertanya.</div>'
    valid_tags = set()
    if check:
        valid_tags = {c.get("sitasi_konteks") for c in check["cited"] if c.get("valid")}
    cards = []
    ordered = sorted(contexts, key=lambda c: 0 if c.get("sitasi") in valid_tags else 1)
    for c in ordered:
        used = c.get("sitasi") in valid_tags
        mark = '<span class="badge b-ok">dikutip ✓</span>' if used else ('<span class="badge b-idle">diambil, tidak dikutip</span>' if check else "")
        try:
            sc = float(c.get("skor_similarity"))
            pct = max(0, min(100, round(sc * 100)))
            bar = f'<span class="sbar"><i style="width:{pct}%"></i></span><span class="snum">{sc:.2f}</span>'
        except Exception:
            bar = ""
        cards.append(
            f'<details class="src-card{" used" if used else ""}"><summary><div class="src-name">{_esc(c.get("sitasi"))}</div>'
            f'<div class="src-meta">{bar}{mark}</div></summary>'
            f'<div class="isi">{_esc(c.get("isi_kebijakan", ""))}</div></details>'
        )
    out = '<div class="src-title">Dokumen yang dirujuk</div>' + "".join(cards)
    if check and check["n_total"]:
        bad = [c["tag"] for c in check["cited"] if not c.get("valid")]
        if bad:
            out += '<div class="warn">Perhatian: sitasi tidak ditemukan pada hasil retrieval: ' + ", ".join(_esc(b) for b in bad) + "</div>"
    return timeline + render_reliability(contexts, check, solver) + summary + out


def _fmt_args(args: Dict[str, Any]) -> str:
    return json.dumps(args, ensure_ascii=False)


def _short(obs: Any, n: int = 700) -> str:
    s = json.dumps(obs, ensure_ascii=False, indent=1) if not isinstance(obs, str) else obs
    return s if len(s) <= n else s[:n] + " …(dipotong)"


def _log(entry: Dict[str, Any]) -> None:
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False, default=str) + "\n")
    except Exception:
        pass


def render_bar(stats: Dict[str, Dict[str, Any]], connected: bool) -> str:
    """Satu baris status alat yang selalu terlihat di bawah chat (transparansi MCP)."""
    head = f'<span class="badge {"b-ok" if connected else "b-err"}">{"MCP terhubung" if connected else "MCP belum terhubung"}</span>'
    parts = []
    for name, st in stats.items():
        cls = {"ok": "b-ok", "err": "b-err", "running": "b-run"}.get(st.get("state"), "b-idle")
        mark = {"ok": "✓", "err": "✗", "running": "…"}.get(st.get("state"), "")
        parts.append(f'<span class="badge {cls}">{_esc(name)} {mark} {st.get("ms", 0) / 1000:.1f} dtk</span>' if st.get("state") != "running"
                     else f'<span class="badge {cls}">{_esc(name)} berjalan…</span>')
    tail = " ".join(parts) if parts else '<span style="color:#64748b;font-size:12px">Belum ada alat dipakai pada giliran ini</span>'
    return f'<div class="statusbar">{_ic("wrench")} {head} {tail}</div>'


def build_app(engine: VoucherWiseEngine) -> gr.Blocks:
    async def on_load():
        ok = await engine.ensure_started()
        note = "" if ok else f"Server MCP gagal start: {engine.last_error}"
        return render_tools(engine.tools_info, {}, ok, note), render_bar({}, ok)

    def on_stop(chat: List[Dict[str, Any]]):
        """Tutup spinner jejak ReAct dan beri keterangan bahwa pengguna menghentikan proses."""
        chat = [dict(m) for m in (chat or [])]
        changed = False
        for m in reversed(chat):
            meta = m.get("metadata") or {}
            if m.get("role") == "assistant" and meta.get("status") == "pending":
                m["metadata"] = {"title": "Jejak penalaran ReAct · dihentikan pengguna", "status": "done"}
                if str(m.get("content", "")).strip() in ("", "_Menunggu model…_"):
                    m["content"] = "_Proses dihentikan sebelum ada langkah yang selesai._"
                changed = True
                break
        if changed:
            chat.append({"role": "assistant", "content": "Proses dihentikan. Silakan ajukan pertanyaan baru."})
        connected = engine.session is not None
        return chat, render_bar({}, connected)

    async def respond(message: str, chat: List[Dict[str, Any]], turns: List[Any]):
        message = (message or "").strip()
        if not message:
            yield chat, "", turns, gr.skip(), gr.skip(), gr.skip()
            return

        chat = list(chat or []) + [{"role": "user", "content": message}]
        trace_md: List[str] = []
        trace_msg = {"role": "assistant", "content": "_Menunggu model…_",
                     "metadata": {"title": "Jejak penalaran ReAct", "status": "pending"}}
        chat.append(trace_msg)
        answer_msg: Dict[str, Any] | None = None
        answer = ""
        contexts: List[Dict[str, Any]] = []
        solver_obs: Dict[str, Any] | None = None
        stats: Dict[str, Dict[str, Any]] = {}
        step_count = 0
        tl: List[Dict[str, Any]] = []
        history = [c for t in (turns or [])[-MAX_TURNS:] for c in t]
        connected = engine.session is not None
        yield chat, "", turns, render_sources([], None), render_tools(engine.tools_info, stats, connected), render_bar(stats, connected)

        try:
            async for ev in engine.stream(message, history):
                kind = ev["type"]
                if kind == "token":
                    answer += ev["text"]
                    if answer_msg is None:
                        answer_msg = {"role": "assistant", "content": ""}
                        chat.append(answer_msg)
                    answer_msg["content"] = answer
                elif kind == "step":
                    step_count = ev["step"]
                    thought = ev["thought"] or "_(model langsung memanggil alat tanpa teks penalaran)_"
                    trace_md.append(f"**Langkah {ev['step']}**\n\n- **Thought:** {thought}")
                    if answer_msg is not None:  # teks sebelum pemanggilan alat = thought, bukan jawaban
                        chat.remove(answer_msg)
                        answer_msg, answer = None, ""
                elif kind == "tool_start":
                    s = stats.setdefault(ev["name"], {"calls": 0, "ms": 0.0, "state": "running", "status": ""})
                    s["state"] = "running"
                    tl.append({"name": ev["name"], "state": "running", "ms": 0})
                    trace_md.append(f"- **Action:** `{ev['name']}({_fmt_args(ev['args'])})` …")
                elif kind == "tool_end":
                    s = stats[ev["name"]]
                    s.update(calls=s["calls"] + 1, ms=ev["ms"], state="ok" if ev["ok"] else "err", status=ev["status"])
                    for t_ in reversed(tl):
                        if t_["name"] == ev["name"] and t_["state"] == "running":
                            t_.update(state="ok" if ev["ok"] else "err", ms=ev["ms"])
                            break
                    trace_md[-1] = f"- **Action:** `{ev['name']}({_fmt_args(ev['args'])})`"
                    trace_md.append(f"- **Observation** ({ev['status']}, {ev['ms']:.0f} ms):\n```json\n{_short(ev['observation'])}\n```")
                    for c in ev["observation"].get("contexts", []) or []:
                        if c.get("sitasi") not in {x.get("sitasi") for x in contexts}:
                            contexts.append(c)
                    if ev["name"] == "optimasi_kombinasi_voucher" and isinstance(ev["observation"], dict) \
                            and ev["observation"].get("status") == "success":
                        solver_obs = ev["observation"]
                elif kind == "final":
                    check = ev["citation_check"]
                    if answer_msg is None:
                        answer_msg = {"role": "assistant", "content": ""}
                        chat.append(answer_msg)
                    answer_msg["content"] = ev["text"] or "_(model tidak memberikan teks jawaban)_"
                    trace_msg["metadata"] = {
                        "title": f"Jejak penalaran ReAct · {len(ev['steps'])} panggilan alat · {ev['total_ms'] / 1000:.1f} dtk",
                        "status": "done",
                    }
                    trace_msg["content"] = "\n\n".join(trace_md) or "_Tidak ada alat yang dipanggil: model menjawab/menolak langsung._"
                    turns = list(turns or []) + [ev["turn_contents"]] if ev["turn_contents"] else list(turns or [])
                    _log({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "query": message, "answer": ev["text"],
                          "steps": ev["steps"], "total_ms": ev["total_ms"],
                          "citations": {k: check[k] for k in ("n_total", "n_valid")}, "model": engine.model})
                    yield chat, "", turns, render_sources(contexts, check, solver_obs, render_timeline(tl, True, check)), render_tools(engine.tools_info, stats, engine.session is not None), render_bar(stats, engine.session is not None)
                    return
                elif kind == "error":
                    raise RuntimeError(ev["message"])
                trace_msg["content"] = "\n\n".join(trace_md) or "_Menunggu model…_"
                yield chat, "", turns, render_sources(contexts, None, solver_obs, render_timeline(tl)), render_tools(engine.tools_info, stats, engine.session is not None), render_bar(stats, engine.session is not None)
        except Exception as exc:
            try:
                ERR_PATH.parent.mkdir(parents=True, exist_ok=True)
                with open(ERR_PATH, "a", encoding="utf-8") as f:
                    f.write(f"{time.strftime('%F %T')} {message!r}\n{traceback.format_exc()}\n")
            except Exception:
                pass
            trace_msg["metadata"] = {"title": "Jejak penalaran ReAct · terhenti", "status": "done"}
            trace_msg["content"] = "\n\n".join(trace_md) or "_Tidak ada langkah yang selesai._"
            chat.append({"role": "assistant", "content": f"Maaf, permintaan belum dapat diselesaikan.\n\n{exc}\n\nSilakan coba lagi atau persingkat pertanyaan."})
            yield chat, "", turns, render_sources(contexts, None, solver_obs, render_timeline(tl)), render_tools(engine.tools_info, stats, engine.session is not None), render_bar(stats, engine.session is not None)

    with gr.Blocks(title="VoucherWise · BelanjaHemat", fill_height=False) as demo:
        with gr.Row(elem_id="mainrow"):
            with gr.Column(scale=1, min_width=230, elem_id="sb-left"):
                gr.HTML(
                    f'<div class="sb-brand"><div class="sb-logo">{LOGO_SVG}</div>'
                    '<div><div class="sb-name">Voucher<b>Wise</b></div><div class="sb-sub">AI Copilot BelanjaHemat</div></div></div>'
                )
                clear = gr.Button("Percakapan baru", elem_id="btn-new")
                btn_trans = gr.Button("Transparansi AI", elem_id="btn-trans")
                gr.HTML('<div class="sb-label">Status sistem</div>')
                statusbar = gr.HTML(f'<div class="statusbar">{_ic("wrench")} <span class="badge b-idle">Menghubungkan ke server alat…</span></div>')
                gr.HTML(
                    '<div class="sb-label">Yang dilakukan VoucherWise</div><ul class="sb-list">'
                    f'<li>{_ic("tag")}<span>Mencari kombinasi voucher paling hemat dengan solver CSP</span></li>'
                    f'<li>{_ic("filecheck")}<span>Menjawab dari SOP resmi, lengkap dengan sitasi</span></li>'
                    f'<li>{_ic("search")}<span>Menampilkan jejak penalaran dan alat yang dipakai</span></li></ul>'
                )
                gr.HTML(
                    '<div class="sb-foot"><div class="sb-avatar">K16</div><div><b>Kelompok 16</b>'
                    '<small>Institut Teknologi Del · Kecerdasan Buatan</small></div></div>',
                    elem_id="sb-foot-wrap",
                )
            with gr.Column(scale=3, min_width=420, elem_id="center"):
                chatbot = gr.Chatbot(
                    label="Percakapan", height="58vh", autoscroll=True, render_markdown=True, elem_id="chatbot",
                    placeholder=WELCOME_HTML, examples=EXAMPLE_CARDS, show_label=False,
                )
                with gr.Group(elem_id="inputbar"):
                    msg = gr.Textbox(placeholder="Tanyakan voucher, aturan SOP, atau minta kombinasi hemat…", show_label=False, lines=1, max_lines=4, container=False)
                    with gr.Row(elem_id="inputrow"):
                        gr.HTML(f'<span class="modelpill">{_ic("flow")}{_esc(engine.model)}</span>')
                        stop = gr.Button("Hentikan", elem_id="btn-stop", scale=0)
                        send = gr.Button("Kirim", variant="primary", elem_id="btn-send", scale=0)
                gr.HTML('<div class="fineprint">Jawaban dibuat oleh AI dari SOP BelanjaHemat. Periksa kembali sebelum memutuskan.</div>')
            with gr.Column(scale=2, min_width=340, elem_id="side"):
                gr.HTML(f'<div class="side-head"><b>{_ic("search")} Transparansi AI</b><span>Bukti bahwa jawaban berasal dari SOP, bukan karangan model</span></div>')
                with gr.Tabs():
                    with gr.Tab("Hasil dan sumber"):
                        sources = gr.HTML(render_sources([], None))
                    with gr.Tab("Status alat MCP"):
                        tools = gr.HTML("<i>Menghubungkan ke server alat…</i>")
                    with gr.Tab("Info"):
                        gr.Markdown(
                            f"- Model: `{engine.model}`\n- Ambang kemiripan RAG: `{SIMILARITY_THRESHOLD}`\n"
                            f"- Konteks multi-turn: {MAX_TURNS} giliran terakhir\n"
                            "- Log sesi: `reports/app_logs.jsonl`"
                        )
        turns = gr.State([])
        io = dict(inputs=[msg, chatbot, turns], outputs=[chatbot, msg, turns, sources, tools, statusbar])
        ev1 = msg.submit(respond, api_name="chat", **io)
        ev2 = send.click(respond, **io)

        def pick_example(evt: gr.SelectData):
            """Klik kartu contoh: isi kotak input dengan pertanyaan lengkap lalu kirim otomatis."""
            val = evt.value
            return (val.get("text") or val.get("display_text") or "") if isinstance(val, dict) else str(val)

        ev3 = chatbot.example_select(pick_example, None, msg).then(respond, api_name=False, **io)
        stop.click(on_stop, inputs=[chatbot], outputs=[chatbot, statusbar], cancels=[ev1, ev2, ev3])
        clear.click(lambda: ([], "", [], render_sources([], None), render_tools(engine.tools_info, {}, engine.session is not None),
                             render_bar({}, engine.session is not None)),
                    outputs=[chatbot, msg, turns, sources, tools, statusbar], cancels=[ev1, ev2, ev3])
        btn_trans.click(
            None, None, None, api_name=False,
            js="() => {const o = document.querySelector('#mainrow').classList.toggle('side-open');"
               "const b = document.querySelector('#btn-trans'); if (b) b.classList.toggle('on', o);}",
        )
        demo.load(on_load, outputs=[tools, statusbar])
    demo.queue(default_concurrency_limit=4)
    return demo


def warm_up() -> None:
    """Muat model embedding dan indeks sebelum aplikasi dibuka, agar pertanyaan pertama tidak lambat/timeout."""
    from rag_tool import search_sop_knowledge_base

    t0 = time.perf_counter()
    print("Memanaskan model embedding dan indeks pencarian (pertama kali bisa 10-60 detik)...", flush=True)
    try:
        status = json.loads(search_sop_knowledge_base("pemanasan sistem")).get("status")
        print(f"Pemanasan selesai dalam {time.perf_counter() - t0:.1f} dtk (status indeks: {status}).", flush=True)
    except Exception as exc:  # aplikasi tetap dibuka; kesalahan akan tampil saat pertanyaan dikirim
        print(f"Peringatan pemanasan: {type(exc).__name__}: {exc}", flush=True)


def main() -> None:
    warm_up()
    engine = VoucherWiseEngine()
    demo = build_app(engine)
    demo.launch(server_name="127.0.0.1", server_port=7860, theme=THEME, css=CSS, head=HEAD,
                favicon_path=str(ROOT / "assets" / "logo.svg") if (ROOT / "assets" / "logo.svg").exists() else None)


if __name__ == "__main__":
    main()