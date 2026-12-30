// Rules of the review screen. Pure functions, tested with node --test.
export const FIELDS = ['supplier', 'invoice_number', 'invoice_date', 'due_date', 'po_number', 'currency', 'subtotal', 'tax', 'total'];
export const CELLS = ['description', 'quantity', 'unit_price', 'amount'];
export const LABELS = {
  supplier: 'Supplier', invoice_number: 'Invoice number', invoice_date: 'Invoice date', due_date: 'Due date', po_number: 'PO number',
  currency: 'Currency', subtotal: 'Subtotal', tax: 'Tax', total: 'Total',
  description: 'Description', quantity: 'Quantity', unit_price: 'Unit price', amount: 'Amount',
};
const MONEY = new Set(['subtotal', 'tax', 'total', 'unit_price', 'amount']);
const OPTIONAL = new Set(['due_date', 'po_number']);
// These reasons are recalculated here from the current values, so the recorded ones are dropped.
const MATH = new Set(['line_math', 'sum_math', 'total_math']);

/** "1,250.50" -> scaled integer, so no floating point is involved. Null when it is not a plain number. */
export function toUnits(value, decimals = 6) {
  const match = String(value ?? '').trim().match(/^(-?)(\d+|\d{1,3}(?:,\d{3})+)(?:\.(\d+))?$/);
  if (!match || (match[3] || '').length > decimals) return null;
  const units = BigInt(match[2].replaceAll(',', '') + (match[3] || '').padEnd(decimals, '0'));
  return match[1] ? -units : units;
}
const cents = (value) => { const units = toUnits(value); return units === null ? null : roundTo(units, 10000n); };
function roundTo(units, size) {
  const sign = units < 0n ? -1n : 1n;
  return sign * ((units * sign * 2n + size) / (size * 2n));
}
export const show = (c) => {
  const text = (c < 0n ? -c : c).toString().padStart(3, '0');
  return (c < 0n ? '-' : '') + text.slice(0, -2).replace(/\B(?=(\d{3})+$)/g, ',') + '.' + text.slice(-2);
};

/** Says what is wrong with a typed value, or returns ''. */
export function problem(key, value) {
  const text = String(value ?? '').trim();
  if (!text) return OPTIONAL.has(key) ? '' : 'Enter a value.';
  if (MONEY.has(key) || key === 'quantity') return toUnits(text) === null ? 'Use a number such as 1250.50.' : '';
  if (key.endsWith('_date')) {
    const date = new Date(text + 'T00:00:00Z');
    const valid = /^\d{4}-\d{2}-\d{2}$/.test(text) && !Number.isNaN(+date) && date.toISOString().startsWith(text);
    return valid ? '' : 'Use a real date as YYYY-MM-DD.';
  }
  if (key === 'currency') return /^[A-Z]{3}$/.test(text) ? '' : 'Use a three-letter code such as USD.';
  return '';
}

export function open(record) {
  const cell = (item) => ({ ...item, value: item.value ?? '', confirmed: false, recorded: item.reasons || [], reasons: (item.reasons || []).filter((r) => !MATH.has(r.code)) });
  const doc = {
    fields: Object.fromEntries(FIELDS.map((key) => [key, cell(record.fields[key])])),
    rows: record.line_items.map((row) => Object.fromEntries(CELLS.map((key) => [key, cell(row[key])]))),
    extra: (record.checks || []).filter((c) => !c.ok && !MATH.has(c.code)),
  };
  // The reader checks the sums of both readings, this page only the chosen values.
  // Where the reader was stricter, keep its reason until a person decides.
  const results = checks(doc);
  for (const path of paths(doc)) {
    const field = at(doc, path);
    const failing = new Set(results.filter((c) => c.ok === false && c.paths.includes(path)).map((c) => c.code));
    field.reasons.push(...field.recorded.filter((r) => MATH.has(r.code) && !failing.has(r.code)));
    delete field.recorded;
  }
  return doc;
}

/** Every arithmetic check, with the fields it involves. ok is null when a number is missing. */
export function checks(doc) {
  const list = [];
  const amounts = [];
  doc.rows.forEach((row, i) => {
    const [q, p, a] = [toUnits(row.quantity.value), toUnits(row.unit_price.value), cents(row.amount.value)];
    amounts.push(a);
    const known = q !== null && p !== null && a !== null;
    const expected = known ? roundTo(q * p, 10n ** 10n) : null;
    const ok = known ? expected === a : null;
    list.push({
      code: 'line_math', ok, paths: ['quantity', 'unit_price', 'amount'].map((k) => `rows.${i}.${k}`),
      message: ok === null ? `Line ${i + 1}: a number is missing.`
        : ok ? `Line ${i + 1}: quantity times price is ${show(a)}.`
          : `Line ${i + 1}: ${row.quantity.value} × ${row.unit_price.value} is ${show(expected)}, the invoice says ${show(a)}.`,
    });
  });
  const [subtotal, tax, total] = ['subtotal', 'tax', 'total'].map((k) => cents(doc.fields[k].value));
  const sum = amounts.length && amounts.every((a) => a !== null) ? amounts.reduce((x, y) => x + y, 0n) : null;
  const sumOk = sum === null || subtotal === null ? null : sum === subtotal;
  list.push({
    code: 'sum_math', ok: sumOk, paths: ['fields.subtotal', ...doc.rows.map((_, i) => `rows.${i}.amount`)],
    message: sumOk === null ? 'Line amounts and subtotal: a number is missing.'
      : sumOk ? `Lines add up to the subtotal, ${show(sum)}.` : `Lines add up to ${show(sum)}, the subtotal says ${show(subtotal)}.`,
  });
  const known = subtotal !== null && tax !== null && total !== null;
  const totalOk = known ? subtotal + tax === total : null;
  list.push({
    code: 'total_math', ok: totalOk, paths: ['fields.subtotal', 'fields.tax', 'fields.total'],
    message: totalOk === null ? 'Subtotal, tax and total: a number is missing.'
      : totalOk ? `Subtotal plus tax is the total, ${show(total)}.` : `Subtotal plus tax is ${show(subtotal + tax)}, the total says ${show(total)}.`,
  });
  return list;
}

export const at = (doc, path) => path.split('.').reduce((node, key) => node[key], doc);
export const paths = (doc) => [...FIELDS.map((k) => `fields.${k}`), ...doc.rows.flatMap((_, i) => CELLS.map((k) => `rows.${i}.${k}`))];

/** confirmed: a person decided. approved: both readings agree and the sums hold. Otherwise review. */
export function status(doc, path, results = checks(doc)) {
  const field = at(doc, path);
  const key = path.split('.').pop();
  if (field.confirmed) return { status: 'confirmed', reasons: [] };
  const reasons = field.reasons.map((r) => r.message);
  for (const c of results) if (c.ok === false && c.paths.includes(path)) reasons.push(c.message);
  if (!reasons.length) {
    const bad = problem(key, field.value);
    if (bad) reasons.push(bad);
  }
  return { status: reasons.length ? 'review' : 'approved', reasons };
}

export function edit(doc, path, value) {
  const field = at(doc, path);
  field.value = value;
  field.confirmed = !problem(path.split('.').pop(), value);
  return field.confirmed;
}

export function toJson(doc, id) {
  const results = checks(doc);
  const clean = (key, value) => {
    const text = String(value).trim();
    if (!text) return null;
    if (problem(key, text)) return null; // Stays in open_fields, so the gap is visible.
    if (key === 'quantity') return text.replaceAll(',', '');
    if (!MONEY.has(key)) return text;
    const [whole, part = ''] = text.replaceAll(',', '').split('.');
    return `${whole}.${part.padEnd(2, '0')}`; // Never rounds: 0.035 stays 0.035.
  };
  const left = paths(doc).filter((p) => status(doc, p, results).status === 'review');
  const failed = results.filter((c) => c.ok === false).map((c) => c.message);
  if (!doc.rows.length) failed.push('No line items were read.', ...doc.extra.map((c) => c.message));
  return {
    document: id,
    ...Object.fromEntries(FIELDS.map((k) => [k, clean(k, doc.fields[k].value)])),
    line_items: doc.rows.map((row) => Object.fromEntries(CELLS.map((k) => [k, clean(k, row[k].value)]))),
    review: {
      status: left.length || !doc.rows.length ? 'needs_review' : failed.length ? 'reviewed_with_failed_checks' : 'reviewed',
      open_fields: left.map((p) => p.replace('fields.', '').replace('rows.', 'line_items.')),
      confirmed_by_person: paths(doc).filter((p) => at(doc, p).confirmed).map((p) => p.replace('fields.', '').replace('rows.', 'line_items.')),
      failed_checks: failed,
    },
  };
}
