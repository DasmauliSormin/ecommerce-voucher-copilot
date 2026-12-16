"""Uji mesin agen M5: Gemini dipalsukan (skrip), server MCP dan solver ASLI via stdio."""
import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from google.genai import types

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

import agent_session  # noqa: E402
from agent_session import VoucherWiseEngine  # noqa: E402
from citations import extract_citations, verify_citations  # noqa: E402

CTX = {
    "sitasi": "[SOP_01_Syarat_Voucher_Platform.txt | BAB III: ATURAN PENUMPUKAN]",
    "sumber_dokumen": "SOP_01_Syarat_Voucher_Platform.txt",
    "bagian": "BAB III: ATURAN PENUMPUKAN",
    "skor_similarity": 0.61,
    "isi_kebijakan": "Voucher Diskon Platform bersifat mutually exclusive...",
}


def fc(name, **args):
    return types.Part(function_call=types.FunctionCall(name=name, args=args))


def txt(s):
    return types.Part(text=s)


class FakeModels:
    def __init__(self, scripts):
        self.scripts, self.seen = list(scripts), []

    async def generate_content_stream(self, model, contents, config):
        self.seen.append(list(contents))
        chunks = self.scripts.pop(0)

        async def gen():
            for parts in chunks:
                yield types.GenerateContentResponse(
                    candidates=[types.Candidate(content=types.Content(role="model", parts=parts))]
                )

        return gen()


def make_engine(scripts, monkeypatch):
    eng = VoucherWiseEngine(tool_timeout=30)
    eng.client = SimpleNamespace(aio=SimpleNamespace(models=FakeModels(scripts)))
    monkeypatch.setattr(agent_session, "search_sop_knowledge_base",
                        lambda q, k=3: json.dumps({"status": "GROUNDED_CONTEXT_FOUND", "contexts": [CTX]}))
    return eng


async def collect(eng, q, history=None):
    return [e async for e in eng.stream(q, history)]


def test_citation_validator():
    ans = f"Aturannya begini {CTX['sitasi']} dan juga [SOP_99_Palsu.txt | Pasal 9]."
    r = verify_citations(ans, [CTX])
    assert r["n_total"] == 2 and r["n_valid"] == 1
    assert len(extract_citations("tanpa sitasi")) == 0
    assert verify_citations("x", [CTX])["tidak_dikutip"] == [CTX["sitasi"]]


def test_react_stream_rag_and_real_mcp(monkeypatch):
    scripts = [
        [[txt("Saya cek aturan dan hitung kombinasi. ")], [fc("search_sop_knowledge_base", query="stacking"),
                                                           fc("optimasi_kombinasi_voucher", subtotal_belanja=400000, metode_pembayaran="ALL")]],
        [[txt("Hemat dengan ")], [txt(f"kombinasi terpilih {CTX['sitasi']}.")]],
    ]
    eng = make_engine(scripts, monkeypatch)

    async def run():
        try:
            return await collect(eng, "Belanja 400rb voucher apa?")
        finally:
            await eng.close()

    ev = asyncio.run(run())
    kinds = [e["type"] for e in ev]
    assert kinds.count("token") == 3 and "step" in kinds and kinds[-1] == "final"
    ends = {e["name"]: e for e in ev if e["type"] == "tool_end"}
    assert ends["optimasi_kombinasi_voucher"]["ok"] and ends["optimasi_kombinasi_voucher"]["observation"]["total_penghematan_rp"] > 0
    assert ends["search_sop_knowledge_base"]["status"] == "GROUNDED_CONTEXT_FOUND"
    final = ev[-1]
    assert final["citation_check"]["n_valid"] == 1 and final["citation_check"]["all_valid"]
    assert len(final["turn_contents"]) == 4  # user, model(call), user(resp), model(final)


def test_self_correction_and_repeat_guard(monkeypatch):
    scripts = [
        [[fc("optimasi_kombinasi_voucher", subtotal_belanja=-50000)]],
        [[fc("optimasi_kombinasi_voucher", subtotal_belanja=-50000)]],  # identik -> diblokir
        [[fc("optimasi_kombinasi_voucher", subtotal_belanja=250000)]],
        [[txt("Subtotal diperbaiki ke 250000.")]],
    ]
    eng = make_engine(scripts, monkeypatch)

    async def run():
        try:
            return await collect(eng, "optimalkan -50000 lalu 250000")
        finally:
            await eng.close()

    ev = asyncio.run(run())
    ends = [e for e in ev if e["type"] == "tool_end"]
    assert [e["ok"] for e in ends] == [False, False, True]
    assert ends[0]["observation"]["error_type"] == "VALIDATION_ERROR"
    assert ends[1]["observation"]["error_type"] == "REPEATED_CALL"
    assert ev[-1]["type"] == "final"


def test_multi_turn_history_and_unknown_tool(monkeypatch):
    scripts = [[[txt("Jawaban pertama.")]], [[fc("alat_tidak_ada", x=1)]], [[txt("Jawaban kedua.")]]]
    eng = make_engine(scripts, monkeypatch)

    async def run():
        try:
            e1 = await collect(eng, "pertanyaan 1")
            e2 = await collect(eng, "pertanyaan 2", e1[-1]["turn_contents"])
            return e1, e2
        finally:
            await eng.close()

    e1, e2 = asyncio.run(run())
    assert len(eng.client.aio.models.seen[1]) == 3  # 2 konten riwayat + pertanyaan baru
    unknown = [e for e in e2 if e["type"] == "tool_end"][0]
    assert not unknown["ok"] and unknown["observation"]["error_type"] == "UNKNOWN_TOOL"


def test_model_error_becomes_event(monkeypatch):
    eng = VoucherWiseEngine()

    class Boom:
        async def generate_content_stream(self, **kw):
            raise RuntimeError("401 API key invalid")

    eng.client = SimpleNamespace(aio=SimpleNamespace(models=Boom()))

    async def run():
        try:
            return await collect(eng, "halo")
        finally:
            await eng.close()

    ev = asyncio.run(run())
    assert ev[-1]["type"] == "error" and "Kunci API Gemini tidak valid" in ev[-1]["message"]


def test_transient_server_error_is_retried(monkeypatch):
    """Gangguan sementara dari server Gemini (5xx) dicoba ulang otomatis dan tidak menggagalkan giliran."""
    import agent_session

    calls = {"n": 0}

    class ServerError(Exception):
        pass

    class Flaky:
        async def generate_content_stream(self, **kw):
            calls["n"] += 1
            if calls["n"] == 1:
                raise ServerError("500 INTERNAL")

            async def gen():
                yield SimpleNamespace(candidates=[SimpleNamespace(content=SimpleNamespace(
                    parts=[SimpleNamespace(text="Halo", thought=False, function_call=None)]))])
            return gen()

    async def fast_sleep(_):
        return None

    monkeypatch.setattr(agent_session.asyncio, "sleep", fast_sleep)
    eng = VoucherWiseEngine()
    eng.client = SimpleNamespace(aio=SimpleNamespace(models=Flaky()))

    async def run():
        try:
            return await collect(eng, "halo")
        finally:
            await eng.close()

    ev = asyncio.run(run())
    assert calls["n"] >= 2 and ev[-1]["type"] == "final"
