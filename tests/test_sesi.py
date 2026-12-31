"""Uji isolasi sesi: percakapan baru tidak boleh membawa isi percakapan lain."""
import asyncio

from test_app_engine import collect, make_engine, txt


def test_sesi_terpisah_tidak_saling_bocor(monkeypatch):
    scripts = [[[txt("Jawaban A.")]], [[txt("Jawaban B.")]]]
    eng = make_engine(scripts, monkeypatch)

    async def run():
        try:
            await collect(eng, "RAHASIA_SESI_A")
            await collect(eng, "pertanyaan sesi B")  # tanpa riwayat = sesi baru
        finally:
            await eng.close()

    asyncio.run(run())
    seen_b = eng.client.aio.models.seen[1]
    assert len(seen_b) == 1
    assert "RAHASIA_SESI_A" not in str(seen_b)
    assert "Jawaban A." not in str(seen_b)