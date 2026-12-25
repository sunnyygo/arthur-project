"""Ringkasan trace untuk pengguna: teks + gambar SVG, tanpa JSON.

Dipakai tombol "Unduh Confidence Trace" di server live. Pengguna menerima
berkas yang bisa langsung dibaca/ditempel ke laporan, bukan JSON mentah.
"""
from __future__ import annotations

import re
from xml.sax.saxutils import escape

from app.reporting import STAGE_NAMES

# Teks aksi (bukan pengulangan label): supaya "perlu dicek · perlu dicek" tak terjadi.
ALERT_TEXT = {
    "OK": "tidak perlu tindakan",
    "PERLU DICEK": "verifikasi ulang sumbernya",
    "PRIORITAS DICEK": "wajib diverifikasi sebelum dipakai",
}
ALERT_WARNA = {"OK": "#15803d", "PERLU DICEK": "#b45309", "PRIORITAS DICEK": "#b91c1c"}
# Skor mentah TIDAK ditampilkan: pengguna hanya perlu tahu artinya.
CONFIDENCE_TEXT = {
    "tinggi": ("cukup yakin", "#15803d"),
    "sedang": ("perlu dicek", "#b45309"),
    "rendah": ("kurang yakin", "#b91c1c"),
    "tidak diketahui": ("tidak diketahui", "#64748b"),
}


def _angka(nilai) -> float | None:
    try:
        return round(float(nilai), 4)
    except (TypeError, ValueError):
        return None


def _tingkat(score) -> str:
    if score is None:
        return "tidak diketahui"
    if score >= 0.75:
        return "tinggi"
    if score >= 0.50:
        return "sedang"
    return "rendah"


def _sumber_langkah(step: dict) -> list[dict]:
    """Ambil judul/url sumber dari keluaran tahap pencarian (bila berbentuk JSON)."""
    text = step.get("output") or ""
    if not isinstance(text, str):
        return []
    blok = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    raw = (blok.group(1) if blok else text).strip()
    if not (raw.startswith("[") or raw.startswith("{")):
        return []
    import json

    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        return []
    if isinstance(data, dict):
        data = [data]
    if not isinstance(data, list):
        return []
    hasil = []
    for item in data:
        if not isinstance(item, dict):
            continue
        judul = item.get("title") or item.get("Title")
        if not judul:
            continue
        penulis = item.get("authors") or item.get("Authors") or ""
        if isinstance(penulis, list):
            penulis = ", ".join(str(a) for a in penulis)
        hasil.append({"judul": str(judul), "url": str(item.get("url") or item.get("URL") or ""),
                      "penulis": str(penulis), "tahun": str(item.get("year") or item.get("Year") or "")})
    return hasil


def ringkas_trace(trace: dict, publik: bool = False) -> dict:
    """Ubah trace mentah jadi ringkasan yang aman dibaca pengguna.

    Idempoten: ringkasan yang sudah jadi dikembalikan apa adanya. Diperlukan
    karena endpoint unduh menerima trace penuh (/penelitian) maupun ringkasan
    yang sudah aman (/ halaman pengguna).
    """
    if isinstance(trace.get("tahap"), list) and "keyakinan_akhir" in trace:
        return trace

    steps = trace.get("steps") or []
    tahap = []
    for step in steps:
        ukuran = step.get("measurements") or {}
        gabungan = ukuran.get("vc_sc") or {}
        score = _angka(gabungan.get("score"))
        if score is None:
            score = _angka(step.get("score"))
        alert = str(gabungan.get("alert") or step.get("alert") or "")
        tingkat = _tingkat(score)
        tahap.append({
            "nama": STAGE_NAMES.get(step.get("stage"), str(step.get("stage") or "")),
            "keyakinan": tingkat,
            "label": CONFIDENCE_TEXT[tingkat][0],
            "status": ALERT_TEXT.get(alert, alert or "-"),
        })

    akhir = next((t for t in reversed(tahap) if t["nama"] == STAGE_NAMES["penyimpulan"]), None)
    akhir = akhir or (tahap[-1] if tahap else None)
    if akhir is None:
        akhir = {"keyakinan": "tidak diketahui", "label": "tidak diketahui"}

    sumber = []
    for step in steps:
        if step.get("stage") == "pencarian":
            sumber = _sumber_langkah(step)
            break

    return {
        "pertanyaan": str(trace.get("question") or trace.get("scenario") or "").strip(),
        # `model` hanya untuk peneliti; halaman pengguna tidak menampilkan nama model.
        "model": "" if publik else str(trace.get("model") or ""),
        "durasi_detik": _angka(trace.get("duration_s")),
        "keyakinan_akhir": akhir["label"] if akhir else "tidak diketahui",
        "tingkat_akhir": akhir["keyakinan"] if akhir else "tidak diketahui",
        "tahap": tahap,
        "sumber": sumber,
    }


def teks_trace(trace: dict) -> str:
    """Versi teks polos (untuk .txt / salin-tempel ke laporan)."""
    r = ringkas_trace(trace)
    baris = [
        "CONFIDENCE TRACE — RINGKASAN",
        "=" * 46,
        "",
        f"Pertanyaan : {r['pertanyaan'] or '(kosong)'}",
    ]
    # Baris model hanya muncul bila memang dicatat (halaman pengguna menyembunyikannya).
    if r["model"]:
        baris.append(f"Model      : {r['model']}")
    if r["durasi_detik"] is not None:
        baris.append(f"Durasi     : {r['durasi_detik']:.1f} detik")
    baris += ["", f"Keyakinan akhir: {r['keyakinan_akhir'].upper()}", "", "RINCIAN PER TAHAP"]

    for i, t in enumerate(r["tahap"], start=1):
        baris.append(f"  {i}. {t['nama']}")
        baris.append(f"     keyakinan : {t['label']}")
        baris.append(f"     status    : {t['status']}")

    baris += ["", f"SUMBER DIPAKAI ({len(r['sumber'])})"]
    if not r["sumber"]:
        baris.append("  (tidak ada sumber terbaca dari tahap pencarian)")
    for i, s in enumerate(r["sumber"], start=1):
        kepala = " — ".join(x for x in (s["penulis"], s["tahun"]) if x)
        baris.append(f"  {i}. {s['judul']}")
        if kepala:
            baris.append(f"     {kepala}")
        if s["url"]:
            baris.append(f"     {s['url']}")

    baris += [
        "",
        "CATATAN",
        "  Keyakinan diukur dari kecocokan jawaban model dengan sumber, bukan jaminan",
        "  kebenaran. Verifikasi klaim penting sebelum dijadikan rujukan.",
    ]
    return "\n".join(baris) + "\n"


def _potong(teks: str, maks: int) -> str:
    teks = " ".join(str(teks).split())
    return teks if len(teks) <= maks else teks[: maks - 1].rstrip() + "…"


def _bungkus(teks: str, maks: int) -> list[str]:
    """Pecah teks jadi beberapa baris (maks karakter per baris) tanpa memotong kata."""
    kata = " ".join(str(teks or "").split()).split(" ")
    baris, kini = [], ""
    for k in kata:
        if not k:
            continue
        if kini and len(kini) + 1 + len(k) > maks:
            baris.append(kini)
            kini = k
        else:
            kini = f"{kini} {k}".strip()
    if kini:
        baris.append(kini)
    return baris or [""]


def gambar_trace(trace: dict, width: int = 760) -> str:
    """Kartu ringkasan sebagai SVG — bisa dibuka di peramban lalu disimpan jadi PNG."""
    r = ringkas_trace(trace)
    tinggi_baris = 30
    y = 96
    blok = []

    for i, t in enumerate(r["tahap"], start=1):
        teks, warna = CONFIDENCE_TEXT[t["keyakinan"]]
        blok.append(f'<circle cx="34" cy="{y - 4}" r="4" fill="{warna}"/>')
        blok.append(f'<text x="52" y="{y}" font-size="13" fill="#0f172a">'
                    f'{escape(t["nama"])}</text>')
        blok.append(f'<text x="{width - 34}" y="{y}" font-size="12" fill="{warna}" '
                    f'text-anchor="end">{escape(teks)} · {escape(t["status"])}</text>')
        blok.append(f'<line x1="30" y1="{y + 11}" x2="{width - 30}" y2="{y + 11}" '
                    f'stroke="#e2e8f0"/>')
        y += tinggi_baris

    y += 18
    blok.append(f'<text x="30" y="{y}" font-size="12" font-weight="600" fill="#334155">'
                f'SUMBER DIPAKAI ({len(r["sumber"])})</text>')
    y += 22
    for i, s in enumerate(r["sumber"][:6], start=1):
        # Judul dibungkus penuh: gambar unduhan untuk lampiran laporan, jadi jangan dipotong.
        for j, bagian in enumerate(_bungkus(s["judul"], 84)):
            awalan = f"{i}. " if j == 0 else "    "
            blok.append(f'<text x="30" y="{y}" font-size="12" fill="#0f172a">'
                        f'{escape(awalan)}{escape(bagian)}</text>')
            y += 17
        kepala = " — ".join(x for x in (s["penulis"], s["tahun"]) if x)
        if kepala:
            blok.append(f'<text x="44" y="{y}" font-size="11" fill="#64748b">'
                        f'{escape(_potong(kepala, 96))}</text>')
            y += 17
    if not r["sumber"]:
        blok.append(f'<text x="30" y="{y}" font-size="12" fill="#64748b">'
                    f'(tidak ada sumber terbaca)</text>')
        y += 17
    elif len(r["sumber"]) > 6:
        blok.append(f'<text x="30" y="{y}" font-size="11" fill="#64748b">'
                    f'dan {len(r["sumber"]) - 6} sumber lain</text>')
        y += 17

    y += 14
    teks_akhir, warna_akhir = CONFIDENCE_TEXT[r["tingkat_akhir"]]
    tinggi = y + 54
    return "\n".join([
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{tinggi}" '
        f'viewBox="0 0 {width} {tinggi}" font-family="Helvetica, Arial, sans-serif">',
        f'<rect width="{width}" height="{tinggi}" fill="#ffffff"/>',
        f'<rect width="{width}" height="64" fill="#0f172a"/>',
        f'<text x="30" y="30" font-size="15" font-weight="700" fill="#ffffff">'
        f'Confidence Trace</text>',
        f'<text x="30" y="50" font-size="11" fill="#94a3b8">'
        f'{escape(_potong(r["pertanyaan"] or "(tanpa pertanyaan)", 92))}</text>',
        *blok,
        f'<rect x="0" y="{tinggi - 46}" width="{width}" height="46" fill="#f8fafc"/>',
        f'<text x="30" y="{tinggi - 24}" font-size="13" font-weight="600" fill="{warna_akhir}">'
        f'Keyakinan akhir: {escape(teks_akhir)}</text>',
        f'<text x="30" y="{tinggi - 9}" font-size="10" fill="#64748b">'
        f'Keyakinan diukur dari kecocokan jawaban dengan sumber, bukan jaminan kebenaran.</text>',
        "</svg>",
    ]) + "\n"
