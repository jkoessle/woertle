import { expect } from '@playwright/test';

export function row(page, attempt) {
  return page.locator('#board').getByRole('group').nth(attempt - 1);
}

export async function waitForInput(page) {
  await expect(page.getByRole('region', { name: 'Bildschirmtastatur' })).toBeVisible();
}

export async function openGame(page) {
  await page.goto('/');
  await waitForInput(page);
}

export async function submit(page, letters) {
  await page.keyboard.type(letters);
  await page.keyboard.press('Enter');
}
