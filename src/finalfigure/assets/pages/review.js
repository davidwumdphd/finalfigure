// The server owns every rule and all geometry. This page shows the state it was last
// given, sends one edit at a time, and draws again from the answer.
const $ = id => document.getElementById(id);
const stage = $('ff-stage');
const figure = $('ff-figure');
const TABS = ['figure', 'style', 'labels'];
const PX_PER_PT = 4 / 3;
const DRAG_THRESHOLD_PX = 2;

let state = null;
let busy = false;
let selected = null;
let drag = null;
let zoom = 1;
let userZoom = false;
let pageOrder = [];
// The panel whose style is edited, or '' for the page's defaults.
let styleTarget = '';

const fmt = value => String(Math.round(value * 1000) / 1000);
// Scaling to and from percent adds binary noise, such as 7.000000000000001.
const tidy = value => Number.parseFloat(value.toPrecision(15));

function element(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

function button(label, className, onClick) {
  const node = element('button', className, label);
  node.type = 'button';
  node.addEventListener('click', onClick);
  return node;
}

function setStatus(node, text, kind = '') {
  node.textContent = text;
  node.className = 'status ' + kind;
}

/** Send one edit, and show the document that comes back. */
async function request(route, body, saved) {
  busy = true;
  render();
  try {
    const response = await fetch(route, {
      method: 'POST',
      headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({revision: state.revision, ...body}),
    });
    if (!response.ok) throw new Error(await response.text());
    const view = await response.json();
    saved?.();
    show(view);
  } finally {
    busy = false;
    render();
  }
}

/** Save the drawing on this page as a file. Another tab or a script may have changed it since. */
async function download(link) {
  const note = $('ff-download-status');
  setStatus(note, '');
  try {
    const response = await fetch(link.href);
    if (!response.ok) throw new Error(await response.text());
    const file = element('a');
    file.href = URL.createObjectURL(await response.blob());
    file.download = 'figure.' + link.dataset.kind;
    file.click();
    setTimeout(() => URL.revokeObjectURL(file.href), 60000);
  } catch (error) {
    setStatus(note, error.message, 'err');
  }
}

// --- forms that save as they are edited ---------------------------------------

/** A caption and its control. The type is one of an input's, or list or select. */
function makeField(id, label, type, {wide = false, options = []} = {}) {
  const row = element('div', 'settings-field' + (wide ? ' wide' : '') + (type === 'checkbox' ? ' check' : ''));
  const caption = element('label', '', label);
  const input = element(type === 'select' ? 'select' : 'input');
  caption.htmlFor = input.id = id;
  if (type === 'number') { input.type = 'number'; input.step = 'any'; input.placeholder = 'Mixed'; }
  if (type === 'checkbox') input.type = 'checkbox';
  if (type === 'list') { input.inputMode = 'decimal'; input.placeholder = 'Comma-separated positions'; }
  for (const [value, name] of options) input.add(new Option(name, value));
  row.append(...(type === 'checkbox' ? [input, caption] : [caption, input]));
  return {row, caption, input};
}

class Form {
  constructor(id, route) {
    this.id = id;
    this.route = route;
    this.form = $(id + '-form');
    this.fields = $(id + '-fields');
    this.status = $(id + '-status');
    this.discard = $(id + '-discard');
    this.inputs = new Map();
    this.captions = new Map();
    this.formats = {x: 'number', y: 'number'};
    // Changed settings not saved yet, each with the function that reads its value.
    this.pending = new Map();
    // The revision the fields show. Null makes the next render fill them again.
    this.shown = null;
    this.saving = false;
    this.form.addEventListener('submit', event => {
      event.preventDefault();
      this.save();
    });
    this.discard.addEventListener('click', () => {
      clearTimeout(this.timer);
      // Safari leaves the focus in the field, which would then keep its text.
      this.discard.focus();
      this.pending.clear();
      this.shown = null;
      setStatus(this.status, 'Unsaved changes reverted.');
      render();
    });
  }

  get dirty() { return this.pending.size > 0; }

  addField([key, label, type, more]) {
    const {row, caption, input} = makeField(this.id + '-' + key, label, type, more);
    this.inputs.set(key, input);
    this.captions.set(key, caption);
    const typed = type === 'number' || type === 'text' || type === 'list';
    input.addEventListener('input', () => {
      if (key.endsWith('_tick_format')) this.setFormat(key[0], input.value);
      this.edit([key], typed ? 200 : 0);
    });
    return row;
  }

  edit(keys, delay) {
    this.change(keys.map(key => [key, () => this.read(key)]), delay);
  }

  /** Save each [key, read] after a delay, unless another change comes first. */
  change(edits, delay) {
    for (const [key, read] of edits) this.pending.set(key, read);
    setStatus(this.status, 'Updating...');
    render();
    this.schedule(delay);
  }

  schedule(delay) {
    clearTimeout(this.timer);
    this.timer = setTimeout(() => this.save(), delay);
  }

  factor(key) {
    return /^[xy]_(min|max|ticks)$/.test(key) && this.formats[key[0]] === 'percent' ? 100 : 1;
  }

  /** Show an axis's limits and ticks in percent, or as plain numbers. */
  setFormat(axis, format) {
    const keys = ['min', 'max', 'ticks'].map(part => axis + '_' + part);
    const before = this.factor(keys[0]);
    this.formats[axis] = format;
    const after = this.factor(keys[0]);
    if (before === after) return;
    for (const key of keys) {
      const input = this.inputs.get(key);
      const caption = this.captions.get(key);
      caption.textContent = caption.textContent.replace(' (%)', '') + (after === 100 ? ' (%)' : '');
      input.value = input.value.split(',').map(text => text.trim() && Number.isFinite(Number(text))
        ? String(tidy(Number(text) * after / before)) : text.trim()).join(', ');
    }
  }

  read(key) {
    const input = this.inputs.get(key);
    if (input.type === 'checkbox') return input.checked;
    const list = key.endsWith('_ticks');
    if (input.type !== 'number' && key !== 'columns' && !list) return input.value;
    const factor = this.factor(key);
    const numbers = (list ? input.value.split(',') : [input.value]).map(text => {
      if (!text.trim() || !Number.isFinite(Number(text))) {
        throw new Error(list ? 'Enter tick positions as numbers separated by commas.'
          : 'Complete the value. The last valid drawing is still shown.');
      }
      return factor === 1 ? Number(text) : tidy(Number(text) / factor);
    });
    return list ? numbers : numbers[0];
  }

  /** Fill the fields from the saved values, unless they hold changes. */
  fill(values, fonts) {
    if (this.shown === state.revision) return;
    this.shown = state.revision;
    if (this.dirty) return;
    this.inputs.get('font')?.replaceChildren(...fonts.map(font => new Option(font.label, font.value)));
    for (const axis of ['x', 'y']) {
      const format = axis + '_tick_format';
      if (this.inputs.has(format)) this.setFormat(axis, values[format] ?? 'number');
    }
    for (const [key, input] of this.inputs) {
      // A field someone is typing in keeps its text, such as "7." or "0.50".
      if (document.activeElement === input && input.type !== 'select-one') continue;
      const value = values[key];
      const factor = this.factor(key);
      const text = item => String(tidy(item * factor));
      if (input.type === 'checkbox') input.checked = Boolean(value);
      else if (Array.isArray(value)) input.value = value.map(text).join(', ');
      else input.value = value == null ? '' : typeof value === 'number' ? text(value) : value;
    }
  }

  renderControls(available = true) {
    const blocked = (busy && !this.saving) || forms.some(form => form !== this && form.dirty);
    for (const fieldset of this.form.querySelectorAll('fieldset')) fieldset.disabled = !available || blocked;
    this.discard.disabled = busy || !this.dirty;
  }

  async save() {
    clearTimeout(this.timer);
    if (!this.dirty) return;
    if (busy || drag) { this.schedule(100); return; }
    const sent = new Map(this.pending);
    this.saving = true;
    try {
      const changes = Object.fromEntries([...sent].map(([key, read]) => [key, read()]));
      const body = this === styleForm ? {child_id: styleTarget || null, changes} : {changes};
      await request(this.route, body, () => {
        for (const [key, read] of sent) if (this.pending.get(key) === read) this.pending.delete(key);
      });
      if (!this.dirty) setStatus(this.status, 'Saved automatically.', 'ok');
    } catch (error) {
      setStatus(this.status, error.message, 'err');
    }
    this.saving = false;
    render();
    // Something changed while the request was on its way.
    if ([...this.pending].some(([key, read]) => sent.get(key) !== read)) this.schedule(0);
  }
}

const figureForm = new Form('ff-settings', 'settings');
const pageForm = new Form('ff-page', 'page-settings');
const styleForm = new Form('ff-page-style', 'page-style');
const forms = [figureForm, pageForm, styleForm];

const pendingEdits = () => busy || forms.some(form => form.dirty);

// --- figure and style settings ------------------------------------------------

const TICK_FORMATS = [['number', 'Number'], ['percent', 'Percent'], ['custom', 'Custom labels']];
const axisFields = axis => [
  [axis + '_title', 'Title', 'text', {wide: true}],
  [axis + '_tick_format', 'Tick format', 'select', {wide: true, options: TICK_FORMATS}],
  [axis + '_min', 'Minimum', 'number'],
  [axis + '_max', 'Maximum', 'number'],
  [axis + '_ticks', 'Tick positions', 'list', {wide: true}],
  [axis + '_show_ticks', 'Show ticks', 'checkbox'],
  [axis + '_show_grid', 'Show grid', 'checkbox'],
];
const TEXT = ['text', 'Text', [
  ['font', 'Font family', 'select', {wide: true}],
  ['label_size_pt', 'Annotation size (pt)', 'number'],
  ['tick_label_size_pt', 'Tick-label size (pt)', 'number'],
  ['title_size_pt', 'Axis-title size (pt)', 'number'],
]];
const X_AXIS = ['x-axis', 'X axis', axisFields('x')];
const Y_AXIS = ['y-axis', 'Y axis', axisFields('y')];
const MARKS = ['marks', 'Lines and points', [
  ['axis_width_pt', 'Axis width (pt)', 'number'],
  ['gridline_width_pt', 'Grid width (pt)', 'number'],
  ['line_width_pt', 'Plot-line width (pt)', 'number'],
  ['leader_width_pt', 'Leader width (pt)', 'number'],
  ['point_radius_pt', 'Point radius (pt)', 'number'],
]];
const CHEVRON = '<svg width="12" height="12" viewBox="0 0 12 12" aria-hidden="true"><path d="M2 4 L6 8 L10 4" fill="none" stroke="currentColor" stroke-width="1.5"/></svg>';

/** Add one section that opens and closes, and return its body. */
function addGroup(form, [id, title, fields], expanded = false) {
  const group = element('section', 'settings-group');
  const disclosure = element('div', 'settings-disclosure');
  disclosure.id = form.id + '-' + id;
  const open = next => {
    toggle.setAttribute('aria-expanded', String(next));
    disclosure.classList.toggle('open', next);
    disclosure.inert = !next;
  };
  const toggle = button('', 'settings-toggle', () => open(disclosure.inert));
  toggle.setAttribute('aria-controls', disclosure.id);
  toggle.innerHTML = '<span></span>' + CHEVRON;
  toggle.firstElementChild.textContent = title;
  open(expanded);
  const inner = element('div', 'settings-inner');
  const fieldset = element('fieldset', 'settings-fields');
  fieldset.setAttribute('aria-label', title);
  fieldset.append(...fields.map(field => form.addField(field)));
  inner.append(fieldset);
  disclosure.append(inner);
  group.append(toggle, disclosure);
  form.fields.append(group);
  return inner;
}

const RATIOS = [
  ['Square 1:1', 1, 1], ['Landscape 4:3', 4, 3], ['Landscape 3:2', 3, 2], ['Wide 16:9', 16, 9], ['Portrait 3:4', 3, 4],
];
// Selects that fill in the width, the height or both. They are not settings themselves.
const sizeSelects = [];

function sizeSelect(key, label, sizes, more) {
  const options = [['custom', 'Custom'], ...sizes.map((size, index) => [String(index), size.label])];
  const {row, input} = makeField('ff-settings-' + key, label, 'select', {...more, options});
  input.addEventListener('input', () => {
    const {label: _, ...size} = sizes[input.value] ?? {};
    for (const [name, value] of Object.entries(size)) figureForm.inputs.get(name).value = String(value);
    if (input.value !== 'custom') figureForm.edit(Object.keys(size), 0);
    else figureForm.inputs.get(key === 'height_preset' ? 'height_in' : 'width_in').focus();
  });
  sizeSelects.push({input, sizes});
  return row;
}

function buildFigureForm({width, height}) {
  const size = addGroup(figureForm, ['size', 'Panel size', [
    ['width_in', 'Width (in)', 'number'], ['height_in', 'Height (in)', 'number'],
  ]], true);
  const templates = width.flatMap(({value, label}) => RATIOS.map(([name, x, y]) => ({
    width_in: value,
    height_in: value * y / x,
    label: label.split(' · ')[0] + ' width · ' + name + ' · ' + fmt(value) + ' × ' + fmt(value * y / x) + ' in',
  })));
  size.firstElementChild.prepend(
    sizeSelect('size_template', 'Size template', templates, {wide: true}),
    sizeSelect('width_preset', 'Width preset', width.map(({value, label}) => ({width_in: value, label}))),
    sizeSelect('height_preset', 'Height preset', height.map(({value, label}) => ({height_in: value, label}))),
  );
  size.prepend($('ff-size-context').content);
  addGroup(figureForm, TEXT, true);
  addGroup(figureForm, X_AXIS);
  addGroup(figureForm, Y_AXIS);
  addGroup(figureForm, MARKS);
}

function renderFigureForm() {
  const {available, reason, values, font_options} = state.settings;
  figureForm.form.hidden = !available;
  $('ff-settings-unavailable').hidden = !reason;
  $('ff-settings-unavailable').textContent = reason;
  if (!available) return;
  figureForm.fill(values, font_options);
  for (const {input, sizes} of sizeSelects) {
    const match = sizes.findIndex(({label, ...size}) => Object.entries(size).every(
      ([key, value]) => Math.abs(figureForm.inputs.get(key).value - value) < 1e-10));
    input.value = match < 0 ? 'custom' : String(match);
  }
  const {width_in: width, height_in: height} = values;
  const size = fmt(width) + ' × ' + fmt(height) + ' in';
  $('ff-size-rect').setAttribute('width', String(width * 72));
  $('ff-size-rect').setAttribute('height', String(height * 72));
  $('ff-size-summary').textContent = size;
  $('ff-size-paper').setAttribute('aria-label', 'Saved panel, ' + size + ', on a Letter page with one-inch margins');
  $('ff-size-fit').textContent = width > 6.5 || height > 9
    ? 'Larger than the usable page area.' : 'Within the 6.5 × 9 in usable area.';
  figureForm.renderControls();
}

// Each size on the style form says where its value comes from, and can be cleared.
const styleNotes = new Map();
let axisGroups = [];

function buildStyleForm() {
  addGroup(styleForm, TEXT, true);
  axisGroups = [X_AXIS, Y_AXIS].map(axis => addGroup(styleForm, axis).closest('section'));
  addGroup(styleForm, MARKS, true);
  for (const [key, input] of styleForm.inputs) {
    if (!key.endsWith('_pt')) continue;
    const note = element('span', 'style-inheritance');
    const clear = button('', 'minibtn style-reset', () => styleForm.change([[key, () => null]], 0));
    input.parentElement.append(note, clear);
    styleNotes.set(key, {note, clear});
  }
}

function renderStyleForm() {
  const style = state.page_style;
  $('ff-style-tab').hidden = !style.available;
  if (!style.available) return;
  if (!style.panels.some(panel => panel.id === styleTarget)) styleTarget = '';
  const target = style.panels.find(panel => panel.id === styleTarget) ?? style;
  const scope = $('ff-page-style-scope');
  scope.replaceChildren(new Option('Page defaults', ''),
    ...style.panels.map(panel => new Option(panelTitle(panel.id), panel.id)));
  scope.value = styleTarget;
  scope.disabled = busy || styleForm.dirty;
  styleForm.fill(target.values, style.font_options);
  $('ff-page-style-hint').textContent = target.reason ?? (styleTarget
    ? 'Sizes marked Panel override stay independent. Use page value to follow the page. Axis settings apply only to this panel.'
    : 'Defaults apply across the page. Panel overrides stay independent. Font family is shared; choose a panel to edit its axes.');
  styleForm.renderControls(!target.reason);
  for (const group of axisGroups) group.hidden = !styleTarget;
  styleForm.inputs.get('font').parentElement.hidden = Boolean(styleTarget);
  for (const [key, {note, clear}] of styleNotes) {
    const own = target.overrides.includes(key);
    const onPage = style.overrides.includes(key);
    const count = style.panels.filter(panel => panel.overrides.includes(key)).length;
    if (styleTarget) note.textContent = own ? 'Panel override' : onPage ? 'Follows page' : 'Authored value';
    else if (!own) note.textContent = 'Set a page default';
    else if (count) note.textContent = count + (count === 1 ? ' panel has an override' : ' panels have overrides');
    else note.textContent = 'All panels follow this value';
    clear.textContent = styleTarget && onPage ? 'Use page value' : 'Use authored value';
    clear.setAttribute('aria-label', clear.textContent + ' for ' + styleForm.captions.get(key).textContent.toLowerCase());
    clear.disabled = !own || busy || styleForm.dirty;
  }
}

// --- page layout and panels ---------------------------------------------------

const PAGE_FIELDS = [
  ['columns', 'Columns', 'select', {options: [['1', 'One column'], ['2', 'Two columns'], ['3', 'Three columns']]}],
  ['panel_letters', 'Panel labels', 'select', {options: [['A', 'A, B, C'], ['a', 'a, b, c'], ['1', '1, 2, 3'], ['none', 'None']]}],
  ['width_in', 'Page width (in)', 'number'],
  ['height_in', 'Page height (in)', 'number'],
  ['margin_in', 'Margins (in)', 'number'],
  ['panel_height_in', 'Panel height (in)', 'number'],
  ['column_gap_in', 'Column gap (in)', 'number'],
  ['row_gap_in', 'Row gap (in)', 'number'],
];

const libraryPanel = id => state.panel_library?.panels.find(panel => panel.id === id);
const panelTitle = id => libraryPanel(id)?.title ?? id.replaceAll('-', ' ');

function renderPageForm() {
  const {available, values, panels} = state.page_settings;
  pageForm.form.hidden = !available;
  $('ff-figure-tab').textContent = available ? 'Page layout' : 'Figure settings';
  if (!available) return;
  pageForm.fill(values);
  if (!pageForm.pending.has('panel_order')) pageOrder = panels.map(panel => panel.id);
  $('ff-page-facts').textContent = fmt(values.width_in) + ' × ' + fmt(values.height_in) + ' in · '
    + panels.length + (panels.length === 1 ? ' panel' : ' panels');
  pageForm.renderControls();
  renderLibrary();
  $('ff-page-order').replaceChildren(...pageOrder.map((id, index) => {
    const panel = panels.find(item => item.id === id);
    const title = panelTitle(id);
    const row = element('li', 'page-panel');
    const info = element('div', 'page-panel-info');
    info.append(
      element('div', 'page-panel-name', (panel.label ? panel.label + ' · ' : '') + title),
      element('div', 'meta', 'Panel ' + (index + 1) + ' · ' + fmt(panel.width_in) + ' × ' + fmt(panel.height_in) + ' in'),
    );
    const actions = element('div', 'page-panel-actions');
    for (const [label, target] of [['Up', index - 1], ['Down', index + 1]]) {
      const move = button(label, 'minibtn', () => {
        [pageOrder[index], pageOrder[target]] = [pageOrder[target], pageOrder[index]];
        const order = [...pageOrder];
        pageForm.change([['panel_order', () => order]], 0);
      });
      move.setAttribute('aria-label', 'Move ' + title + ' ' + label.toLowerCase());
      move.disabled = busy || styleForm.dirty || !(target in pageOrder);
      actions.append(move);
    }
    if (state.panel_library?.available) {
      const remove = button('Remove', 'minibtn', () => changePanel('remove', id));
      remove.setAttribute('aria-label', 'Remove ' + title + ' from page');
      remove.disabled = pendingEdits() || pageOrder.length === 1 || !libraryPanel(id);
      remove.title = !libraryPanel(id) ? 'Add this figure to the library before removing it.'
        : pageOrder.length === 1 ? 'Keep at least one panel on the page.' : 'Keep this figure in the library';
      actions.append(remove);
    }
    row.append(info, actions);
    return row;
  }));
}

function renderLibrary() {
  const library = state.panel_library;
  $('ff-panel-library').hidden = !library;
  if (!library) return;
  const picker = $('ff-panel-picker');
  const chosen = picker.value;
  const remaining = library.panels.filter(panel => !panel.in_page);
  const none = library.panels.length ? 'All figures are on this page' : 'No saved figures';
  picker.replaceChildren(...(remaining.length ? [] : [new Option(none, '')]), ...library.panels.map(panel => {
    const option = new Option(panel.title + (panel.in_page ? ' (on page)' : ''), panel.id);
    option.disabled = panel.in_page;
    return option;
  }));
  picker.value = (remaining.find(panel => panel.id === chosen) ?? remaining[0])?.id ?? '';
  picker.disabled = $('ff-panel-add').disabled = !library.available || pendingEdits() || !remaining.length;
  $('ff-panel-library-hint').textContent = library.reason ?? (pendingEdits()
    ? 'Wait for changes to save, or revert an invalid edit, before changing panels.'
    : remaining.length ? 'Add a saved figure. A panel you remove keeps its changes until the editor closes.'
      : none + '. A panel you remove keeps its changes until the editor closes.');
}

async function changePanel(action, id) {
  if (pendingEdits() || drag) return;
  setStatus(pageForm.status, 'Updating...');
  try {
    await request('page-panels', {action, panel_id: id});
    setStatus(pageForm.status, 'Panel ' + (action === 'add' ? 'added' : 'removed') + ' and page saved.', 'ok');
  } catch (error) {
    setStatus(pageForm.status, error.message, 'err');
  }
  // The button that was pressed is gone.
  $($('ff-panel-picker').disabled ? 'ff-page-order-heading' : 'ff-panel-picker').focus({preventScroll: true});
}

// --- label positions ----------------------------------------------------------

const sameLabel = (a, b) => ['child_id', 'annotation_id', 'item_key'].every(key => a[key] === b[key]);
const isSelected = item => selected !== null && sameLabel(selected, item);
const currentItem = () => state.items.find(isSelected);
const badge = (text, kind) => element('span', 'badge ' + kind, text);
const owner = item => (item.child_id ? item.child_id + ' / ' : '');
const labelOf = el => ({
  child_id: el.getAttribute('data-ff-child-id'),
  annotation_id: el.getAttribute('data-ff-annotation-id'),
  item_key: el.getAttribute('data-ff-item-key'),
});

function select(item) {
  selected = item;
  openTab('labels');
  renderLabels();
}

function renderLabels() {
  for (const el of figure.querySelectorAll('[data-ff-item-key]')) {
    el.toggleAttribute('data-ff-selected', isSelected(labelOf(el)));
  }
  $('ff-items').replaceChildren(...state.items.map(item => {
    const row = button('', isSelected(item) ? 'item active' : 'item', () => select(item));
    row.append(element('span', 'name', owner(item) + item.item_key));
    if (item.saved) row.append(badge('saved', 'saved'));
    if (!item.editable) row.append(badge('read-only', 'readonly'));
    return row;
  }));
  $('ff-adjustments').replaceChildren(...state.adjustments.map(pin => {
    const row = element('div', 'adj');
    const head = element('div', 'head');
    head.append(element('span', 'name', pin.item_key));
    if (!pin.resolved) head.append(badge('stale', 'stale'));
    const undo = button('reset', 'minibtn', () => reset(pin));
    undo.disabled = busy;
    head.append(undo);
    row.append(head, element('div', 'meta', owner(pin) + pin.annotation_id
      + ': dx ' + fmt(pin.offset.dx_pt) + 'pt, dy ' + fmt(pin.offset.dy_pt) + 'pt'));
    return row;
  }));
  if (!state.adjustments.length) $('ff-adjustments').append(element('div', 'meta', 'Nothing saved yet.'));
  renderSelection(currentItem());
}

// The label and saved offset the two offset fields were last filled from.
let filledFrom = null;
let filledOffset = ['', ''];
const typedOffset = () => $('ff-dx').value !== filledOffset[0] || $('ff-dy').value !== filledOffset[1];

function renderSelection(item) {
  const editable = Boolean(item?.editable) && !busy;
  for (const id of ['ff-dx', 'ff-dy', 'ff-save']) $(id).disabled = !editable;
  $('ff-reset').disabled = !editable || !item.saved;
  const source = JSON.stringify([selected, item?.offset]);
  if (source !== filledFrom) {
    // An offset that was typed and refused stays in the fields.
    filledFrom = source;
    filledOffset = item ? [fmt(item.offset.dx_pt), fmt(item.offset.dy_pt)] : ['', ''];
    [$('ff-dx').value, $('ff-dy').value] = filledOffset;
  }
  if (!item) {
    $('ff-selection').replaceChildren(element('div', 'meta',
      'Click a label in the figure, or a row below, to inspect and place it.'));
    return;
  }
  $('ff-selection').replaceChildren(
    element('div', 'sel-name', item.item_key),
    element('div', 'meta', item.child_id ? 'child: ' + item.child_id : 'standalone figure'),
    element('div', 'meta', 'annotation: ' + (item.annotation_id ?? '(none)')),
    element('div', 'meta', 'anchor: ' + fmt(item.anchor.x_pt) + ', ' + fmt(item.anchor.y_pt) + ' pt'),
  );
  if (!item.editable) {
    const reason = element('div', 'meta');
    reason.append(badge('read-only', 'readonly'), ' ' + item.read_only_reason);
    $('ff-selection').append(reason);
  }
}

async function savePosition(route, item, offset, done) {
  const {child_id, annotation_id, item_key} = item;
  // The position this page shows, so the server can refuse to replace a newer one.
  const pin = state.adjustments.find(other => sameLabel(other, item));
  setStatus($('ff-status'), 'Updating ' + item_key + '...');
  try {
    await request(route, {child_id, annotation_id, item_key, expected_offset: pin?.offset ?? null, ...offset}, () => {
      if (isSelected(item)) filledFrom = null;
    });
    setStatus($('ff-status'), done, 'ok');
  } catch (error) {
    setStatus($('ff-status'), error.message, 'err');
  }
}

const save = (item, dx, dy) => savePosition('save', item, {dx_pt: dx, dy_pt: dy},
  'Saved ' + item.item_key + ' at dx ' + fmt(dx) + 'pt, dy ' + fmt(dy) + 'pt.');
const reset = item => savePosition('reset', item, {}, 'Reset ' + item.item_key + ' to automatic placement.');

figure.addEventListener('pointerdown', event => {
  const el = event.target.closest('[data-ff-item-key]');
  if (el === null) return;
  const item = labelOf(el);
  select(item);
  if (busy || el.getAttribute('data-ff-editable') !== 'translate') return;
  // Measure in the drawing's own points, from the saved offset, so the label follows
  // the pointer exactly and does not jump to it.
  const inverse = el.getScreenCTM().inverse();
  const at = ev => new DOMPoint(ev.clientX, ev.clientY).matrixTransform(inverse);
  drag = {el, item, at, origin: at(event), start: event, dx: 0, dy: 0, moved: 0};
  figure.setPointerCapture(event.pointerId);
  event.preventDefault();
});

function dragTo(event) {
  if (drag === null) return;
  const point = drag.at(event);
  drag.dx = point.x - drag.origin.x;
  drag.dy = point.y - drag.origin.y;
  drag.moved = Math.max(drag.moved, Math.hypot(event.clientX - drag.start.clientX, event.clientY - drag.start.clientY));
  drag.el.setAttribute('transform', 'translate(' + drag.dx + ',' + drag.dy + ')');
}
figure.addEventListener('pointermove', dragTo);

figure.addEventListener('pointerup', async event => {
  if (drag === null) return;
  // The pointer can be released past its last move.
  dragTo(event);
  const {el, item, dx, dy, moved} = drag;
  drag = null;
  if (moved >= DRAG_THRESHOLD_PX) {
    await save(item, Number(el.getAttribute('data-ff-dx')) + dx, Number(el.getAttribute('data-ff-dy')) + dy);
  }
  // A refused position leaves the old drawing, where the label must go back.
  el.removeAttribute('transform');
});

figure.addEventListener('pointercancel', () => {
  drag?.el.removeAttribute('transform');
  drag = null;
});

// --- the page -----------------------------------------------------------------

function openTab(name) {
  for (const which of TABS) {
    const active = which === name;
    $('ff-' + which + '-tab').setAttribute('aria-selected', String(active));
    $('ff-' + which + '-tab').tabIndex = active ? 0 : -1;
    $('ff-' + which + '-panel').classList.toggle('active', active);
    $('ff-' + which + '-panel').inert = !active;
  }
}

function render() {
  renderFigureForm();
  renderPageForm();
  renderStyleForm();
  renderLabels();
  const pending = pendingEdits();
  for (const link of document.querySelectorAll('a[download]')) {
    link.setAttribute('aria-disabled', String(pending));
    link.href = `export.${link.dataset.kind}?shown=${state.shown}`;
    link.tabIndex = pending ? -1 : 0;
    link.title = pending ? 'Wait for changes to save, or revert an invalid edit.' : 'Download saved figure';
  }
}

function setZoom(next) {
  zoom = Math.min(4, Math.max(0.1, next));
  $('ff-zoom').value = String(Math.round(zoom * 100));
  $('ff-zoom-value').textContent = zoom.toFixed(2) + 'x';
  const svg = figure.querySelector('svg');
  if (!svg) return;
  svg.style.width = svg.viewBox.baseVal.width * zoom + 'pt';
  svg.style.height = svg.viewBox.baseVal.height * zoom + 'pt';
}

function fitZoom() {
  const svg = figure.querySelector('svg');
  if (!svg) return 1;
  const box = svg.viewBox.baseVal;
  const style = getComputedStyle(stage);
  const card = 24;
  const width = stage.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight) - card;
  const height = stage.clientHeight - parseFloat(style.paddingTop) - parseFloat(style.paddingBottom) - card;
  return Math.min(width / (box.width * PX_PER_PT), height / (box.height * PX_PER_PT));
}

/** Draw the document the server returned, or say why there is no drawing. */
function show(view) {
  state = view.state;
  const error = state.resolve_error;
  if (error) figure.replaceChildren(element('p', 'status err', error));
  else figure.innerHTML = view.svg;
  setZoom(userZoom ? zoom : fitZoom());
}

for (const name of TABS) {
  $('ff-' + name + '-tab').addEventListener('click', () => openTab(name));
  $('ff-' + name + '-tab').addEventListener('keydown', event => {
    const step = {ArrowLeft: -1, ArrowRight: 1}[event.key];
    if (!step) return;
    event.preventDefault();
    const names = TABS.filter(other => !$('ff-' + other + '-tab').hidden);
    const next = names[(names.indexOf(name) + step + names.length) % names.length];
    openTab(next);
    $('ff-' + next + '-tab').focus();
  });
}
$('ff-zoom').addEventListener('input', () => {
  userZoom = true;
  setZoom(Number($('ff-zoom').value) / 100);
});
$('ff-fit').addEventListener('click', () => {
  userZoom = false;
  setZoom(fitZoom());
});
window.addEventListener('resize', () => {
  if (!userZoom) setZoom(fitZoom());
});
window.addEventListener('beforeunload', event => {
  if (forms.some(form => form.dirty) || typedOffset()) event.preventDefault();
});
for (const link of document.querySelectorAll('a[download]')) {
  link.addEventListener('click', event => {
    event.preventDefault();
    if (link.getAttribute('aria-disabled') !== 'true') download(link);
  });
}
$('ff-save').addEventListener('click', () => save(currentItem(), $('ff-dx').valueAsNumber, $('ff-dy').valueAsNumber));
$('ff-reset').addEventListener('click', () => reset(currentItem()));
$('ff-panel-add').addEventListener('click', () => changePanel('add', $('ff-panel-picker').value));
$('ff-page-style-scope').addEventListener('change', event => {
  styleTarget = event.target.value;
  styleForm.shown = null;
  setStatus(styleForm.status, '');
  render();
});

const view = JSON.parse($('ff-view').textContent);
if (view.error) {
  // Nothing can be edited until the file is repaired and the page is loaded again.
  figure.replaceChildren(element('p', 'status err', view.error));
  document.querySelector('aside').hidden = true;
  document.querySelector('.controls').hidden = true;
} else {
  show(view);
  if (state.settings.available) buildFigureForm(state.settings.size_presets);
  pageForm.fields.append(...PAGE_FIELDS.map(field => pageForm.addField(field)));
  buildStyleForm();
  for (const form of [figureForm, styleForm]) {
    // Shown for labels an author wrote, and not a choice.
    for (const axis of ['x', 'y']) form.inputs.get(axis + '_tick_format')?.options[2].toggleAttribute('disabled', true);
  }
  // A saved position that cannot be drawn is removed on the list of positions.
  if (state.resolve_error) openTab('labels');
  render();
}
