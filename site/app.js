import { CELLS, FIELDS, LABELS, at, checks, edit, open, paths, problem, status, toJson } from './core.js';

const $ = (id) => document.getElementById(id);
const cache = new Map();
let list = [];
let current;
let active = '';

function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(props)) {
    if (key.startsWith('on')) node.addEventListener(key.slice(2), value);
    else if (key in node) node[key] = value;
    else node.setAttribute(key, value);
  }
  node.append(...children.filter((c) => c !== null && c !== undefined));
  return node;
}
const getJson = async (url) => {
  const response = await fetch(url);
  if (!response.ok) throw new Error(url);
  return response.json();
};

/** Top of the row before this one, so no row is cut in half under the heading. */
const above = (row) => (row.previousElementSibling || row).offsetTop;
const openCount = (entry) => {
  const results = checks(entry.doc);
  return paths(entry.doc).filter((p) => status(entry.doc, p, results).status === 'review').length;
};
const NAMES = {
  '01-ruled-table': 'Two possible dates', '02-plain-serif': 'The boring one', '03-european': 'European date', '04-letter': 'Written as a letter',
  '05-total-on-top': 'Which dollar?', '06-two-pages': 'Two pages', '07-scan': 'Clean scan', '08-scan-rough': 'Hasty scan', '09-text-and-image': 'Half text, half picture',
  '10-missing-fields': 'No due date', '11-total-does-not-add-up': 'Wrong total', '12-line-does-not-add-up': 'Wrong line', '13-old-total-in-text-layer': 'Is it a 3 or a 4?',
  '14-ambiguous-date': 'March or April?', 'h1-sidebar': 'Unknown layout', 'h2-receipt': 'Till receipt', 'h3-known-layout': 'Known layout', 'h4-european-scan': 'European scan',
  'h5-sidebar-wrong-tax': 'Unknown, wrong tax', 'h6-letter': 'Another letter',
};
const listeners = [];
const title = (entry) => entry.record.fields.supplier.value || entry.id;

function drawList() {
  const focused = $('docs').contains(document.activeElement);
  $('docs').replaceChildren(...list.flatMap((id, i) => {
    const entry = cache.get(id);
    const heading = i && entry.set !== cache.get(list[i - 1]).set ? [el('li', { className: 'heading' }, 'Never seen before')] : [];
    const n = openCount(entry);
    return [...heading, el('li', {}, el('button', { type: 'button', 'aria-current': String(entry === current), onclick: () => select(id) },
      el('span', {}, entry.label), el('span', { className: 'open-count' + (n ? '' : ' none'), 'aria-label': n ? `${n} fields to review` : 'nothing to review' }, n ? String(n) : '✓')))];
  }));
  if (focused) $('docs').querySelector('[aria-current="true"]')?.focus({ preventScroll: true });
}

function drawPages() {
  $('pages').replaceChildren(...current.record.pages.map((page, i) => el('div', { className: 'sheet', 'data-page': i },
    el('img', { src: `data/${page.image}`, width: page.width, height: page.height, alt: `Page ${i + 1} of the invoice from ${title(current)}` }))));
}

/** Marks where each reading found the active field. */
function mark(scroll = true) {
  document.querySelectorAll('.box').forEach((b) => b.remove());
  document.querySelectorAll('.field').forEach((f) => f.classList.toggle('active', f.dataset.path === active));
  if (!active) return;
  const { readings = {} } = at(current.doc, active);
  let first;
  for (const [kind, reading] of Object.entries({ glow: readings.image?.box ? readings.image : readings.text, image: readings.image, text: readings.text })) {
    if (!reading?.box) continue;
    const [x0, y0, x1, y1] = reading.box.map((n) => n * 100);
    const box = el('div', { className: `box ${kind}` });
    Object.assign(box.style, { left: `${x0}%`, top: `${y0}%`, width: `${x1 - x0}%`, height: `${y1 - y0}%`, boxSizing: 'content-box' });
    document.querySelector(`.sheet[data-page="${reading.page}"]`)?.append(box);
    first ??= box;
  }
  if (first && scroll) {
    // Scroll the page area only, never the whole window.
    const area = document.querySelector('.paper');
    const top = first.getBoundingClientRect().top - area.getBoundingClientRect().top + area.scrollTop;
    const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
    area.scrollTo({ top: top - area.clientHeight / 2, behavior: calm ? 'auto' : 'smooth' });
  }
}
const activate = (path) => { if (active !== path) { active = path; mark(); } };

const sayDate = (iso) => new Date(`${iso}T00:00:00Z`).toLocaleDateString('en-GB', { day: 'numeric', month: 'long', year: 'numeric', timeZone: 'UTC' });

function fieldRow(path) {
  const key = path.split('.').pop();
  const id = 'f-' + path.replaceAll('.', '-');
  const field = at(current.doc, path);
  const change = (value) => { edit(current.doc, path, value); refresh(); };
  const line = path.startsWith('rows') ? `Line ${Number(path.split('.')[1]) + 1} ` : '';
  const input = el('input', {
    id, value: field.value, autocomplete: 'off', spellcheck: false, 'aria-describedby': id + '-why',
    'aria-label': (line + LABELS[key]).trim(),
    onfocus: () => activate(path),
    onchange: () => change(input.value),
  });
  const choices = el('div', { className: 'choices' });
  const { text, image } = field.readings || {};
  const differ = text?.value !== image?.value;
  for (const [kind, reading, name] of [['text', text, 'Text in the file'], ['image', image, 'Picture of the page']]) {
    if (differ && reading?.value) choices.append(el('button', { type: 'button', className: `pick ${kind}`, 'data-value': reading.value, onclick: () => change(reading.value) }, `${name}: ${reading.value}`));
  }
  for (const value of field.candidates || []) {
    choices.append(el('button', { type: 'button', className: 'pick', 'data-value': value, onclick: () => change(value) }, key.endsWith('_date') ? sayDate(value) : value));
  }
  const confirm = el('button', { type: 'button', className: 'pick keep', onclick: () => change(input.value) }, 'Keep');
  choices.append(confirm);
  return el('div', { className: 'field', 'data-path': path, onclick: () => activate(path) },
    el('label', { htmlFor: id }, LABELS[key]), input, el('span', { className: 'state' }), el('div', { className: 'why', id: id + '-why' }), choices);
}

/** Updates states in place, so focus and cursor stay where they are. */
function refresh() {
  const { doc } = current;
  const results = checks(doc);
  let left = 0;
  document.querySelectorAll('.field').forEach((row) => {
    const { path } = row.dataset;
    const key = path.split('.').pop();
    const field = at(doc, path);
    const input = row.querySelector('input');
    if (input.value !== field.value) input.value = field.value;
    const now = status(doc, path, results);
    const bad = problem(key, field.value);
    const review = now.status === 'review';
    left += review;
    row.classList.toggle('review', review);
    input.setAttribute('aria-invalid', String(Boolean(bad)));
    row.querySelector('.state').textContent = { review: 'Review', approved: 'Approved', confirmed: 'By you' }[now.status];
    const why = new Set(now.reasons);
    if (review && bad && field.value) why.add(bad);
    row.querySelector('.why').replaceChildren(...[...why].map((t) => el('p', {}, t)));
    row.querySelector('.choices').hidden = !review;
    row.querySelector('.choices').style.display = review ? '' : 'none';
    // Name the value being kept. When a button for it is already there, one is enough.
    const keep = row.querySelector('.keep');
    keep.textContent = field.value ? `Keep ${field.value}` : 'Confirm: not on the invoice';
    keep.style.display = bad || [...row.querySelectorAll('.pick:not(.keep)')].some((b) => b.dataset.value === String(field.value)) ? 'none' : '';
  });
  const noLines = doc.rows.length ? '' : ' No line items were read, so this invoice stays open.';
  $('summary').textContent = noLines ? `${left} of ${paths(doc).length} fields need you.${noLines}` : left ? `${left} of ${paths(doc).length} fields need you` : `All ${paths(doc).length} fields are settled`;
  $('next').disabled = !left;
  const bad = results.filter((c) => c.ok === false);
  const good = results.filter((c) => c.ok).length;
  document.querySelector('.checks').replaceChildren(
    ...bad.map((c) => el('li', { className: 'bad' }, c.message)),
    ...results.filter((c) => c.ok === null).map((c) => el('li', {}, c.message)),
    ...current.doc.extra.map((c) => el('li', { className: 'bad' }, c.message)),
    ...(good ? [el('li', {}, `${good} of ${results.length} sums hold.`)] : []));
  $('json').textContent = JSON.stringify(toJson(doc, current.id), null, 2);
  drawList();
  const now = state();
  listeners.forEach((tell) => tell(now));
}

function select(id) {
  current = cache.get(id);
  $('doc-title').textContent = title(current);
  drawPages();
  const groups = current.doc.rows.flatMap((_, i) => [el('h3', { className: 'group' }, `Line ${i + 1}`), ...CELLS.map((k) => fieldRow(`rows.${i}.${k}`))]);
  $('fields').replaceChildren(...FIELDS.map((k) => fieldRow(`fields.${k}`)), ...groups, el('h3', { className: 'group' }, 'Sums'), el('ul', { className: 'checks' }));
  refresh();
  const differs = document.querySelector('.field.review .pick.image')?.closest('.field');
  document.querySelector('.paper').scrollTop = 0;
  const first = differs || document.querySelector('.field.review');
  active = first?.dataset.path || 'fields.supplier';
  const box = $('fields');
  // Start at the first open field if the disagreement still fits on screen, so no open field hides above it.
  const lead = document.querySelector('.field.review');
  const fits = differs && differs.offsetTop + differs.offsetHeight - lead.offsetTop <= box.clientHeight;
  box.scrollTop = differs ? (fits ? lead.offsetTop : above(differs)) - box.offsetTop : 0;
  mark(false);
}

/* What the guided tour (story.js) may do with the tool. */
export const state = () => ({
  id: current.id, data: toJson(current.doc, current.id),
  person: paths(current.doc).filter((p) => at(current.doc, p).confirmed),
});
export const onChange = (tell) => listeners.push(tell);
export function reset(id) {
  const entry = cache.get(id);
  entry.doc = open(entry.record);
  select(id);
}
export function focusField(path) {
  active = path;
  mark();
  toField(`.field[data-path="${path}"]`);
}
/** On a narrow screen the fields sit below the paper, so the page has to move. Returns false when it did not. */
export function toField(selector) {
  const row = document.querySelector(selector);
  if (!row || !matchMedia('(max-width: 1080px)').matches) return false;
  row.scrollIntoView({ block: 'center', behavior: matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth' });
  return true;
}
export const openFields = (id) => openCount({ doc: open(cache.get(id).record) });
export const fieldCount = (id) => paths(cache.get(id).doc).length;
export function trace(id, key) {
  const doc = open(cache.get(id).record);
  const results = checks(doc);
  const path = `fields.${key}`;
  return { field: cache.get(id).record.fields[key], start: status(doc, path, results).status, sums: results.filter((c) => c.ok === false && c.paths.includes(path)).map((c) => c.message).join(' ') };
}
export let ready = false;
export let results = [];

$('next').addEventListener('click', () => {
  const rows = [...document.querySelectorAll('.field')];
  const from = rows.findIndex((r) => r.dataset.path === active);
  const next = [...rows.slice(from + 1), ...rows.slice(0, from + 1)].find((r) => r.classList.contains('review'));
  if (!next) return;
  const box = $('fields');
  if (box.scrollHeight > box.clientHeight) box.scrollTop = above(next) - box.offsetTop; // Leave the window where it is.
  else next.scrollIntoView({ block: 'center' });
  next.querySelector('input').focus({ preventScroll: true });
});
$('download').addEventListener('click', () => {
  const url = URL.createObjectURL(new Blob([JSON.stringify(toJson(current.doc, current.id), null, 2) + '\n'], { type: 'application/json' }));
  el('a', { href: url, download: `${(current.doc.fields.invoice_number.value || current.id).replace(/[^\w.-]+/g, '-')}.json` }).click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
});

function drawResults(sets) {
  const head = ['Sample set', 'Fields', 'Approved, correct', 'Approved, wrong', 'Sent to review', 'File text alone', 'Page picture alone'];
  const row = (s) => [s.name, s.fields, s.correct_approved, s.wrong_approved, s.review, s.text_alone, s.image_alone];
  $('results').replaceChildren(
    el('p', {}, 'The number that matters is “approved, wrong”: a mistake nobody would look at. The second set was never shown to the reader or used to tune it. These figures hold for these samples only. A later review with new files still found three wrong approvals, now fixed and tested, so measure on your own files first.'),
    el('div', { className: 'scroll', tabIndex: 0, role: 'region', 'aria-label': 'Results table' }, el('table', {},
      el('thead', {}, el('tr', {}, ...head.map((h) => el('th', { scope: 'col' }, h)))),
      el('tbody', {}, ...sets.map((s) => el('tr', {}, ...row(s).map((v, i) => el(i ? 'td' : 'th', i ? {} : { scope: 'row' }, String(v)))))))));
}

try {
  const index = await getJson('data/index.json');
  const records = await Promise.all(index.documents.map((d) => getJson(`data/${d.id}.json`)));
  records.forEach((record, i) => {
    if (record.error) return;
    cache.set(record.id, { id: record.id, label: NAMES[record.id] || record.id, set: index.documents[i].set, record, doc: open(record) });
    list.push(record.id);
  });
  const start = '13-old-total-in-text-layer';
  select(cache.has(start) ? start : list[0]);
  results = await getJson('data/results.json');
  drawResults(results);
  ready = true;
} catch {
  $('doc-title').textContent = 'The recorded results did not load';
  $('summary').textContent = 'Reload the page to try again.';
}
