import { expect, test } from '@playwright/test';

test('customer can browse and filter restaurants from the home route', async ({ page }) => {
  await page.route('**/api/v1/kitchens**', async route => {
    const url = new URL(route.request().url());
    if (url.pathname.endsWith('/kitchens/32')) {
      await route.fulfill({
        status: 200,
        contentType: 'application/json',
        body: JSON.stringify({
          id: 32, brand: null, name: 'Harbor Noodles', slug: 'harbor-noodles',
          address: '9 Wharf Road', is_open: true, avg_prep_minutes: 25,
          delivery_fee: '1.00', min_order_amount: '0.00', categories: [],
        }),
      });
      return;
    }
    await route.fulfill({
      status: 200,
      contentType: 'application/json',
      body: JSON.stringify({ kitchens: [
        {
          id: 31, brand: { id: 7, name: 'Maple Table', slug: 'maple-table' },
          name: 'Maple Table Downtown', slug: 'maple-downtown', address: '1 Main Street',
          is_open: true, avg_prep_minutes: 18, delivery_fee: '2.50', min_order_amount: '10.00',
        },
        {
          id: 32, brand: null, name: 'Harbor Noodles', slug: 'harbor-noodles', address: '9 Wharf Road',
          is_open: true, avg_prep_minutes: 25, delivery_fee: '1.00', min_order_amount: '0.00',
        },
      ] }),
    });
  });

  await page.goto('/');
  await expect(page.getByRole('heading', { name: 'Restaurants near you' })).toBeVisible();
  await expect(page.getByRole('link', { name: /Maple Table Downtown/ })).toBeVisible();
  await expect(page.getByRole('link', { name: /Harbor Noodles/ })).toBeVisible();

  await page.getByRole('textbox', { name: 'Search restaurants' }).fill('Harbor');
  await expect(page.getByRole('link', { name: /Harbor Noodles/ })).toBeVisible();
  await expect(page.getByRole('link', { name: /Maple Table Downtown/ })).toHaveCount(0);

  await page.getByRole('link', { name: /Harbor Noodles/ }).click();
  await expect(page).toHaveURL(/\/kitchens\/32$/);
  await expect(page.getByRole('heading', { name: 'Harbor Noodles' })).toBeVisible();
});

