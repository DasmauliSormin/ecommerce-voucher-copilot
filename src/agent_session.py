"""Mesin agen untuk antarmuka web (Milestone 5).

Perbedaan dengan agent_core.VoucherWiseReActAgent (Milestone 4):
  * respons model dialirkan per token (streaming);
  * satu sesi MCP dipakai ulang (tidak spawn proses per pertanyaan) dan dipulihkan otomatis;
  * riwayat percakapan dapat dibawa antar giliran (multi-turn);
  * ada batas waktu per alat, deteksi pemanggilan identik berulang, dan validasi sitasi.
Hasil dipancarkan sebagai event dict agar UI bebas menampilkannya.
"""
import asyncio
import json
import os
import sys
import time
import traceback
from contextlib import suppress
from pathlib import Path
from typing import Any, AsyncIterator, Dict, List, Optional

from dotenv import load_dotenv
from google import genai
from google.genai import types
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agent_core import SYSTEM_INSTRUCTION, _clean_schema, wrap_user_input  # noqa: E402
from citations import verify_citations  # noqa: E402
from rag_tool import SIMILARITY_THRESHOLD, search_sop_knowledge_base  # noqa: E402

load_dotenv(PROJECT_ROOT / ".env")

DEFAULT_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
RAG_TOOL = "search_sop_knowledge_base"
FAILED = {"error", "ERROR"}


def _err(message: str, error_type: str = "TOOL_ERROR") -> str:
    return json.dumps({"status": "error", "error_type": error_type, "message": message}, ensure_ascii=False)


def _is_transient(exc: Exception) -> bool:
    s = str(exc).lower()
    return (type(exc).__name__ == "ServerError" or any(k in s for k in (
        "429", "500", "502", "503", "504", "internal", "unavailable", "overloaded", "resource_exhausted", "timeout")))


class VoucherWiseEngine:
    def __init__(self, model: Optional[str] = None, max_steps: int = 6, tool_timeout: float = 45.0):
        self.model = model or DEFAULT_MODEL
        self.max_steps = max_steps
        self.tool_timeout = tool_timeout
        self.client: Optional[genai.Client] = None
        self.session: Optional[ClientSession] = None
        self.tools_info: List[Dict[str, str]] = []
        self._task: Optional[asyncio.Task] = None
        self._ready = asyncio.Event()
        self._stop = asyncio.Event()
        self._lock = asyncio.Lock()
        self._decls: List[types.FunctionDeclaration] = []
        self._mcp_names: set = set()
        self.last_error: str = ""

    # ---------- siklus hidup sesi MCP ----------
    async def _runner(self) -> None:
        params = StdioServerParameters(
            command=sys.executable, args=[str(SRC_DIR / "mcp_server.py")], env=os.environ.copy(),
            cwd=str(PROJECT_ROOT),  # eksplisit: tidak mewarisi folder kerja yang mungkin sudah dihapus/terkunci (Windows)
        )
        # Log stderr server MCP ke berkas (bukan ke konsol): lebih bersih dan aman di Windows/pytest.
        log_path = PROJECT_ROOT / "reports" / "mcp_server_stderr.log"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        errlog = open(log_path, "a", encoding="utf-8")
        try:
            async with stdio_client(params, errlog=errlog) as (r, w):
                async with ClientSession(r, w) as sess:
                    await sess.initialize()
                    listed = await sess.list_tools()
                    self._build_declarations(listed.tools)
                    self.session = sess
                    self.last_error = ""
                    self._ready.set()
                    await self._stop.wait()
        except Exception as exc:  # proses server mati / gagal start
            self.last_error = f"{type(exc).__name__}: {exc}"
            with suppress(Exception):
                errlog.write("\n[AGENT_SESSION] Gagal memulai/menjalankan server MCP:\n" + traceback.format_exc() + "\n")
                errlog.flush()
        finally:
            self.session = None
            self._ready.clear()
            with suppress(Exception):
                errlog.close()

    def _build_declarations(self, mcp_tools) -> None:
        decls = [
            types.FunctionDeclaration(
                name=RAG_TOOL,
                description=(
                    "Mencari kebijakan resmi dan SOP voucher BelanjaHemat dari basis pengetahuan ChromaDB. "
                    "Gunakan untuk aturan bisnis dan syarat."
                ),
                parameters=types.Schema(
                    type=types.Type.OBJECT,
                    properties={
                        "query": types.Schema(type=types.Type.STRING, description="Kueri kebijakan yang dicari"),
                        "top_k": types.Schema(type=types.Type.INTEGER, description="Jumlah potongan teratas (default 3)"),
                    },
                    required=["query"],
                ),
            )
        ]
        info = [{"name": RAG_TOOL, "description": "RAG: pencarian dokumen SOP (ChromaDB)", "sumber": "lokal"}]
        names = set()
        for t in mcp_tools:
            names.add(t.name)
            schema = getattr(t, "inputSchema", None) or getattr(t, "input_schema", None) or {}
            decls.append(
                types.FunctionDeclaration(
                    name=t.name, description=t.description or t.name, parameters=_clean_schema(schema)
                )
            )
            info.append({"name": t.name, "description": (t.description or "").split(".")[0][:90], "sumber": "MCP"})
        self._decls, self._mcp_names, self.tools_info = decls, names, info

    async def ensure_started(self) -> bool:
        async with self._lock:
            if self.session is not None:
                return True
            if self._task is not None and not self._task.done():
                self._stop.set()
                with suppress(Exception):
                    await asyncio.wait_for(self._task, 5)
            self._stop = asyncio.Event()
            self._ready = asyncio.Event()
            self._task = asyncio.create_task(self._runner())
            ready = asyncio.create_task(self._ready.wait())
            await asyncio.wait({ready, self._task}, timeout=40, return_when=asyncio.FIRST_COMPLETED)
            ready.cancel()
            return self.session is not None

    async def close(self) -> None:
        self._stop.set()
        if self._task:
            with suppress(Exception):
                await asyncio.wait_for(self._task, 5)

    def _get_client(self) -> genai.Client:
        if self.client is None:
            key = os.getenv("GEMINI_API_KEY")
            if not key:
                raise EnvironmentError("GEMINI_API_KEY belum diatur. Isi pada berkas .env (lihat .env.example).")
            self.client = genai.Client(api_key=key)
        return self.client

    # ---------- eksekusi alat ----------
    async def _call_tool(self, name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        t0 = time.perf_counter()
        raw: str
        try:
            if name == RAG_TOOL:
                raw = await asyncio.wait_for(
                    asyncio.to_thread(
                        search_sop_knowledge_base, str(args.get("query", "")), int(args.get("top_k", 3) or 3)
                    ),
                    self.tool_timeout,
                )
            elif name in self._mcp_names:
                raw = await self._call_mcp(name, args)
            else:
                raw = _err(f"Alat '{name}' tidak dikenal.", "UNKNOWN_TOOL")
        except asyncio.TimeoutError:
            raw = _err(f"Alat '{name}' melebihi batas waktu {self.tool_timeout:.0f} detik.", "TIMEOUT")
        except Exception as exc:
            raw = _err(f"{type(exc).__name__}: {exc}")
        try:
            obs = json.loads(raw)
        except Exception:
            obs = {"status": "error", "message": "Keluaran alat bukan JSON.", "raw": str(raw)[:300]}
        status = str(obs.get("status", "ok"))
        return {
            "raw": raw,
            "obs": obs,
            "status": status,
            "ok": status not in FAILED,
            "ms": round((time.perf_counter() - t0) * 1000, 1),
        }

    async def _call_mcp(self, name: str, args: Dict[str, Any]) -> str:
        for attempt in (1, 2):
            if self.session is None and not await self.ensure_started():
                return _err("Server alat MCP tidak dapat dihubungi. " + self.last_error, "MCP_DOWN")
            try:
                res = await asyncio.wait_for(self.session.call_tool(name, args), self.tool_timeout)
                if res.content:
                    return res.content[0].text
                return _err("Respons MCP kosong.", "EMPTY_RESPONSE")
            except asyncio.TimeoutError:
                raise
            except Exception:
                if attempt == 2:
                    raise
                self.session = None  # paksa sambung ulang sekali
        return _err("Gagal memanggil alat MCP.")

    # ---------- panggilan model ----------
    async def _open_stream(self, contents, config):
        client = self._get_client()
        for attempt in range(3):
            try:
                return await client.aio.models.generate_content_stream(
                    model=self.model, contents=contents, config=config
                )
            except Exception as exc:
                if attempt < 2 and _is_transient(exc):
                    await asyncio.sleep(1.5 * (attempt + 1))
                    continue
                raise

    # ---------- loop ReAct dengan streaming ----------
    async def stream(self, user_query: str, history: Optional[List[types.Content]] = None) -> AsyncIterator[Dict[str, Any]]:
        t_start = time.perf_counter()
        if not await self.ensure_started():
            yield {"type": "error", "message": "Server alat MCP gagal dijalankan. " + self.last_error}
            return

        config = types.GenerateContentConfig(
            system_instruction=SYSTEM_INSTRUCTION,
            tools=[types.Tool(function_declarations=self._decls)],
            temperature=0.1,
        )
        new_contents: List[types.Content] = [types.Content(role="user", parts=[types.Part.from_text(text=wrap_user_input(user_query))])]
        contexts: List[Dict[str, Any]] = []
        seen_calls: set = set()
        steps_log: List[Dict[str, Any]] = []

        for step in range(1, self.max_steps + 1):
            contents = list(history or []) + new_contents
            parts: List[types.Part] = []
            text_buf = ""
            for attempt in range(3):
                parts = []
                text_buf = ""
                try:
                    stream = await self._open_stream(contents, config)
                    async for chunk in stream:
                        cand = chunk.candidates[0] if chunk.candidates else None
                        if not cand or not cand.content or not cand.content.parts:
                            continue
                        for part in cand.content.parts:
                            parts.append(part)
                            if part.text and not getattr(part, "thought", False):
                                text_buf += part.text
                                yield {"type": "token", "text": part.text}
                except Exception as exc:
                    if attempt < 2 and not text_buf and _is_transient(exc):
                        await asyncio.sleep(2.0 * (attempt + 1))  # server Gemini sibuk: coba lagi otomatis
                        continue
                    es = str(exc)
                    detail = f"({type(exc).__name__})"
                    if "429" in es or "RESOURCE_EXHAUSTED" in es:
                        msg = ("Kuota API Gemini sedang habis atau terlalu banyak permintaan (429). "
                               "Tunggu beberapa saat lalu coba lagi, atau gunakan kunci API lain. " + detail)
                    elif ("API key" in es or "API_KEY" in es or "PERMISSION_DENIED" in es
                          or "UNAUTHENTICATED" in es or "401" in es or "403" in es):
                        msg = ("Kunci API Gemini tidak valid atau tidak punya izin. Periksa nilai GEMINI_API_KEY "
                               "pada berkas .env, lalu jalankan ulang aplikasi. " + detail)
                    else:
                        msg = f"Model tidak dapat dihubungi saat ini. Silakan coba lagi sebentar lagi. {detail}"
                    yield {"type": "error", "message": msg}
                    return
                break

            if not parts:
                yield {"type": "error", "message": "Model tidak memberikan respons (kemungkinan diblokir atau kosong)."}
                return

            new_contents.append(types.Content(role="model", parts=parts))
            calls = [p.function_call for p in parts if getattr(p, "function_call", None)]

            if not calls:
                answer = text_buf.strip()
                check = verify_citations(answer, contexts)
                yield {
                    "type": "final",
                    "text": answer,
                    "steps": steps_log,
                    "citation_check": check,
                    "contexts": contexts,
                    "turn_contents": new_contents,
                    "total_ms": round((time.perf_counter() - t_start) * 1000),
                }
                return

            yield {"type": "step", "step": step, "thought": text_buf.strip(), "calls": [{"name": c.name, "args": dict(c.args or {})} for c in calls]}
            response_parts = []
            for fc in calls:
                args = dict(fc.args or {})
                sig = (fc.name, json.dumps(args, sort_keys=True, default=str))
                yield {"type": "tool_start", "step": step, "name": fc.name, "args": args}
                if sig in seen_calls:
                    res = {
                        "raw": _err("Pemanggilan identik berulang dihentikan. Gunakan hasil sebelumnya.", "REPEATED_CALL"),
                        "status": "error", "ok": False, "ms": 0.0,
                    }
                    res["obs"] = json.loads(res["raw"])
                else:
                    seen_calls.add(sig)
                    res = await self._call_tool(fc.name, args)
                if fc.name == RAG_TOOL:
                    for c in res["obs"].get("contexts", []) or []:
                        if c.get("sitasi") not in {x.get("sitasi") for x in contexts}:
                            contexts.append(c)
                steps_log.append({"step": step, "tool": fc.name, "args": args, "status": res["status"], "ms": res["ms"]})
                yield {"type": "tool_end", "step": step, "name": fc.name, "args": args, "status": res["status"],
                       "ok": res["ok"], "ms": res["ms"], "observation": res["obs"]}
                response_parts.append(types.Part.from_function_response(name=fc.name, response={"result": res["raw"]}))
            new_contents.append(types.Content(role="user", parts=response_parts))

        yield {
            "type": "final",
            "text": "Batas langkah penalaran tercapai sebelum jawaban akhir selesai. Coba persempit pertanyaan.",
            "steps": steps_log, "citation_check": verify_citations("", contexts), "contexts": contexts,
            "turn_contents": [], "total_ms": round((time.perf_counter() - t_start) * 1000), "max_steps": True,
        }
