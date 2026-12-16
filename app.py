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
    '<div class="hero-chips"><span class="chip">📚 Dikutip dari SOP</span><span class="chip">🧠 Jejak penalaran ReAct</span>'
    '<span class="chip">🛠️ Alat MCP transparan</span><span class="chip">🔒 Sitasi terverifikasi</span></div></div>'
)

WELCOME_HTML = (
    '<div class="welcome">'
    '<div class="welcome-logo"></div>'
    '<h2>Halo! Mau hemat berapa hari ini?</h2>'
    '<p>Ceritakan belanja Anda. VoucherWise mencarikan kombinasi voucher yang paling hemat dan tetap sesuai aturan SOP.</p>'
    '<div class="wf">'
    '<div class="wf-item"><span>💸</span><b>Kombinasi terbaik</b><small>Solver CSP menghitung pilihan paling hemat</small></div>'
    '<div class="wf-item"><span>📖</span><b>Sesuai aturan</b><small>Dijawab dari SOP resmi, lengkap dengan sitasi</small></div>'
    '<div class="wf-item"><span>🔍</span><b>Transparan</b><small>Lihat jejak penalaran dan alat yang dipakai</small></div>'
    '</div><div class="try">Coba tanyakan:</div></div>'
)

EXAMPLE_CARDS = [
    {"display_text": "🛒 Kombinasi hemat: belanja Rp 400.000 via GOPAY", "text": EXAMPLES[0]},
    {"display_text": "✅ Validasi kode: PAYDAY_BIGSALE_20 + FLASH_SALE_50K", "text": EXAMPLES[1]},
    {"display_text": "📖 Aturan SOP: batas maksimum diskon platform", "text": EXAMPLES[2]},
    {"display_text": "🧮 Skenario lain: belanja Rp 250.000", "text": EXAMPLES[3]},
    {"display_text": "🚫 Uji di luar topik: harga saham Apple", "text": EXAMPLES[4]},
]

CSS = """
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
  display:flex;flex-wrap:wrap;gap:6px;align-items:center;width:fit-content;max-width:100%}
.empty {text-align:center;color:var(--mute);padding:34px 12px;border:2px dashed var(--line);border-radius:14px;margin-top:10px}
.empty .ic {font-size:34px;display:block;margin-bottom:6px}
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
.wf-item span {font-size:22px;display:block;margin-bottom:4px}
.wf-item b {display:block;font-size:13px;color:#0f766e}
.wf-item small {display:block;font-size:11.5px;line-height:1.4;color:#64748b;margin-top:2px}
.try {margin-top:14px;font-size:12px;font-weight:700;letter-spacing:.8px;text-transform:uppercase;color:#0d9488}

@media (max-width: 768px) {
  #chatbot {height:auto !important;min-height:60vh !important}
  #chatbot .bubble-wrap, #chatbot .placeholder-content {height:auto !important;overflow:visible !important}
  #chatbot .placeholder {padding:40px 8px 0 !important}
  .wf {grid-template-columns:1fr}
  .hero-top {align-items:flex-start}
  .hero {padding:16px 16px;border-radius:16px} .hero .brand-a, .hero .brand-b {font-size:28px} .hero-logo {width:58px !important;height:58px !important;border-radius:18px !important}
  .hero .sub {font-size:13px} .chip {font-size:11px;padding:2px 9px}
}
"""

# Logo layar sambutan dipasang lewat CSS (pembersih HTML Gradio membuang atribut viewBox pada SVG inline).
_LOGO_URI = "data:image/svg+xml;base64," + base64.b64encode(LOGO_SVG.encode("utf-8")).decode("ascii")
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
    table = "<table class='tools'><colgroup><col style='width:52%'><col style='width:27%'><col style='width:21%'></colgroup><tr><th>Alat</th><th>Status</th><th>Panggilan</th></tr>" + "".join(rows) + "</table>" if rows else ""
    return f"<div>{head}</div>{table}<div class='warn'>{_esc(note)}</div>" if note else f"<div>{head}</div>{table}"


def render_sources(contexts: List[Dict[str, Any]], check: Dict[str, Any] | None) -> str:
    if not contexts:
        return '<div class="empty"><span class="ic">📚</span><b>Belum ada dokumen yang dirujuk</b><br>Sumber SOP beserta skor kemiripan dan penanda sitasi akan tampil di sini setelah Anda bertanya.</div>'
    valid_tags = set()
    if check:
        valid_tags = {c.get("sitasi_konteks") for c in check["cited"] if c.get("valid")}
    cards = []
    for c in contexts:
        used = c.get("sitasi") in valid_tags
        mark = '<span class="badge b-ok">dikutip ✓</span>' if used else ('<span class="badge b-idle">diambil</span>' if check else "")
        cards.append(
            f'<details class="src-card"><summary><b>{_esc(c.get("sitasi"))}</b> · skor {c.get("skor_similarity")} {mark}</summary>'
            f'<div class="isi">{_esc(c.get("isi_kebijakan", ""))}</div></details>'
        )
    out = "".join(cards)
    if check and check["n_total"]:
        out = f'<div>Sitasi pada jawaban: <b>{check["n_valid"]}/{check["n_total"]}</b> cocok dengan dokumen yang diambil</div>' + out
        bad = [c["tag"] for c in check["cited"] if not c.get("valid")]
        if bad:
            out += '<div class="warn">⚠ Sitasi tidak ditemukan pada hasil retrieval: ' + ", ".join(_esc(b) for b in bad) + "</div>"
    return out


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
    return f'<div class="statusbar">🛠️ {head} {tail}</div>'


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
                m["metadata"] = {"title": "🧠 Jejak penalaran ReAct · dihentikan pengguna", "status": "done"}
                if str(m.get("content", "")).strip() in ("", "_Menunggu model…_"):
                    m["content"] = "_Proses dihentikan sebelum ada langkah yang selesai._"
                changed = True
                break
        if changed:
            chat.append({"role": "assistant", "content": "⏹️ Proses dihentikan. Silakan ajukan pertanyaan baru."})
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
                     "metadata": {"title": "🧠 Jejak penalaran ReAct", "status": "pending"}}
        chat.append(trace_msg)
        answer_msg: Dict[str, Any] | None = None
        answer = ""
        contexts: List[Dict[str, Any]] = []
        stats: Dict[str, Dict[str, Any]] = {}
        step_count = 0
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
                    trace_md.append(f"- **Action:** `{ev['name']}({_fmt_args(ev['args'])})` …")
                elif kind == "tool_end":
                    s = stats[ev["name"]]
                    s.update(calls=s["calls"] + 1, ms=ev["ms"], state="ok" if ev["ok"] else "err", status=ev["status"])
                    trace_md[-1] = f"- **Action:** `{ev['name']}({_fmt_args(ev['args'])})`"
                    trace_md.append(f"- **Observation** ({ev['status']}, {ev['ms']:.0f} ms):\n```json\n{_short(ev['observation'])}\n```")
                    for c in ev["observation"].get("contexts", []) or []:
                        if c.get("sitasi") not in {x.get("sitasi") for x in contexts}:
                            contexts.append(c)
                elif kind == "final":
                    check = ev["citation_check"]
                    if answer_msg is None:
                        answer_msg = {"role": "assistant", "content": ""}
                        chat.append(answer_msg)
                    answer_msg["content"] = ev["text"] or "_(model tidak memberikan teks jawaban)_"
                    trace_msg["metadata"] = {
                        "title": f"🧠 Jejak penalaran ReAct · {len(ev['steps'])} panggilan alat · {ev['total_ms'] / 1000:.1f} dtk",
                        "status": "done",
                    }
                    trace_msg["content"] = "\n\n".join(trace_md) or "_Tidak ada alat yang dipanggil: model menjawab/menolak langsung._"
                    turns = list(turns or []) + [ev["turn_contents"]] if ev["turn_contents"] else list(turns or [])
                    _log({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "query": message, "answer": ev["text"],
                          "steps": ev["steps"], "total_ms": ev["total_ms"],
                          "citations": {k: check[k] for k in ("n_total", "n_valid")}, "model": engine.model})
                    yield chat, "", turns, render_sources(contexts, check), render_tools(engine.tools_info, stats, engine.session is not None), render_bar(stats, engine.session is not None)
                    return
                elif kind == "error":
                    raise RuntimeError(ev["message"])
                trace_msg["content"] = "\n\n".join(trace_md) or "_Menunggu model…_"
                yield chat, "", turns, render_sources(contexts, None), render_tools(engine.tools_info, stats, engine.session is not None), render_bar(stats, engine.session is not None)
        except Exception as exc:
            try:
                ERR_PATH.parent.mkdir(parents=True, exist_ok=True)
                with open(ERR_PATH, "a", encoding="utf-8") as f:
                    f.write(f"{time.strftime('%F %T')} {message!r}\n{traceback.format_exc()}\n")
            except Exception:
                pass
            trace_msg["metadata"] = {"title": "🧠 Jejak penalaran ReAct · terhenti", "status": "done"}
            trace_msg["content"] = "\n\n".join(trace_md) or "_Tidak ada langkah yang selesai._"
            chat.append({"role": "assistant", "content": f"⚠️ Maaf, permintaan belum dapat diselesaikan.\n\n{exc}\n\nSilakan coba lagi atau persingkat pertanyaan."})
            yield chat, "", turns, render_sources(contexts, None), render_tools(engine.tools_info, stats, engine.session is not None), render_bar(stats, engine.session is not None)

    with gr.Blocks(title="VoucherWise · BelanjaHemat", fill_height=False) as demo:
        gr.HTML(LOGO_HERO)
        with gr.Row():
            with gr.Column(scale=3):
                chatbot = gr.Chatbot(
                    label="Percakapan", height="62vh", autoscroll=True, render_markdown=True, elem_id="chatbot",
                    placeholder=WELCOME_HTML,
                    examples=EXAMPLE_CARDS,
                )
                statusbar = gr.HTML('<div class="statusbar">🛠️ <span class="badge b-idle">Menghubungkan ke server alat…</span></div>')
                with gr.Group(elem_id="inputbar"):
                    msg = gr.Textbox(placeholder="Tanyakan voucher, aturan SOP, atau minta kombinasi hemat…", show_label=False, lines=1, max_lines=4, container=False)
                    with gr.Row():
                        send = gr.Button("Kirim ➤", variant="primary", elem_id="btn-send")
                        stop = gr.Button("⏹ Hentikan", elem_id="btn-stop")
                        clear = gr.Button("＋ Percakapan baru", elem_id="btn-new")
                gr.HTML('<div class="fineprint">Jawaban dibuat oleh AI dari SOP BelanjaHemat. Periksa kembali sebelum memutuskan.</div>')
            with gr.Column(scale=2, elem_id="side"):
                gr.HTML('<div class="side-head"><b>🔎 Transparansi AI</b><span>Lihat dari mana jawaban berasal dan alat apa yang dipakai</span></div>')
                with gr.Tabs():
                    with gr.Tab("📚 Sumber rujukan"):
                        sources = gr.HTML(render_sources([], None))
                    with gr.Tab("🛠️ Status alat MCP"):
                        tools = gr.HTML("<i>Menghubungkan ke server alat…</i>")
                    with gr.Tab("ℹ️ Info"):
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
    demo.launch(server_name="127.0.0.1", server_port=7860, theme=gr.themes.Soft(primary_hue="teal"), css=CSS,
                favicon_path=str(ROOT / "assets" / "logo.svg") if (ROOT / "assets" / "logo.svg").exists() else None)


if __name__ == "__main__":
    main()