const day = 86400000;

// A finished puzzle is stored once by its Berlin calendar date; 0 means lost.
export function summarize(history, today) {
  const distribution = Array(6).fill(0);
  let previous, streak = 0, best = 0, wins = 0, played = 0;
  for (const date of Object.keys(history).sort()) {
    const turns = history[date];
    const time = Date.parse(date);
    if (!Number.isInteger(turns) || turns < 0 || turns > 6 || !Number.isFinite(time) || date > today) continue;
    played++;
    if (time - previous !== day || !turns) streak = 0;
    if (turns) {
      wins++;
      distribution[turns - 1]++;
      best = Math.max(best, ++streak);
    }
    previous = time;
  }
  if (Date.parse(today) - previous > day) streak = 0;
  return {played, percent: played ? Math.round(wins * 100 / played) : 0, streak, best, distribution};
}

const squares = {correct: '🟩', present: '🟨', absent: '⬛'};

export function shareText(game, url) {
  const result = game.status === 'won' ? game.rows.length : 'X';
  const grid = game.rows.map(row => row.feedback.map(value => squares[value]).join('')).join('\n');
  return `wörtle #${game.number} · ${result}/6\n\n${grid}\n\n${url}`;
}

export function typeLetter(draft, key) {
  const letter = key.toLowerCase();
  return draft.length < 5 && /^[a-zäöüß]$/.test(letter) ? draft + letter : draft;
}
