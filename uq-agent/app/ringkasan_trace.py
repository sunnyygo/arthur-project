"""Ringkasan trace untuk pengguna: teks + gambar SVG, tanpa JSON.

Dipakai tombol "Unduh Confidence Trace" di server live. Pengguna menerima
berkas yang bisa langsung dibaca/ditempel ke laporan, bukan JSON mentah.
"""
from __future__ import annotations

import json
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


def _json_langkah(step: dict):
    """Keluaran langkah yang berbentuk JSON (pencarian/ekstraksi), atau None."""
    text = step.get("output") or ""
    if not isinstance(text, str):
        return None
    blok = re.search(r"```(?:json)?\s*([\s\S]*?)```", text)
    raw = (blok.group(1) if blok else text).strip()
    if not (raw.startswith("[") or raw.startswith("{")):
        return None
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return None


def _isi_langkah(step: dict) -> list[str]:
    """Hasil nyata sebuah tahap sebagai baris teks (bukan JSON mentah).

    Pencarian  -> "1. Judul (penulis, tahun)".
    Ekstraksi  -> "1. klaim — sumber".
    Sintesis & penyimpulan -> paragraf jawaban apa adanya.
    """
    stage = step.get("stage")
    data = _json_langkah(step)

    if stage == "pencarian":
        if isinstance(data, dict):
            data = [data]
        if isinstance(data, list):
            baris = []
            for i, item in enumerate((x for x in data if isinstance(x, dict)), start=1):
                judul = item.get("title") or item.get("Title")
                if not judul:
                    continue
                penulis = item.get("authors") or item.get("Authors") or ""
                if isinstance(penulis, list):
                    penulis = ", ".join(str(a) for a in penulis)
                kepala = " — ".join(
                    x for x in (str(penulis), str(item.get("year") or "")) if x)
                baris.append(f"{i}. {judul}" + (f" ({kepala})" if kepala else ""))
            return baris

    if stage == "ekstraksi":
        if isinstance(data, dict):
            data = [data]
        if isinstance(data, list):
            baris = []
            for i, item in enumerate((x for x in data if isinstance(x, dict)), start=1):
                klaim = item.get("claim") or item.get("finding") or ""
                sumber = item.get("source_title") or item.get("title") or ""
                teks = str(klaim).strip()
                if sumber:
                    teks = f"{teks} — {sumber}".strip(" —")
                if teks:
                    baris.append(f"{i}. {teks}")
            return baris

    teks = str(step.get("output") or "")
    return [" ".join(x.split()) for x in teks.splitlines() if x.strip()]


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
            # hasil nyata tahap ini: sumber / klaim / sintesis / kesimpulan
            "isi": _isi_langkah(step),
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
    """Versi teks polos (untuk .txt / salin-tempel ke laporan).

    Memuat hasil nyata tiap tahap: sumber yang ditemukan, klaim yang diekstrak,
    sintesis, dan kesimpulan — bukan hanya label keyakinan.
    """
    r = ringkas_trace(trace)
    baris = [
        "CONFIDENCE TRACE — HASIL TIAP TAHAP",
        "=" * 46,
        "",
        f"Pertanyaan : {r['pertanyaan'] or '(kosong)'}",
    ]
    # Baris model hanya muncul bila memang dicatat (halaman pengguna menyembunyikannya).
    if r["model"]:
        baris.append(f"Model      : {r['model']}")
    if r["durasi_detik"] is not None:
        baris.append(f"Durasi     : {r['durasi_detik']:.1f} detik")
    baris += ["", f"Keyakinan akhir: {r['keyakinan_akhir'].upper()}"]

    for i, t in enumerate(r["tahap"], start=1):
        baris += ["", "-" * 46, f"TAHAP {i} — {t['nama']}",
                  f"  keyakinan : {t['label']}",
                  f"  status    : {t['status']}"]
        if not t["isi"]:
            baris.append("  hasil     : (tidak ada keluaran pada tahap ini)")
            continue
        baris.append("  hasil     :")
        for b in t["isi"]:
            baris.append(f"    {b}")

    # Tautan sumber: pelengkap Tahap 1 (judul saja tidak cukup untuk menelusuri).
    if r["sumber"]:
        baris += ["", f"TAUTAN SUMBER ({len(r['sumber'])})"]
        for i, s in enumerate(r["sumber"], start=1):
            if s["url"]:
                baris.append(f"  {i}. {s['url']}")
            else:
                baris.append(f"  {i}. (tautan tidak tercatat)")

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
    y = 96
    blok = []

    for i, t in enumerate(r["tahap"], start=1):
        teks, warna = CONFIDENCE_TEXT[t["keyakinan"]]
        blok.append(f'<circle cx="34" cy="{y - 4}" r="4" fill="{warna}"/>')
        blok.append(f'<text x="52" y="{y}" font-size="13" font-weight="600" fill="#0f172a">'
                    f'{escape(t["nama"])}</text>')
        blok.append(f'<text x="{width - 34}" y="{y}" font-size="12" fill="{warna}" '
                    f'text-anchor="end">{escape(teks)} · {escape(t["status"])}</text>')
        y += 20

        # Hasil nyata tahap ini (dibungkus penuh, tidak dipotong).
        if not t["isi"]:
            blok.append(f'<text x="52" y="{y}" font-size="11" fill="#94a3b8">'
                        f'(tidak ada keluaran pada tahap ini)</text>')
            y += 17
        else:
            for b in t["isi"]:
                # Indent menggantung hanya untuk item bernomor ("1. …");
                # paragraf biasa tetap rata kiri.
                bernomor = bool(re.match(r"^\d{1,2}\.\s", b))
                awal, sisa = (b[:4], b[4:]) if bernomor else ("", b)
                for j, bagian in enumerate(_bungkus(sisa, 86 if bernomor else 88)):
                    x = 72 if (bernomor and j > 0) else 52
                    isi_baris = f"{awal}{bagian}" if j == 0 else bagian
                    blok.append(f'<text x="{x}" y="{y}" font-size="11" fill="#334155">'
                                f'{escape(isi_baris)}</text>')
                    y += 16

        blok.append(f'<line x1="30" y1="{y + 4}" x2="{width - 30}" y2="{y + 4}" '
                    f'stroke="#e2e8f0"/>')
        y += 20

    y += 18
    if r["sumber"]:
        blok.append(f'<text x="30" y="{y}" font-size="12" font-weight="600" fill="#334155">'
                    f'TAUTAN SUMBER ({len(r["sumber"])})</text>')
        y += 20
        for i, s in enumerate(r["sumber"], start=1):
            if not s["url"]:
                continue
            # URL utuh: gambar untuk lampiran laporan, jadi jangan dipotong.
            for bagian in _bungkus(f"{i}. {s['url']}", 92):
                blok.append(f'<text x="30" y="{y}" font-size="11" fill="#475569">'
                            f'{escape(bagian)}</text>')
                y += 16
        if not any(s["url"] for s in r["sumber"]):
            blok.append(f'<text x="30" y="{y}" font-size="11" fill="#64748b">'
                        f'(tautan tidak tercatat)</text>')
            y += 16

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
