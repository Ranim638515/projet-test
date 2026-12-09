import { test, expect } from '@playwright/test';

test.describe('Home page', () => {
  test('loads without errors and displays core UI elements', async ({ page }) => {
    // Capture console errors before navigation
    const consoleErrors: string[] = [];
    page.on('pageerror', (err) => consoleErrors.push(err.message));
    page.on('console', (msg) => {
      if (msg.type() === 'error') consoleErrors.push(msg.text());
    });

    // Navigate to the home page
    const response = await page.goto('/');
    expect(response?.status()).toBe(200);

    // Verify primary visible elements using accessible roles & names
    await expect(page.getByRole('link', { name: 'Aller au contenu' })).toBeVisible();
    await expect(page.getByRole('link', { name: 'randzmedical@outlook.com' })).toBeVisible();
    await expect(page.getByRole('link', { name: '+216 28 113 131' })).toBeVisible();

    await expect(page.getByRole('button', { name: 'Masquer la barre' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Ouvrir le menu' })).toBeVisible();

    await expect(page.getByRole('link', { name: 'RZMedical — Accueil' })).toBeVisible();

    await expect(page.getByRole('link', { name: 'Catalogue' })).toBeVisible();
    await expect(page.getByRole('link', { name: 'Nouveautés' })).toBeVisible();
    await expect(page.getByRole('link', { name: 'Promotions' })).toBeVisible();

    await expect(page.getByRole('link', { name: 'Connexion' })).toBeVisible();
    await expect(page.getByRole('button', { name: 'Panier' })).toBeVisible();

    await expect(
      page.getByRole('heading', {
        name: "L'excellence médicale, à portée de votre cabinet.",
        level: 1,
      })
    ).toBeVisible();

    await expect(page.getByRole('link', { name: 'Explorer le catalogue' })).toBeVisible();

    await expect(page.getByRole('heading', { name: 'Nouveautés', level: 2 })).toBeVisible();
    await expect(page.getByRole('link', { name: 'Voir tout' })).toBeVisible();

    // Ensure no console errors were emitted during page load
    expect(consoleErrors).toEqual([]);
  });
});
