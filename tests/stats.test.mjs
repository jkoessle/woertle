import test from 'node:test';
import assert from 'node:assert/strict';
import { summarize, shareText, typeLetter } from '../woertle/static/stats.js';

test('a missed day and a loss break streaks; a pending day does not', () => {
  const history = {'2026-03-26': 2, '2026-03-27': 3, '2026-03-28': 3, '2026-03-29': 0, '2026-03-30': 6};
  assert.deepEqual(summarize(history, '2026-03-31'), {
    played: 5, percent: 80, streak: 1, best: 3, distribution: [0, 1, 2, 0, 0, 1],
  });
  assert.equal(summarize(history, '2026-04-01').streak, 0);
  assert.equal(summarize({...history, '2026-03-31': 0}, '2026-03-31').streak, 0);
});

test('consecutive dates across a Berlin clock change count as one day each', () => {
  const history = {'2026-03-28': 6, '2026-03-29': 4, '2026-03-30': 5};
  assert.equal(summarize(history, '2026-03-30').streak, 3);
  assert.equal(summarize({}, '2026-03-30').percent, 0);
});

test('sharing never includes guesses, solution or dictionary prose', () => {
  const game = {number: 47, status: 'lost', entry: {word: 'apfel'}, rows: [
    {guess: 'allee', feedback: ['correct', 'present', 'absent', 'correct', 'absent']},
  ]};
  const text = shareText(game, 'https://example.org/');
  assert.match(text, /#47 · X\/6/);
  assert.match(text, /🟩🟨⬛🟩⬛/);
  assert.doesNotMatch(text, /apfel|allee/i);
});

test('German letters occupy a single slot and the cursor cannot leave the row', () => {
  assert.equal(typeLetter('grü', 'ẞ'), 'grüß');
  assert.equal(typeLetter('größ', 'E'), 'größe');
  assert.equal(typeLetter('größe', 'x'), 'größe');
  assert.equal(typeLetter('abc', 'ArrowUp'), 'abc');
  assert.equal(typeLetter('abc', '1'), 'abc');
});
