import { createGuide, goTo } from './guide.js';

const $ = (id) => document.getElementById(id);
const node = (tag, text, className) => Object.assign(document.createElement(tag), { textContent: text, ...(className && { className }) });

/* 1. The opening: two clerks, one digit, your chair. */
const scene = $('scene');
function choose(digit) {
  scene.dataset.choice = digit;
  $('digit').src = `img/digit-${digit}.webp`;
  $('digit').hidden = false;
  $('slip-digit').textContent = digit;
  document.querySelectorAll('[data-digit]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.digit === digit)));
  const right = digit === '4';
  $('verdict-title').textContent = right ? 'Correct. You checked one number.' : 'You just paid $100.00 too little.';
  $('verdict-text').textContent = right
    ? '386.00 + 30.88 = 416.88. The other sixteen fields on this invoice never needed you. That is the whole idea.'
    : 'The lines above the total say 386.00 + 30.88 = 416.88. Nobody would notice until the supplier did, in writing.';
  $('verdict').hidden = false;
  $('ask').hidden = true;
  $('verdict-title').focus({ preventScroll: true });
}
document.querySelectorAll('[data-digit]').forEach((b) => b.addEventListener('click', () => choose(b.dataset.digit)));

/* 2. The guided run on the real tool. */
const app = await import('./app.js');
const START = '13-old-total-in-text-layer';
const guide = createGuide($('guide'), 4, $('try'));
const row = (path) => document.querySelector(`.field[data-path="${path}"]`);
let step = 0;

const begin = () => {
  step = 1;
  app.reset(START);
  guide.show({
    step, title: 'This invoice has already been read for you.',
    text: '17 fields. 14 are approved: two separate readings agree and the sums hold. The 3 yellow ones wait for a person.',
    target: () => $('summary'),
    actions: [{ name: 'Show me the problem', main: true, run: problem }],
  });
};
const problem = () => {
  step = 2;
  app.focusField('fields.total');
  guide.show({
    step, title: 'The total is marked on the paper. Which reading is right?',
    text: 'Look at the invoice, then press one of the two values in the ringed box.',
    target: () => row('fields.total'),
  });
};
const wrong = () => guide.show({
  step: 2, title: 'It took your word for it, but it did not hide the problem.',
  text: 'Subtotal and tax are still yellow, and the file will say that a sum fails. Your bookkeeper will be told, by you or by the file.',
  target: () => row('fields.subtotal'),
  actions: [{ name: 'Let me choose again', main: true, run: () => { app.reset(START); problem(); } }],
});
const settled = () => {
  step = 3;
  guide.show({
    step, title: 'One press settled all three yellow fields.',
    text: 'The sums hold again. This is what your spreadsheet or accounting software receives:',
    extra: finishedRow(),
    actions: [{ name: 'Now give it something worse', main: true, run: worse }],
  });
};
const worse = () => {
  step = 4;
  guide.show({
    step, title: 'Pick a bad invoice below. It opens here.',
    text: 'You have seen the friendly one. The interesting question is what happens with the files that ruin your Friday.',
    actions: [{ name: 'Start the tour again', run: () => { begin(); guide.open(); } }],
  });
  goTo($('worse'));
};

function finishedRow() {
  const { data } = app.state();
  const table = node('table', '', 'receipt');
  const cells = [['Supplier', data.supplier], ['Invoice', data.invoice_number], ['Due', data.due_date], ['Lines', data.line_items.length], ['Total', `${data.total} ${data.currency}`]];
  table.append(node('caption', 'The finished row', 'hidden'));
  const [head, body] = [table.createTHead().insertRow(), table.createTBody().insertRow()];
  for (const [name, value] of cells) {
    head.append(Object.assign(node('th', name), { scope: 'col' }));
    body.append(node('td', String(value)));
  }
  return table;
}

app.onChange(({ id, data, person }) => {
  if (id !== START || step !== 2 || !person.includes('fields.total')) return;
  if (data.review.open_fields.length || data.review.failed_checks.length) wrong(); else settled();
});
document.querySelectorAll('[data-start]').forEach((b) => b.addEventListener('click', () => { begin(); guide.open(); }));

/* 3. The difficult files. */
const CASES = [
  ['02-plain-serif', 'The boring one', 'Everything agrees and everything adds up. Nobody has to look at it.', 'Nothing is yellow. That is the point: this one goes straight through.'],
  ['14-ambiguous-date', 'Is 04/03 in March or in April?', 'Both dates are possible, so it does not guess. A person who knows the supplier decides.', 'Look at Invoice date. Press the date you believe. Guessing here means paying a month late.'],
  ['11-total-does-not-add-up', 'The supplier cannot add', 'Both readings agree on the total. The total is still wrong, and the sums give it away.', 'Subtotal plus tax is 938.54. The paper says 1009.12. The reading is fine, the invoice is not.'],
  ['10-missing-fields', 'The due date is not there', 'It says so and leaves the field empty. It does not make up a date to look clever.', 'Look at Due date. Type one, or confirm that the invoice has none.'],
  ['08-scan-rough', 'Scanned by someone in a hurry', 'A scan is only a picture, so there is one reading and nothing to compare it with. A person checks every field.', 'All 17 fields are yellow. They are filled in for you, but with one reading it does not call any of them sure.'],
  ['h1-sidebar', 'A layout it has never seen', 'It finds what it can and asks about the rest. Your real files would teach it this layout.', 'Several fields are empty. On an unknown layout it asks more, and that is safer than a confident mistake.'],
];
$('case-list').replaceChildren(...CASES.map(([id, title, text, hint]) => {
  const open = app.openFields(id);
  const button = node('button', '', 'case');
  button.type = 'button';
  const image = Object.assign(new Image(), { src: `data/${id}-p1.webp`, alt: '', loading: 'lazy' });
  const body = node('span', '', 'case-body');
  body.append(node('b', title), node('span', text), node('em', open ? `${open} of ${app.fieldCount(id)} fields ask for a person` : 'No field asks for a person', open ? 'asks' : ''));
  button.append(image, body);
  button.addEventListener('click', () => {
    step = 4;
    app.reset(id);
    guide.show({ step, label: 'Difficult file', title, text: hint, target: () => document.querySelector('.field.review'), actions: [
      { name: 'Try another one', main: true, run: () => goTo($('worse')) }, { name: 'Start the tour again', run: () => { begin(); guide.open(); } }] });
    if (!app.toField('.field.review')) guide.open();
  });
  const item = document.createElement('li');
  item.append(button);
  return item;
}));

/* 4. Follow one number. Every value comes from the recorded run. */
function follow(key) {
  const { field, start, sums } = app.trace(START, key);
  const { text, image } = field.readings;
  const agree = text.value === image.value;
  const stops = [
    ['On the paper', image.raw, 'What a person sees.'],
    ['Reading 1: the text inside the file', text.value, 'Most PDFs carry a hidden copy of their text. Usually it matches the paper.', 'text'],
    ['Reading 2: a picture of the page', image.value, 'A second reader sees only the picture. It never sees the first answer.', 'image'],
    ['Do they agree? Do the sums hold?', agree ? 'They agree' : 'They do not', agree ? 'And no sum contradicts it.' : sums],
    ['Where it goes', start === 'approved' ? 'Straight to your data' : 'To you', start === 'approved' ? 'Nobody spends a second on it.' : 'With both readings and the reason.', start],
  ];
  $('follow-list').replaceChildren(...stops.map(([name, value, why, kind]) => {
    const item = node('li', '', kind || '');
    item.append(node('span', name), node('strong', value), node('p', why));
    return item;
  }));
  document.querySelectorAll('[data-follow]').forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.follow === key)));
}
document.querySelectorAll('[data-follow]').forEach((b) => b.addEventListener('click', () => follow(b.dataset.follow)));

/* 5. Your month, with the measured shares of our own samples. */
function month() {
  const n = Number($('month').value);
  const fields = n * 25;
  const [known, unseen] = app.results.map((s) => Math.round(fields * s.review / s.fields));
  const say = (x) => x.toLocaleString('en-US');
  $('month-n').textContent = say(n);
  $('month-all').textContent = say(fields);
  $('month-known').textContent = say(known);
  $('month-unseen').textContent = say(unseen);
  $('bar-known').style.width = `${100 * known / fields}%`;
  $('bar-unseen').style.width = `${100 * unseen / fields}%`;
}
$('month').addEventListener('input', month);

if (app.ready) { begin(); follow('total'); month(); } else {
  $('guide').hidden = true;
  document.querySelectorAll('.needs-data').forEach((s) => { s.hidden = true; });
}
