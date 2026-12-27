import AxeBuilder from '@axe-core/playwright';
import { expect, test } from '@playwright/test';
import { openGame, row, submit } from './play.mjs';

async function checkAccessibility(page) {
  // Check the scored tiles, not a random frame of the reveal animation.
  await page.evaluate(() => Promise.all(document.getAnimations().map(a => a.finished)));
  const results = await new AxeBuilder({ page }).analyze();
  expect(results.violations).toEqual([]);
}

test('keyboard play survives reload, wins and shares without revealing words', async ({ page, context }) => {
  await context.grantPermissions(['clipboard-read', 'clipboard-write']);
  await openGame(page);
  await submit(page, 'allee');
  await expect(row(page, 1).getByRole('img')).toHaveCount(5);
  await page.reload();
  await expect(row(page, 1)).toHaveText('ALLEE');
  await expect(row(page, 1).getByRole('img', { name: 'A: richtig' })).toBeVisible();
  await checkAccessibility(page);

  await submit(page, 'apfel');
  await expect(page.getByRole('dialog')).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Geschafft!' })).toBeVisible();
  await expect(page.locator('#noun')).toContainText('der Apfel');
  await checkAccessibility(page);
  await page.getByRole('button', { name: 'Ergebnis teilen' }).click();
  await expect(page.locator('#share-status')).toContainText(/kopiert/i);
  const shared = await page.evaluate(() => navigator.clipboard.readText());
  expect(shared).toMatch(/^wörtle #\d+ · 2\/6/);
  expect(shared).toContain(page.url());
  expect(shared).not.toMatch(/allee|apfel|äpfel/i);
});

test('guide and privacy settings are keyboard accessible and restore focus', async ({ page }) => {
  await openGame(page);
  const guide = page.getByRole('button', { name: 'Spielanleitung' });
  await page.keyboard.press('Tab');
  await expect(guide).toBeFocused();
  await page.keyboard.press('Enter');
  await expect(page.getByRole('dialog')).toBeVisible();
  await checkAccessibility(page);
  await page.keyboard.press('Escape');
  await expect(guide).toBeFocused();

  const settings = page.getByRole('button', { name: 'Einstellungen' });
  await settings.focus();
  await page.keyboard.press('Enter');
  const privacy = page.getByText('Datenschutz', { exact: true });
  await privacy.press('Enter');
  await expect(page.getByRole('dialog').getByText(/Cookie/i).first()).toBeVisible();
  await checkAccessibility(page);
  await page.keyboard.press('Escape');
  await expect(settings).toBeFocused();
});

test.describe('mobile keyboard', () => {
  test.use({ hasTouch: true, isMobile: true, viewport: { width: 375, height: 812 }, colorScheme: 'dark' });

  test('touch supports umlauts, sharp S and deletion; six misses reveal the answer', async ({ page }) => {
    await openGame(page);
    const keyboard = page.locator('#keyboard');
    await keyboard.getByRole('button', { name: 'X', exact: true }).tap();
    await keyboard.getByRole('button', { name: 'Buchstabe löschen' }).tap();
    const words = ['GRÖẞE', 'BLUME', 'AMSEL', 'BIRNE', 'WOLKE', 'ALLEE'];
    for (const [index, word] of words.entries()) {
      for (const letter of word) {
        await keyboard.getByRole('button', { name: new RegExp(`^${letter}(:|$)`) }).tap();
      }
      await expect(row(page, index + 1)).toHaveText(word);
      await keyboard.getByRole('button', { name: 'Wort bestätigen' }).tap();
      if (index < words.length - 1) {
        await expect(row(page, index + 1).getByRole('img')).toHaveCount(5);
      }
      if (index === 0) await checkAccessibility(page);
    }
    await expect(page.getByRole('dialog')).toBeVisible();
    await expect(page.getByRole('heading', { name: 'Knapp daneben!' })).toBeVisible();
    await expect(page.locator('#noun')).toContainText('der Apfel');
  });
});

test('two tabs synchronize turns while keeping a different unsubmitted draft', async ({ page, context }) => {
  await openGame(page);
  const other = await context.newPage();
  await openGame(other);
  await other.keyboard.type('apf');
  await submit(page, 'allee');
  await expect(row(other, 1)).toHaveText('ALLEE');
  await expect(row(other, 2)).toHaveText('APF');
  await submit(other, 'el');
  await expect(page.getByRole('dialog')).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Geschafft!' })).toBeVisible();
});

test('offline navigation offers a way back to the saved board, not a cached game', async ({ page, context }) => {
  await openGame(page);
  await submit(page, 'allee');
  await expect(row(page, 1).getByRole('img')).toHaveCount(5);
  await page.evaluate(async () => { await navigator.serviceWorker.ready; });
  await page.reload();
  await expect(row(page, 1)).toHaveText('ALLEE');
  await context.setOffline(true);
  await page.reload();
  await expect(page).toHaveTitle('wörtle – Offline');
  await expect(page.getByText(/Du bist gerade offline\./)).toBeVisible();
  await expect(page.locator('#board')).toHaveCount(0);
  await context.setOffline(false);
  await page.getByText('Erneut versuchen', { exact: true }).click();
  await expect(row(page, 1)).toHaveText('ALLEE');
});
