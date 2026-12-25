/* Uji fungsi UI trace tanpa peramban: eksekusi traceHtml + unduhTraceDari dengan DOM tiruan. */
import fs from 'node:fs';
import assert from 'node:assert';

const src = fs.readFileSync(new URL('../app/static/index.html', import.meta.url), 'utf8');
const js = src.match(/<script>([\s\S]*?)<\/script>/)[1];

// DOM tiruan seminimal mungkin: cukup untuk traceHtml + unduhTraceDari.
const klik = [];
const dibuat = [];
const status = { textContent: '' };

globalThis.localStorage = {
  _d: [],
  getItem() { return JSON.stringify(this._d); },
  setItem(_k, v) { this._d = JSON.parse(v); }
};
globalThis.document = {
  getElementById: (id) => (id === 'status' ? status : null),
  createElement: () => {
    const el = { click() { klik.push(el); } };
    dibuat.push(el);
    return el;
  },
  body: { appendChild() {} }
};
globalThis.URL.createObjectURL = () => 'blob:uji';
globalThis.URL.revokeObjectURL = () => {};

// Potong hanya bagian yang dibutuhkan (hindari init halaman).
const awal = js.indexOf('function traceHtml');
const akhir = js.indexOf('function cardHtml');
assert(awal > -1 && akhir > awal, 'traceHtml tidak ditemukan di index.html');
const potongan = js.slice(awal, akhir);

const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
const confidenceClass = (l) => (l === 'cukup yakin' ? 'OK' : l === 'perlu dicek' ? 'PERLU' : 'TIDAK');

const konteks = new Function('esc', 'confidenceClass', 'loadLocal', 'API', 'fetch',
  potongan + '\nreturn { traceHtml, unduhTraceTeks, unduhTraceGambar, unduhTraceDari };')(
  esc, confidenceClass, () => [], '', async () => ({}));

const ringkasan = {
  pertanyaan: 'Pengaruh tulangan bambu',
  keyakinan_akhir: 'cukup yakin',
  tingkat_akhir: 'tinggi',
  tahap: [
    { nama: 'Pencarian sumber', keyakinan: 'sedang', label: 'perlu dicek', status: 'verifikasi ulang sumbernya',
      isi: ['1. Paper <script>jahat</script>'] },
    { nama: 'Ekstraksi informasi', keyakinan: 'sedang', label: 'perlu dicek', status: 'verifikasi ulang sumbernya',
      isi: ['1. Klaim penting soal bambu. — Paper A'] },
    { nama: 'Sintesis', keyakinan: 'tinggi', label: 'cukup yakin', status: 'tidak perlu tindakan',
      isi: ['Bambu layak untuk elemen non-kritis.'] },
    { nama: 'Penyimpulan', keyakinan: 'tinggi', label: 'cukup yakin', status: 'tidak perlu tindakan',
      isi: ['Bambu layak sebagai tulangan alternatif.'] }
  ],
  sumber: [{ judul: 'A <b>judul</b>', url: 'http://x', penulis: 'Ani', tahun: '2022' }]
};

// 1. kartu memuat ringkasan per tahap + dua tombol unduh
const html = konteks.traceHtml({ id: 'r1', ringkasan });
assert(html.includes('Ringkasan keyakinan per tahap'), 'judul panel');
assert(html.includes('perlu dicek'), 'label tahap');
assert(html.includes('unduhTraceTeks'), 'tombol teks');
assert(html.includes('unduhTraceGambar'), 'tombol gambar');
assert(html.includes('1 sumber dipakai'), 'jumlah sumber');
assert(!html.includes('<b>judul</b>'), 'HTML dari sumber harus di-escape');

// 1b. kartu harus memuat hasil tiap tahap, bukan cuma label
assert(html.includes('Klaim penting soal bambu'), 'isi ekstraksi tampil di kartu');
assert(html.includes('Bambu layak sebagai tulangan alternatif'), 'isi penyimpulan tampil');
assert(!html.includes('<script>jahat</script>'), 'isi tahap harus di-escape');
assert(html.includes('&lt;script&gt;'), 'escape bekerja');

// 2. tanpa ringkasan → tidak render apa pun (jawaban lama tetap aman)
assert(konteks.traceHtml({ id: 'x' }) === '', 'tanpa ringkasan harus kosong');

// 3. unduh teks: memanggil endpoint .txt lalu memicu unduhan
let dipanggil = null;
const fetchPalsu = async (url) => {
  dipanggil = url;
  return { ok: true, blob: async () => 'BLOB' };
};
globalThis.localStorage._d = [{ id: 'r1', ringkasan }];
const k2 = new Function('esc', 'confidenceClass', 'loadLocal', 'API', 'fetch',
  potongan + '\nreturn { unduhTraceTeks, unduhTraceGambar };')(
  esc, confidenceClass, () => [{ id: 'r1', ringkasan }], '', fetchPalsu);

await k2.unduhTraceTeks('r1');
assert.strictEqual(dipanggil, '/api/trace/text', 'endpoint teks');
assert.strictEqual(dibuat.at(-1).download, 'confidence-trace.txt', 'nama berkas txt');
assert.strictEqual(klik.length, 1, 'unduhan terpicu');

await k2.unduhTraceGambar('r1');
assert.strictEqual(dipanggil, '/api/trace/image', 'endpoint gambar');
assert.strictEqual(dibuat.at(-1).download, 'confidence-trace.svg', 'nama berkas svg');

// 4. gagal jaringan → status diberi pesan, tidak melempar
const k3 = new Function('esc', 'confidenceClass', 'loadLocal', 'API', 'fetch',
  potongan + '\nreturn { unduhTraceTeks };')(
  esc, confidenceClass, () => [{ id: 'r1', ringkasan }], '', async () => ({ ok: false, statusText: 'Boom' }));
await k3.unduhTraceTeks('r1');
assert(status.textContent.includes('Boom'), 'pesan gagal tampil');

console.log('ok: kartu ringkasan + unduh .txt/.svg jalan tanpa JSON');
