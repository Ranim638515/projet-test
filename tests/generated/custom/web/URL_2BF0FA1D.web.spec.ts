import { test, expect } from '@playwright/test';

test('Vérification de la page', async ({ page }) => {
  await page.goto('/', { waitUntil: 'domcontentloaded' });
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible();
  await expect(page.getByRole('link', { name: 'Catalogue' })).toBeVisible();
});
