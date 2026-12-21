// Finance (spec section 11): month overview, budgets, savings goals, repeating payments, CSV import/export.

import { call } from '../api.js';
import { attempt, confirmDialog, field, fill, formDialog, h, icon, inputOf, select, toast } from '../dom.js';
import { shortDate, today } from '../format.js';
import { money, plainAmount, progressBar, shown } from '../library.js';

const SOURCE = { manual: ['Manual', 'soft'], recurring: ['Repeating', 'accent'], imported: ['Imported', 'warm'] };
const SVG = 'http://www.w3.org/2000/svg';
const svg = (tag, attrs = {}, ...kids) => { const el = document.createElementNS(SVG, tag); for (const [k, v] of Object.entries(attrs)) el.setAttribute(k, v); el.append(...kids); return el; };

export async function finance(view) {
  const { boot } = view.app;
  const s = () => boot.settings;
  let state = await call('finance');
  if (!view.current()) return null;
  let month = state.month;

  view.header('Finance', 'Entered by you. No bank connection, nothing leaves this computer',
    h('button', { class: 'btn', onclick: importCsv }, icon('upload_file'), 'Import CSV'),
    h('button', { class: 'btn', onclick: async () => { const r = await attempt(() => call('finance_export')); if (r) toast(`${r.count} entries saved to ${r.file}`); } }, icon('download'), 'Export CSV'),
    h('button', { class: 'btn primary', onclick: () => editTx({ kind: 'expense', day: today() }) }, icon('add'), 'New entry'));
  const box = h('div', { class: 'stack' });
  view.add(box);

  async function load(next) { if (next) { state = next; month = state.month; draw(); } }
  const reload = (work) => attempt(work).then(load);

  async function importCsv() {
    const r = await attempt(() => call('finance_import', { month }));
    if (!r) return;
    load(r);
    if (r.imported) {
      toast(`${r.imported.added} entries imported${r.imported.skipped ? `, ${r.imported.skipped} skipped (already there or unreadable)` : ''}.`);
      if (r.imported.problems.length) toast(r.imported.problems.join(' · '), true);
    }
  }

  const amountInput = (cents) => inputOf('text', cents ? plainAmount(cents) : '', { inputmode: 'decimal', placeholder: '0.00', required: true });
  const kindPicker = (kind) => select([['expense', 'Expense'], ['income', 'Income']], kind, { 'aria-label': 'Kind' });
  const categoryInput = (value) => inputOf('text', value, { list: 'money-categories', maxlength: 40 });
  const categories = () => h('datalist', { id: 'money-categories' }, state.categories.map((c) => h('option', { value: c })));
  const deleteButton = (what, run) => ({ label: 'Delete', icon: 'delete', danger: true, run: async () => {
    if (!await confirmDialog({ title: `Delete this ${what}?`, confirm: 'Delete', danger: true })) return undefined;
    return run();
  } });

  async function editTx(t) {
    const kind = kindPicker(t.kind);
    const amount = amountInput(t.cents);
    const day = inputOf('date', t.day);
    const category = categoryInput(t.category);
    const note = inputOf('text', t.note, { maxlength: 500 });
    await load(await formDialog({
      title: t.id ? 'Edit entry' : 'New entry', confirm: t.id ? 'Save' : 'Add',
      extra: t.id ? [deleteButton('entry', () => call('money_delete', { entry: t.id, month }))] : [],
      body: [h('div', { class: 'grid form-two' }, field('Kind', kind), field(`Amount (${s().currency})`, amount)),
        h('div', { class: 'grid form-two' }, field('Date', day), field('Category', category)), field('Note', note), categories(),
        t.source && t.source !== 'manual' && h('p', { class: 'mono faint' }, `Source: ${SOURCE[t.source][0]}`)],
      submit: () => call('money_save', { entry: { id: t.id, kind: kind.value, amount: amount.value, day: day.value, category: category.value, note: note.value }, month }),
    }));
  }

  async function editRepeating(r) {
    const kind = kindPicker(r.kind ?? 'expense');
    const amount = amountInput(r.cents);
    const category = categoryInput(r.category);
    const note = inputOf('text', r.note, { maxlength: 500, placeholder: 'e.g. Rent, Salary, Streaming' });
    const anchor = inputOf('date', r.anchor ?? today());
    const freq = select([['monthly', 'Monthly'], ['weekly', 'Weekly'], ['yearly', 'Yearly'], ['daily', 'Daily']], r.recurrence?.freq ?? 'monthly', { 'aria-label': 'How often' });
    const every = inputOf('number', r.recurrence?.interval ?? 1, { min: 1, max: 99 });
    await load(await formDialog({
      title: r.id ? 'Edit repeating payment' : 'New repeating payment', confirm: r.id ? 'Save' : 'Add',
      extra: r.id ? [{ ...deleteButton('repeating payment', () => call('repeating_delete', { entry: r.id, month })), label: 'Stop repeating' }] : [],
      body: [h('div', { class: 'grid form-two' }, field('Kind', kind), field(`Amount (${s().currency})`, amount)),
        field('Note', note), field('Category', category),
        h('div', { class: 'grid form-two' }, field('First date', anchor), field('Repeats', h('div', { class: 'row' }, freq, h('span', { class: 'soft' }, 'every'), every))),
        h('p', { class: 'mono faint' }, 'Each repetition up to today is entered by itself, marked “Repeating”. Stopping keeps what was entered.'), categories()],
      submit: () => call('repeating_save', { entry: { id: r.id, kind: kind.value, amount: amount.value, category: category.value, note: note.value, anchor: anchor.value,
        recurrence: { freq: freq.value, interval: Number(every.value) || 1 } }, month }),
    }));
  }

  async function editBudget(b) {
    const category = categoryInput(b.category);
    const amount = amountInput(b.cents);
    await load(await formDialog({
      title: b.id ? 'Edit budget' : 'New monthly budget', confirm: b.id ? 'Save' : 'Add',
      extra: b.id ? [deleteButton('budget', () => call('budget_delete', { budget: b.id, month }))] : [],
      body: [field('Category', category, 'Expenses with this category count against the budget.'), field(`Per month (${s().currency})`, amount), categories()],
      submit: () => call('budget_save', { budget: { id: b.id, category: category.value, amount: amount.value }, month }),
    }));
  }

  async function editGoal(g) {
    const name = inputOf('text', g.name, { maxlength: 80, required: true });
    const target = amountInput(g.target_cents);
    const saved = inputOf('text', g.saved_cents ? plainAmount(g.saved_cents) : '', { inputmode: 'decimal', placeholder: '0.00' });
    const day = inputOf('date', g.day);
    await load(await formDialog({
      title: g.id ? 'Edit savings goal' : 'New savings goal', confirm: g.id ? 'Save' : 'Add',
      extra: g.id ? [deleteButton('savings goal', () => call('goal_delete', { goal: g.id, month }))] : [],
      body: [field('Name', name), h('div', { class: 'grid form-two' }, field(`Target (${s().currency})`, target), field('Saved so far', saved)), field('Target date', day)],
      submit: () => call('goal_save', { goal: { id: g.id, name: name.value, target: target.value, saved: saved.value || 0, day: day.value || null }, month }),
    }));
  }

  async function moveMoney(g, take) {
    const amount = amountInput(0);
    await load(await formDialog({ title: `${take ? 'Take from' : 'Add to'} “${g.name}”`, confirm: take ? 'Take' : 'Add',
      body: [field(`Amount (${s().currency})`, amount)], submit: () => call('goal_add', { goal: g.id, amount: amount.value, take, month }) }));
  }

  function chart() {
    const w = 640; const hgt = 180; const pad = 24;
    const max = Math.max(1, ...state.history.flatMap((m) => [m.income, m.expense]));
    const slot = (w - pad) / state.history.length;
    const bar = Math.max(4, slot / 2 - 4);
    const root = svg('svg', { viewBox: `0 0 ${w} ${hgt + 22}`, class: 'chart', role: 'img', 'aria-label': 'Income and expenses of the last 12 months' });
    state.history.forEach((m, i) => {
      const x = pad + i * slot;
      for (const [k, cls, off] of [['income', 'bar-in', 0], ['expense', 'bar-out', bar + 2]]) {
        const v = Math.round((m[k] / max) * (hgt - 10));
        const rect = svg('rect', { x: x + off, y: hgt - v, width: bar, height: Math.max(v, m[k] ? 1 : 0), rx: 2, class: cls });
        rect.append(svg('title', {}, `${m.month} ${k === 'income' ? 'income' : 'expenses'}: ${money(m[k], s())}`));
        root.append(rect);
      }
      const label = svg('text', { x: x + bar, y: hgt + 16, 'text-anchor': 'middle', class: m.month === month ? 'axis on' : 'axis' });
      label.textContent = new Date(`${m.month}-01T00:00`).toLocaleDateString('en-US', { month: 'short' });
      root.append(label);
    });
    root.append(svg('line', { x1: pad, x2: w, y1: hgt, y2: hgt, class: 'base' }));
    return root;
  }

  function draw() {
    const cur = s();
    const used = state.budget_total ? Math.round(100 * state.budgets.reduce((a, b) => a + Math.min(b.spent, b.cents), 0) / state.budget_total) : null;
    const maxCat = Math.max(1, ...state.by_category.map(([, v]) => v));
    fill(box,
      h('div', { class: 'row' },
        select(state.months.map((m) => [m, new Date(`${m}-01T00:00`).toLocaleDateString('en-US', { month: 'long', year: 'numeric' })]), month,
          { 'aria-label': 'Month', onchange: (e) => reload(() => call('finance', { month: e.target.value })) }),
        h('span', { class: 'mono faint grow' }, `${state.count} entries in total · amounts in ${cur.currency} (change in Settings)`),
        cur.hide_amounts && h('button', { class: 'btn small', onclick: () => { shown.amounts = !shown.amounts; draw(); } },
          icon(shown.amounts ? 'visibility_off' : 'visibility'), shown.amounts ? 'Hide amounts' : 'Show amounts')),
      h('div', { class: 'stat-row' },
        h('div', { class: 'stat' }, icon('south_west'), h('div', {}, h('strong', { class: 'good' }, money(state.income, cur)), h('span', { class: 'mono soft' }, 'Income'))),
        h('div', { class: 'stat' }, icon('north_east'), h('div', {}, h('strong', { class: 'bad' }, money(state.expense, cur)), h('span', { class: 'mono soft' }, 'Expenses'))),
        h('div', { class: 'stat' }, icon('account_balance'), h('div', {}, h('strong', { class: state.net >= 0 ? 'good' : 'bad' }, money(state.net, cur, true)), h('span', { class: 'mono soft' }, 'Net'))),
        h('div', { class: 'stat' }, icon('pie_chart'), h('div', {}, h('strong', {}, used === null ? '–' : `${used}%`), h('span', { class: 'mono soft' }, 'Budget used')))),
      h('div', { class: 'grid two' },
        h('section', { class: 'card' }, h('div', { class: 'card-head' }, h('h2', {}, icon('bar_chart'), 'Last 12 months'),
          h('span', { class: 'row mono soft' }, h('span', { class: 'key in' }), 'income', h('span', { class: 'key out' }), 'expenses')), chart()),
        h('section', { class: 'card' }, h('div', { class: 'card-head' }, h('h2', {}, icon('donut_small'), 'Spending by category')),
          state.by_category.length ? h('div', { class: 'stack', style: { gap: '8px' } }, state.by_category.map(([c, v]) => h('div', { class: 'cat-row' },
            h('span', { class: 'clip' }, c || 'No category'), h('div', { class: 'cat-bar' }, h('span', { style: { width: `${Math.round(100 * v / maxCat)}%` } })),
            h('span', { class: 'mono' }, money(v, cur))))) : h('p', { class: 'soft' }, 'No expenses this month.'))),
      h('div', { class: 'grid two' },
        h('section', { class: 'card' }, h('div', { class: 'card-head' }, h('h2', {}, icon('savings'), 'Budgets'), h('button', { class: 'btn small', onclick: () => editBudget({}) }, icon('add'), 'Budget')),
          state.budgets.length ? h('div', { class: 'stack' }, state.budgets.map((b) => {
            const pct = Math.round(100 * b.spent / b.cents);
            return h('button', { type: 'button', class: 'budget', onclick: () => editBudget(b) },
              h('div', { class: 'spread' }, h('strong', {}, b.category), h('span', { class: `mono ${pct > 100 ? 'bad' : pct > 85 ? 'warm' : 'soft'}` }, `${money(b.spent, cur)} / ${money(b.cents, cur)}`)),
              h('div', { class: pct > 100 ? 'over' : '' }, progressBar(pct, `${b.category} budget`)));
          })) : h('p', { class: 'soft' }, 'Set a monthly limit for a category to see how much is left.')),
        h('section', { class: 'card' }, h('div', { class: 'card-head' }, h('h2', {}, icon('flag'), 'Savings goals'), h('button', { class: 'btn small', onclick: () => editGoal({}) }, icon('add'), 'Goal')),
          state.goals.length ? h('div', { class: 'stack' }, state.goals.map((g) => {
            const pct = Math.round(100 * g.saved_cents / g.target_cents);
            return h('div', { class: 'stack', style: { gap: '6px' } },
              h('div', { class: 'spread' }, h('button', { type: 'button', class: 'task-title', onclick: () => editGoal(g) }, g.name),
                h('span', { class: 'mono soft' }, `${money(g.saved_cents, cur)} / ${money(g.target_cents, cur)}${g.day ? ` · by ${shortDate(g.day, cur)}` : ''}`)),
              progressBar(pct, `${g.name} saved`),
              h('div', { class: 'row' }, h('button', { class: 'btn small', onclick: () => moveMoney(g, false) }, icon('add'), 'Add'),
                h('button', { class: 'btn ghost small', onclick: () => moveMoney(g, true) }, icon('remove'), 'Take'), h('span', { class: 'mono soft' }, `${pct}%`)));
          })) : h('p', { class: 'soft' }, 'Save towards something: a target, what you have and an optional date.'))),
      h('section', { class: 'card' }, h('div', { class: 'card-head' }, h('h2', {}, icon('receipt_long'), 'Entries this month'),
        h('button', { class: 'btn small', onclick: () => editTx({ kind: 'expense', day: month === today().slice(0, 7) ? today() : `${month}-01` }) }, icon('add'), 'Entry')),
        state.transactions.length ? h('table', { class: 'list' },
          h('thead', {}, h('tr', {}, ['Date', 'Note', 'Category', 'Source', 'Amount'].map((x) => h('th', { class: x === 'Amount' ? 'amount' : null }, x)))),
          h('tbody', {}, state.transactions.map((t) => h('tr', { class: 'clickable', tabindex: 0, onclick: () => editTx(t), onkeydown: (e) => { if (e.key === 'Enter') editTx(t); } },
            h('td', { class: 'mono' }, shortDate(t.day, cur)), h('td', {}, t.note || h('span', { class: 'faint' }, '—')), h('td', { class: 'soft' }, t.category),
            h('td', {}, h('span', { class: `chip ${SOURCE[t.source][1]}` }, SOURCE[t.source][0])),
            h('td', { class: `mono amount ${t.kind === 'income' ? 'good' : ''}` }, money(t.kind === 'income' ? t.cents : -t.cents, cur, true))))))
          : h('p', { class: 'soft' }, 'No entries this month. Add one, set up a repeating payment or import your bank’s CSV export.')),
      h('section', { class: 'card' }, h('div', { class: 'card-head' }, h('h2', {}, icon('event_repeat'), 'Repeating payments'), h('button', { class: 'btn small', onclick: () => editRepeating({}) }, icon('add'), 'Repeating')),
        state.recurring.length ? h('table', { class: 'list' }, h('tbody', {}, state.recurring.map((r) => h('tr', { class: 'clickable', onclick: () => editRepeating(r) },
          h('td', {}, r.note || r.category || 'Repeating'), h('td', { class: 'soft' }, r.repeat), h('td', { class: 'soft' }, r.category),
          h('td', { class: `mono amount ${r.kind === 'income' ? 'good' : ''}` }, money(r.kind === 'income' ? r.cents : -r.cents, cur, true))))))
          : h('p', { class: 'soft' }, 'Rent, salary, subscriptions: entered automatically on their dates.')),
      h('p', { class: 'mono faint' }, 'Entries are marked: Manual (typed in), Repeating (entered by a repeating payment) or Imported (from a CSV file). Your financial data stays in TempestHome’s database on this computer.'));
  }

  draw();
  return () => { shown.amounts = false; };
}
