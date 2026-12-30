import assert from 'node:assert/strict';
import test from 'node:test';
import { CELLS, FIELDS, checks, edit, open, problem, show, status, toJson, toUnits } from '../site/core.js';

const ok = (value) => ({ value, status: 'approved', reasons: [], readings: {} });
const doubt = (value, code) => ({ value, status: 'review', reasons: [{ code, message: code }], readings: {} });
function sample(change = {}) {
  const fields = Object.fromEntries(FIELDS.map((k) => [k, ok('x')]));
  Object.assign(fields, { invoice_date: ok('2026-10-05'), due_date: ok('2026-11-04'), currency: ok('USD'), subtotal: ok('30.00'), tax: ok('3.00'), total: ok('33.00') }, change);
  const row = (d, q, p, a) => ({ description: ok(d), quantity: ok(q), unit_price: ok(p), amount: ok(a) });
  return { fields, line_items: [row('A', '2', '10.00', '20.00'), row('B', '2.5', '4.00', '10.00')], checks: [] };
}

test('money never passes through floating point', () => {
  assert.equal(toUnits('0.1') + toUnits('0.2'), toUnits('0.3'));
  assert.equal(show(123456789n), '1,234,567.89');
  assert.equal(show(-5n), '-0.05');
  for (const bad of ['1.234,50', '12,34', 'abc', '', null, '1e5']) assert.equal(toUnits(bad), null, String(bad));
});

test('a clean invoice is approved', () => {
  const json = toJson(open(sample()), 'a');
  assert.equal(json.review.status, 'reviewed');
  assert.deepEqual(json.review.open_fields, []);
});

test('a wrong total sends subtotal, tax and total to review, and correcting it settles all three', () => {
  const doc = open(sample({ total: ok('34.00') }));
  for (const k of ['subtotal', 'tax', 'total']) assert.equal(status(doc, `fields.${k}`).status, 'review', k);
  edit(doc, 'fields.total', '33.00');
  assert.equal(status(doc, 'fields.total').status, 'confirmed');
  assert.equal(status(doc, 'fields.tax').status, 'approved');
  assert.equal(toJson(doc, 'a').total, '33.00');
});

test('an edit that breaks a sum reopens approved fields', () => {
  const doc = open(sample());
  edit(doc, 'rows.0.amount', '25.00');
  assert.equal(status(doc, 'rows.0.quantity').status, 'review');
  assert.equal(status(doc, 'fields.subtotal').status, 'review');
  assert.equal(checks(doc).filter((c) => c.ok === false).length, 2);
});

test('a disagreement stays open even when the sums hold', () => {
  const doc = open(sample({ total: doubt('33.00', 'readings_differ') }));
  assert.equal(status(doc, 'fields.total').status, 'review');
});

test('a person can confirm a total that is wrong on the invoice, and the JSON says so', () => {
  const doc = open(sample({ total: ok('34.00') }));
  for (const k of ['subtotal', 'tax', 'total']) edit(doc, `fields.${k}`, doc.fields[k].value);
  const { review } = toJson(doc, 'a');
  assert.equal(review.status, 'reviewed_with_failed_checks');
  assert.equal(review.failed_checks.length, 1);
  assert.deepEqual(review.confirmed_by_person, ['subtotal', 'tax', 'total']);
});

test('invalid values are never confirmed', () => {
  const doc = open(sample());
  for (const [k, v] of [['total', '12,5'], ['invoice_date', '2026-02-30'], ['currency', 'usd'], ['supplier', ' ']]) {
    assert.equal(edit(doc, `fields.${k}`, v), false, k);
    assert.equal(status(doc, `fields.${k}`).status, 'review', k);
  }
  assert.equal(problem('due_date', ''), '');
  assert.notEqual(problem('invoice_date', ''), '');
});

test('a missing optional field needs a person, then exports as null', () => {
  const doc = open(sample({ due_date: doubt(null, 'missing') }));
  assert.equal(status(doc, 'fields.due_date').status, 'review');
  edit(doc, 'fields.due_date', '');
  assert.equal(status(doc, 'fields.due_date').status, 'confirmed');
  assert.equal(toJson(doc, 'a').due_date, null);
});

test('export never rounds and never contains an invalid value', () => {
  const record = sample();
  record.line_items[0] = { description: ok('Screws'), quantity: ok('1000'), unit_price: ok('0.035'), amount: ok('35.00') };
  const doc = open(record);
  edit(doc, 'fields.total', 'abc');
  const json = toJson(doc, 'a');
  assert.equal(json.line_items[0].unit_price, '0.035');
  assert.equal(json.total, null);
  assert.equal(json.review.status, 'needs_review');
  assert.ok(json.review.open_fields.includes('total'));
});

test('a stricter reason from the reader is kept until a person decides', () => {
  const record = sample();
  Object.assign(record.line_items[0].quantity, { status: 'review', reasons: [{ code: 'line_math', message: 'Page image: a number is missing.' }] });
  const doc = open(record);
  assert.equal(status(doc, 'rows.0.quantity').status, 'review');
  edit(doc, 'rows.0.quantity', '2');
  assert.equal(status(doc, 'rows.0.quantity').status, 'confirmed');
});

test('an invoice without line items is never exported as reviewed', () => {
  const doc = open({ ...sample(), line_items: [], checks: [{ code: 'row_count', ok: false, message: 'No rows.' }] });
  const { review } = toJson(doc, 'a');
  assert.equal(review.status, 'needs_review');
  assert.ok(review.failed_checks.includes('No rows.'));
});

test('a scan without line items does not claim the sums hold', () => {
  const doc = open({ ...sample(), line_items: [] });
  assert.equal(checks(doc).find((c) => c.code === 'sum_math').ok, null);
  assert.equal(CELLS.length, 4);
});
