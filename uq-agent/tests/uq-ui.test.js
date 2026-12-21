const assert = require('node:assert/strict');
const fs = require('node:fs');
const html = fs.readFileSync('app/static/research.html', 'utf8');
const scripts = [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)];
const script = scripts.at(-1)[1];
const labelFunction = script.match(/function alertLabel\(score\) \{[^}]+\}/)[0];
const measurementsFunction = script.match(/function stepMeasurements\(s\) \{[\s\S]*?\n\}/)[0];
const fieldsDeclaration = script.match(/const MEASUREMENT_ROW_FIELDS = new Set\([^;]+;/)[0];
const validationFunction = script.match(/function validateComparisonRows\(rows\) \{[\s\S]*?\n\}/)[0];
const sandbox = { module: { exports: {} } };
const runnable = `${labelFunction}\n${measurementsFunction}\n${fieldsDeclaration}\n${validationFunction}\nmodule.exports = {alertLabel, stepMeasurements, validateComparisonRows};`;
new Function('module', runnable)(sandbox.module);
const { alertLabel, stepMeasurements, validateComparisonRows } = sandbox.module.exports;
assert.deepEqual([0.49, 0.5, 0.74, 0.75].map(alertLabel), ['PRIORITAS DICEK', 'PERLU DICEK', 'PERLU DICEK', 'OK']);

// trace lama tanpa `measurements`: VC saja, SC saja, dan gabungan tetap terpisah (bukan s.score semua)
const oldStep = { verbalized_confidence: 0.9, consistency: 0.5, score: 0.66 };
const old = stepMeasurements(oldStep);
assert.equal(old.vc_only, 0.9);
assert.equal(old.sc_only, 0.5);
assert.equal(old.vc_sc, 0.66);
assert.notEqual(old.vc_only, old.sc_only);
assert.notEqual(old.sc_only, old.vc_sc);

// trace baru: angka diambil dari measurements masing-masing metode
const newStep = {
  verbalized_confidence: 0.95, consistency: 0.2, score: 0.5,
  measurements: { vc_only: { score: 0.95 }, sc_only: { score: 0.2 }, vc_sc: { score: 0.5 } },
};
const fresh = stepMeasurements(newStep);
assert.deepEqual(fresh, { vc_only: 0.95, sc_only: 0.2, vc_sc: 0.5 });

const row = {scenario_id:'q1', run_id:'r1', stage:'pencarian', step_index:1, label:'BENAR', vc_only:.9, sc_only:.8, vc_sc:.84};
validateComparisonRows([row]);
assert.throws(() => validateComparisonRows([{...row, vc_sc:null}]), /vc_sc wajib/);
assert.throws(() => validateComparisonRows([{...row, label:'MUNGKIN'}]), /label harus/);
assert.throws(() => validateComparisonRows([{...row, sc_only:1.1}]), /skor harus/);
assert.throws(() => validateComparisonRows([row, row]), /duplikat/);
process.stdout.write('UI comparison validation: passed\n');
