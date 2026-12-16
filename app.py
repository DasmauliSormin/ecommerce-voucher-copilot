"""VoucherWise – dashboard web interaktif (Milestone 5).

Jalankan:  uv run python app.py   lalu buka http://127.0.0.1:7860
"""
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

CSS = """
.gradio-container {max-width: 1280px !important}
#judul h1 {margin-bottom: 0}
.badge {display:inline-block;padding:1px 8px;border-radius:10px;font-size:12px;font-weight:600}
.b-ok {background:#d1fae5;color:#065f46} .b-err {background:#fee2e2;color:#991b1b}
.b-run {background:#fef3c7;color:#92400e} .b-idle {background:#e5e7eb;color:#374151}
.src-card {border:1px solid #d1d5db;border-radius:8px;padding:6px 10px;margin:6px 0}
.src-card summary {cursor:pointer;font-size:13px}
.src-card .isi {font-size:13px;margin-top:6px;white-space:pre-wrap}
.warn {color:#991b1b;font-size:13px}
.statusbar {padding:4px 2px;font-size:13px}
table.tools {width:100%;table-layout:fixed;font-size:13px;border-collapse:collapse}
table.tools td, table.tools th {word-break:break-word}
table.tools td, table.tools th {padding:4px 6px;border-bottom:1px solid #e5e7eb;text-align:left}
"""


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
            extra = "–"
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
        return "<i>Belum ada dokumen yang dirujuk pada giliran ini.</i>"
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
    tail = " ".join(parts) if parts else '<span style="color:#6b7280;font-size:12px">Belum ada alat dipakai pada giliran ini</span>'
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
        gr.Markdown(
            "# 🎟️ VoucherWise\nCopilot optimasi voucher **BelanjaHemat** — jawaban berdasarkan SOP resmi dan solver CSP. "
            "Rekomendasi bersifat saran; keputusan akhir tetap pada Anda.",
            elem_id="judul",
        )
        with gr.Row():
            with gr.Column(scale=3):
                chatbot = gr.Chatbot(
                    label="Percakapan", height="66vh", autoscroll=True, render_markdown=True,
                    placeholder=("### 👋 Selamat datang di VoucherWise\n"
                                 "Tanyakan **aturan voucher (SOP)**, minta **kombinasi voucher paling hemat**, atau "
                                 "**validasi kode voucher**. Setiap jawaban menampilkan jejak penalaran, sumber rujukan, "
                                 "dan status alat. Coba salah satu contoh di bawah."),
                )
                statusbar = gr.HTML('<div class="statusbar">🛠️ <span class="badge b-idle">Menghubungkan ke server alat…</span></div>')
                msg = gr.Textbox(placeholder="Tanyakan voucher, aturan SOP, atau minta kombinasi hemat…", show_label=False, lines=1, max_lines=4)
                with gr.Row():
                    send = gr.Button("Kirim", variant="primary")
                    stop = gr.Button("Hentikan")
                    clear = gr.Button("Percakapan baru")
                gr.Examples(examples=EXAMPLES, inputs=msg, label="Contoh pertanyaan")
            with gr.Column(scale=2):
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
        stop.click(on_stop, inputs=[chatbot], outputs=[chatbot, statusbar], cancels=[ev1, ev2])
        clear.click(lambda: ([], "", [], render_sources([], None), render_tools(engine.tools_info, {}, engine.session is not None),
                             render_bar({}, engine.session is not None)),
                    outputs=[chatbot, msg, turns, sources, tools, statusbar], cancels=[ev1, ev2])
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
    demo.launch(server_name="127.0.0.1", server_port=7860, theme=gr.themes.Soft(primary_hue="teal"), css=CSS)


if __name__ == "__main__":
    main()
