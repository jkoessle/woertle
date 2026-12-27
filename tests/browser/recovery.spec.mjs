import { expect, test } from '@playwright/test';
import { openGame, row, submit } from './play.mjs';

// Keep network fault injection independent of the navigation service worker.
test.use({ serviceWorkers: 'block' });

async function pauseTimers(page) {
  await page.clock.install({ time: new Date('2026-01-01T10:00:00Z') });
  await page.clock.pauseAt(new Date('2026-01-01T10:01:00Z'));
}

async function refocus(page) {
  await page.evaluate(() => {
    window.dispatchEvent(new Event('focus'));
    document.dispatchEvent(new Event('visibilitychange'));
  });
}

async function retryBoard(page) {
  const retry = page.getByRole('button', { name: 'Erneut versuchen' });
  await expect(retry).toBeEnabled();
  const response = page.waitForResponse('**/api/game');
  await retry.click();
  const board = await response;
  expect(board.request().method()).toBe('GET');
  expect(board.status()).toBe(200);
  await expect(page.locator('#retry')).toBeHidden();
  await expect(row(page, 1)).toHaveAccessibleName(/^Versuch 1/);
}

function unavailable(status, error) {
  return { status, headers: { 'Retry-After': '5' }, json: { error } };
}

for (const [status, error] of [[429, 'Zu viele Anfragen.'], [503, 'Das Spiel ist gerade nicht verfügbar.']]) {
  test(`initial ${status} explains the failure and respects Retry-After`, async ({ page }) => {
    await pauseTimers(page);
    await page.route('**/api/game', route => route.fulfill(unavailable(status, error)), { times: 1 });
    await page.goto('/');
    const retry = page.locator('#retry');
    await expect(page.locator('#message')).toContainText(error);
    await expect(retry).toBeVisible();
    await expect(retry).toBeDisabled();
    await page.clock.runFor(4900);
    await expect(retry).toBeDisabled();
    await page.clock.runFor(100);
    await retryBoard(page);
    await submit(page, 'allee');
    await expect(row(page, 1).getByRole('img')).toHaveCount(5);
  });
}

test('lost connection on initial GET allows an immediate retry', async ({ page }) => {
  await page.route('**/api/game', route => route.abort('internetdisconnected'), { times: 1 });
  await page.goto('/');
  await expect(page.locator('#message')).toContainText('Keine Verbindung zum Spiel.');
  await retryBoard(page);
  await page.keyboard.type('apf');
  await expect(row(page, 1)).toHaveText('APF');
});

test('lost response after commit: retry fetches one scored row without replaying the POST', async ({ page }) => {
  await openGame(page);
  let guessPosts = 0;
  await page.route('**/guess', async route => {
    guessPosts++;
    await route.fetch(); // The real server commits before the connection drops.
    await route.abort('connectionclosed');
  });
  await submit(page, 'allee');
  await expect(page.locator('#retry')).toBeVisible();
  await retryBoard(page);
  await expect(row(page, 1)).toHaveText('ALLEE');
  await expect(page.locator('#board').getByRole('img')).toHaveCount(5);
  await expect(row(page, 2)).toHaveText('');
  await page.keyboard.type('a');
  await expect(row(page, 2)).toHaveText('A');
  expect(guessPosts).toBe(1);
});

test('when the POST never reached the server, coming online keeps the editable draft', async ({ page }) => {
  await openGame(page);
  await page.route('**/guess', route => route.abort('internetdisconnected'), { times: 1 });
  await submit(page, 'allee');
  await expect(page.locator('#retry')).toBeVisible();
  const refreshed = page.waitForResponse('**/api/game');
  await page.evaluate(() => window.dispatchEvent(new Event('online')));
  await refreshed;
  await expect(page.locator('#retry')).toBeHidden();
  await page.keyboard.press('Backspace');
  await expect(row(page, 1)).toHaveText('ALLE');
  await submit(page, 'e');
  await expect(row(page, 1).getByRole('img')).toHaveCount(5);
});

const beforeMidnight = { 'X-Test-Time': '2099-01-05T22:59:58Z' };
const nextDay = { 'X-Test-Time': '2099-01-05T23:00:00Z' };

test('Berlin midnight replaces the puzzle and clears stale input', async ({ page }) => {
  await pauseTimers(page);
  await page.setExtraHTTPHeaders(beforeMidnight);
  await openGame(page);
  await page.keyboard.type('apf');
  await expect(row(page, 1)).toHaveText('APF');
  await page.setExtraHTTPHeaders(nextDay);
  await page.clock.runFor(3000);
  await expect(page.locator('#date')).toHaveAttribute('datetime', '2099-01-06');
  await expect(row(page, 1)).toHaveText('');
});

test('cooldown: focus, reconnect and midnight cannot bypass a failed refresh deadline', async ({ page }) => {
  await pauseTimers(page);
  await page.setExtraHTTPHeaders(beforeMidnight);
  await openGame(page);
  let boardRequests = 0;
  await page.route('**/api/game', route => {
    boardRequests++;
    if (boardRequests === 1) return route.fulfill(unavailable(429, 'Zu viele Anfragen.'));
    return route.continue();
  });
  await refocus(page);
  const retry = page.locator('#retry');
  await expect(retry).toBeVisible();
  await expect(retry).toBeDisabled();
  await page.setExtraHTTPHeaders(nextDay);
  await page.clock.runFor(3000);
  await refocus(page);
  await page.evaluate(() => window.dispatchEvent(new Event('online')));
  await page.clock.runFor(1900);
  await expect(retry).toBeDisabled();
  expect(boardRequests).toBe(1);
  await page.clock.runFor(100);
  await retryBoard(page);
  await expect(page.locator('#date')).toHaveAttribute('datetime', '2099-01-06');
  expect(boardRequests).toBe(2);
});
