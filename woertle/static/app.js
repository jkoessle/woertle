import {shareText, summarize, typeLetter} from './stats.js';

const $ = id => document.getElementById(id);
const root = document.documentElement;
const uppercase = word => word.replaceAll('ß', 'ẞ').toUpperCase();
const labels = {correct: 'richtig', present: 'anderer Platz', absent: 'nicht enthalten oder schon vergeben'};
const priority = ['absent', 'present', 'correct'];
const dateFormat = new Intl.DateTimeFormat('de-DE', {weekday: 'long', day: 'numeric', month: 'long', timeZone: 'UTC'});
const systemTheme = matchMedia('(prefers-color-scheme: dark)');
let game, stats, clockOffset = 0;
let draft = '', busy = false, submitting = false, retry = false, refreshPending = false;
let storageAvailable = true;

function readLocal(name) {
  try {
    const value = JSON.parse(localStorage.getItem('woertle:' + name));
    if (value && typeof value === 'object' && !Array.isArray(value)) return value;
  } catch (error) {
    if (!(error instanceof SyntaxError)) storageAvailable = false;
  }
  return {};
}

function saveLocal(name, value) {
  try {
    localStorage.setItem('woertle:' + name, JSON.stringify(value));
  } catch {
    storageAvailable = false;
  }
}

const settings = readLocal('preferences');
$('theme').value = settings.theme || 'system';
$('contrast').checked = !!settings.contrast;
$('motion').checked = !!settings.motion;
function applyTheme() {
  const theme = $('theme').value;
  const dark = theme === 'dark' || (theme === 'system' && systemTheme.matches);
  root.dataset.theme = dark ? 'dark' : 'light';
  $('toggle-theme').setAttribute('aria-pressed', String(dark));
  $('toggle-theme').title = dark ? 'Hellen Modus einschalten' : 'Dunklen Modus einschalten';
  for (const id of ['contrast', 'motion']) root.toggleAttribute('data-' + id, $(id).checked);
  document.querySelector('meta[name=theme-color]').content = getComputedStyle(root).getPropertyValue('--paper').trim();
}
applyTheme();
systemTheme.addEventListener('change', applyTheme);
function savePreferences() {
  applyTheme();
  saveLocal('preferences', {theme: $('theme').value, contrast: $('contrast').checked, motion: $('motion').checked});
}
$('settings').addEventListener('change', savePreferences);
$('toggle-theme').addEventListener('click', () => {
  $('theme').value = root.dataset.theme === 'dark' ? 'light' : 'dark';
  savePreferences();
});

function element(tag, text, className) {
  const node = document.createElement(tag);
  if (text !== undefined) node.textContent = text;
  if (className) node.className = className;
  return node;
}

const rows = Array.from({length: 6}, () => {
  const row = element('div', undefined, 'row');
  row.setAttribute('role', 'group');
  for (let i = 0; i < 5; i++) row.append(element('span', '', 'tile'));
  $('board').append(row);
  return row;
});
const keys = new Map();
for (const letters of ['qwertzuiopü', 'asdfghjklöä', ['Enter', ...'yxcvbnmß', 'Backspace']]) {
  const row = element('div', undefined, 'key-row');
  for (const key of letters) {
    const button = element('button', uppercase(key), 'key');
    if (key.length > 1) {
      const enter = key === 'Enter';
      button.classList.add('action', enter ? 'submit' : 'erase');
      button.setAttribute('aria-label', enter ? 'Wort bestätigen' : 'Buchstabe löschen');
      const svg = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
      svg.classList.add('icon');
      svg.setAttribute('aria-hidden', 'true');
      button.replaceChildren(svg);
      const use = document.createElementNS(svg.namespaceURI, 'use');
      use.setAttribute('href', enter ? '#return' : '#erase');
      svg.append(use);
    }
    button.addEventListener('click', event => {
      if (event.detail) button.blur();
      handleKey(key);
    });
    row.append(button);
    keys.set(key, button);
  }
  $('keyboard').append(row);
}

function message(text, error = false) {
  $('message').textContent = text;
  $('message').classList.toggle('error', error);
}

function offerRetry(text, seconds = 0) {
  retry = true;
  refreshPending = false;
  message(text, true);
  $('keyboard').inert = true;
  const button = $('retry');
  button.hidden = false;
  button.disabled = seconds > 0;
  if (button.disabled) {
    setTimeout(() => {
      button.disabled = false;
      message(`${text} Du kannst es jetzt erneut versuchen.`, true);
    }, seconds * 1000);
  }
}

function drawDraft(pop = false) {
  const row = rows[game.rows.length];
  row.className = 'row current';
  row.setAttribute('aria-label', `Versuch ${game.rows.length + 1}: ${uppercase(draft) || 'leer'}`);
  for (let i = 0; i < 5; i++) {
    const tile = row.children[i];
    tile.textContent = uppercase(draft[i] || '');
    tile.className = 'tile';
    tile.classList.toggle('next-letter', i === draft.length);
    tile.classList.toggle('pop', pop && i === draft.length - 1);
  }
}

function drawBoard(reveal) {
  const colors = new Map();
  const playing = game.status === 'playing';
  for (const [index, row] of rows.entries()) {
    const result = game.rows[index];
    row.className = 'row';
    if (reveal && index === game.rows.length - 1) row.classList.add('reveal');
    row.setAttribute('aria-label', `Versuch ${index + 1}`);
    for (let i = 0; i < 5; i++) {
      const tile = row.children[i];
      tile.className = 'tile';
      tile.textContent = '';
      tile.removeAttribute('aria-label');
      tile.removeAttribute('role');
      if (!result) continue;
      const letter = result.guess[i];
      const feedback = result.feedback[i];
      tile.textContent = uppercase(letter);
      tile.classList.add(feedback);
      tile.setAttribute('role', 'img');
      tile.setAttribute('aria-label', `${uppercase(letter)}: ${labels[feedback]}`);
      if (priority.indexOf(feedback) > priority.indexOf(colors.get(letter))) colors.set(letter, feedback);
    }
  }
  for (const [key, button] of keys) {
    if (key.length > 1) continue;
    const color = colors.get(key);
    button.className = color ? `key ${color}` : 'key';
    button.setAttribute('aria-label', uppercase(key) + (color ? `: ${labels[color]}` : ''));
  }
  $('keyboard').hidden = !playing;
  for (const button of document.querySelectorAll('[data-open=result]')) button.hidden = playing;
  if (playing) drawDraft();
}

function recordResult() {
  const history = readLocal('history');
  if (game.status !== 'playing' && !Object.hasOwn(history, game.date)) {
    history[game.date] = game.status === 'won' ? game.rows.length : 0;
    saveLocal('history', history);
  }
  stats = summarize(history, game.date);
  const metrics = [['Gespielt', stats.played], ['Gewonnen', `${stats.percent} %`], ['Serie', stats.streak], ['Rekord', stats.best]];
  $('metrics').replaceChildren();
  for (const [name, value] of metrics) {
    const metric = element('div', name);
    metric.prepend(element('strong', value));
    $('metrics').append(metric);
  }
  $('distribution').replaceChildren();
  for (const [i, count] of stats.distribution.entries()) {
    const bar = element('div', i + 1, 'bar');
    const meter = element('meter');
    meter.max = Math.max(1, ...stats.distribution);
    meter.value = count;
    meter.setAttribute('aria-label', `Gewonnen in ${i + 1} Versuchen`);
    bar.append(meter, String(count));
    $('distribution').append(bar);
  }
  $('stats-note').textContent = !storageAvailable ? 'Der Browser blockiert das Speichern deiner Statistik.'
    : stats.played ? 'Abgeschlossene Rätsel auf diesem Gerät. Eine Niederlage oder ein verpasster Tag beendet die Serie.'
    : 'Dein erstes Ergebnis erscheint hier, sobald du ein Rätsel beendet hast.';
}

function showDialog(id) {
  const current = document.querySelector('dialog[open]');
  if (current) current.close();
  $(id).showModal();
}
for (const button of document.querySelectorAll('[data-open]')) {
  button.addEventListener('click', () => showDialog(button.dataset.open));
}
for (const dialog of document.querySelectorAll('dialog')) {
  dialog.querySelectorAll('[data-close]').forEach(button => button.addEventListener('click', () => dialog.close()));
  dialog.addEventListener('click', event => {
    if (event.target !== dialog) return;
    const rect = dialog.getBoundingClientRect();
    if (event.clientX < rect.left || event.clientX > rect.right || event.clientY < rect.top || event.clientY > rect.bottom) dialog.close();
  });
}

function fillResult() {
  const won = game.status === 'won';
  const entry = game.entry;
  const turns = game.rows.length;
  $('result-title').textContent = won ? 'Geschafft!' : 'Knapp daneben!';
  $('result-count').textContent = `Wörtle #${game.number} · ${turns} ${turns === 1 ? 'Versuch' : 'Versuche'}`;
  $('noun').textContent = `${entry.article} ${entry.word[0].toUpperCase()}${entry.word.slice(1)}`;
  if (entry.plural) $('noun').append(element('small', ` · die ${entry.plural}`));
  $('definition').textContent = entry.definition;
  $('example').textContent = `„${entry.example}“`;
  $('summary').textContent = `Statistik · ${stats.streak} ${stats.streak === 1 ? 'Tag' : 'Tage'} in Folge`;
  $('share-status').textContent = '';
  $('copy').hidden = true;
  tick();
}

$('share').addEventListener('click', async () => {
  const text = shareText(game, location.origin + '/');
  if (navigator.share) {
    try {
      await navigator.share({text});
      return;
    } catch (error) {
      if (error.name === 'AbortError') return;
    }
  }
  try {
    await navigator.clipboard.writeText(text);
    $('share-status').textContent = 'Ergebnis kopiert!';
  } catch {
    $('share-status').textContent = 'Markierten Text kopieren und teilen:';
    $('copy').hidden = false;
    $('copy').value = text;
    $('copy').select();
  }
});

function handleKey(key) {
  if (submitting || $('keyboard').inert || game?.status !== 'playing') return;
  if (key === 'Enter') {
    if (busy) return message('Spielstand wird aktualisiert …');
    if (draft.length < 5) return message('Noch nicht genug Buchstaben.', true);
    requestGame(draft);
    return;
  }
  const next = key === 'Backspace' ? draft.slice(0, -1) : typeLetter(draft, key);
  if (next === draft) return;
  draft = next;
  message(draft.length === 5 ? 'Mit Enter bestätigen' : '');
  drawDraft(key !== 'Backspace');
}

document.addEventListener('keydown', event => {
  if (event.ctrlKey || event.metaKey || event.altKey || event.isComposing || document.querySelector('dialog[open]')) return;
  const {key} = event;
  if (key === 'Enter' && event.target instanceof HTMLButtonElement) return;
  if (!['Enter', 'Backspace'].includes(key) && !typeLetter('', key)) return;
  event.preventDefault();
  if (event.target instanceof HTMLButtonElement) event.target.blur();
  if (!event.repeat || key === 'Backspace') handleKey(key);
});

const channel = 'BroadcastChannel' in window ? new BroadcastChannel('woertle:turn') : null;
if (channel) channel.onmessage = ({data}) => {
  if (!game || data.date !== game.date || data.turn > game.rows.length) requestGame();
};

async function fetchBoard(guess) {
  const send = () => fetch(guess ? '/guess' : '/api/game', {
    ...(guess && {method: 'POST', headers: {'Content-Type': 'application/json'},
      body: JSON.stringify({date: game.date, turn: game.rows.length, guess})}),
    signal: AbortSignal.timeout(10000), cache: 'no-store',
  });
  // Serialize cookie issuance when multiple tabs open for the first time.
  const response = !guess && navigator.locks
    ? await navigator.locks.request('woertle:session', send) : await send();
  const {status} = response;
  if (status === 429 || status >= 500) {
    return {status, delay: Number(response.headers.get('Retry-After'))};
  }
  return {status, data: await response.json()};
}

async function requestGame(guess) {
  // Focus, connectivity, other tabs and the reset clock share one retry gate.
  if ($('retry').disabled) return;
  if (busy) {
    if (!guess) refreshPending = true;
    return;
  }
  busy = true;
  submitting = Boolean(guess);
  retry = false;
  $('retry').hidden = true;
  if (guess) message('Wort wird geprüft …');
  try {
    let response, conflict;
    try {
      response = await fetchBoard(guess);
      if (response.status === 409) {
        conflict = response.data.error;
        response = await fetchBoard();
      }
    } catch {
      return offerRetry('Keine Verbindung zum Spiel.');
    }
    const {status, data, delay} = response;
    if (status === 429) return offerRetry('Zu viele Anfragen.', delay);
    if (status >= 500) return offerRetry('Das Spiel ist gerade nicht verfügbar.', delay);
    if (status !== 200) {
      if (guess && !conflict) return message(data.error, true);
      return offerRetry(data.error);
    }
    $('keyboard').inert = false;
    clockOffset = Date.parse(data.serverTime) - Date.now();
    const newDay = game && game.date !== data.date;
    const changed = !game || newDay || data.rows.length !== game.rows.length;
    const advanced = game && !newDay && data.rows.length > game.rows.length;
    if (newDay) {
      $('result').close();
      $('feedback').textContent = '';
    }
    if (newDay || (advanced && data.rows.some(row => row.guess === draft))) draft = '';
    game = data;
    recordResult();
    $('number').textContent = `Rätsel #${game.number}`;
    $('date').dateTime = game.date;
    $('date').textContent = dateFormat.format(new Date(game.date));
    const accepted = guess && !conflict;
    drawBoard(accepted);
    if (advanced) {
      const row = game.rows.at(-1);
      $('feedback').textContent = row.feedback.map((value, i) => `${uppercase(row.guess[i])}: ${labels[value]}`).join('. ');
      channel?.postMessage({date: game.date, turn: game.rows.length});
    }
    if (conflict && !changed) return message(conflict, true);
    if (game.status !== 'playing') {
      message(`Das Wort des Tages: ${uppercase(game.entry.word)}`);
      fillResult();
      if (changed) {
        if (accepted) await Promise.all(rows[game.rows.length - 1].getAnimations({subtree: true}).map(a => a.finished.catch(() => {})));
        if (!document.querySelector('dialog[open]')) {
          $('show-result').focus({preventScroll: true});
          showDialog('result');
        }
      }
    } else {
      message(newDay ? 'Ein neues Rätsel ist da!' : !game.rows.length ? 'Fünf Buchstaben. Sechs Versuche.' : `Versuch ${game.rows.length + 1} von 6`);
    }
  } finally {
    busy = false;
    submitting = false;
    if (refreshPending) {
      refreshPending = false;
      requestGame();
    }
  }
}

function tick() {
  if (!game) return;
  const seconds = Math.ceil((Date.parse(game.resetAt) - Date.now() - clockOffset) / 1000);
  if (seconds <= 0) {
    if (!busy && !retry) requestGame();
    return;
  }
  if (game.status !== 'playing') {
    $('countdown').textContent = [Math.floor(seconds / 3600), Math.floor(seconds / 60) % 60, seconds % 60]
      .map(value => String(value).padStart(2, '0')).join(':');
  }
}
$('retry').addEventListener('click', () => requestGame());
window.addEventListener('online', () => { if (retry) requestGame(); });
document.addEventListener('visibilitychange', () => { if (!document.hidden) requestGame(); });
setInterval(tick, 1000);
requestGame();
if ('serviceWorker' in navigator) navigator.serviceWorker.register('/sw.js');
