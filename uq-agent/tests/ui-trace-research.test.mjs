/* Uji unduh trace di halaman penelitian: .txt / .svg, bukan JSON. */
import fs from 'node:fs';
import assert from 'node:assert';

const src = fs.readFileSync(new URL('../app/static/research.html', import.meta.url), 'utf8');
const js = src.match(/<script>([\s\S]*?)<\/script>/)[1];

const dibuat = [];
const status = { textContent: '' };
globalThis.document = {
  getElementById: (id) => (id === 'status' ? status : null),
  createElement: () => { const el = { click() {} }; dibuat.push(el); return el; },
  body: { appendChild() {} }
};
globalThis.URL.createObjectURL = () => 'blob:uji';
globalThis.URL.revokeObjectURL = () => {};

// 1. tombol di kartu run: dua tombol, bukan satu tombol JSON
assert(js.includes("unduhTrace('${t.run_id}', 'teks')"), 'tombol teks ada');
assert(js.includes("unduhTrace('${t.run_id}', 'gambar')"), 'tombol gambar ada');
assert(!js.includes('confidence-trace-${runId}.json'), 'tidak ada unduhan JSON trace');
assert(!js.includes('JSON.stringify(hit.trace'), 'trace mentah tidak lagi diunduh');

const awal = js.indexOf('async function unduhTrace');
const akhir = js.indexOf('function openRun');
assert(awal > -1 && akhir > awal, 'unduhTrace tidak ditemukan');
const potongan = js.slice(awal, akhir);

const trace = { question: 'uji', steps: [{ stage: 'pencarian', score: 0.9, output: '[]' }] };
const buat = (fetchPalsu) => new Function('loadLocal', 'API', 'fetch',
  potongan + '\nreturn { unduhTrace };')(
  () => [{ run_id: 'r9', trace }], '', fetchPalsu);

// 2. unduh teks
let url = null;
const k = buat(async (u) => { url = u; return { ok: true, blob: async () => 'B' }; });
await k.unduhTrace('r9', 'teks');
assert.strictEqual(url, '/api/trace/text');
assert.strictEqual(dibuat.at(-1).download, 'confidence-trace-r9.txt');

// 3. unduh gambar
await k.unduhTrace('r9', 'gambar');
assert.strictEqual(url, '/api/trace/image');
assert.strictEqual(dibuat.at(-1).download, 'confidence-trace-r9.svg');

// 4. gagal → pesan di status
const k2 = buat(async () => ({ ok: false, statusText: 'Nope' }));
await k2.unduhTrace('r9', 'teks');
assert(status.textContent.includes('Nope'), 'pesan gagal tampil');

console.log('ok: halaman penelitian mengunduh .txt/.svg, bukan JSON');
