import { expect, test } from '@playwright/test';

test('live ESP32 telemetry reaches frontend dashboard and simulation stream', async ({
  page,
}) => {
  await page.goto('/login');
  await page.getByPlaceholder('operator@company.com').fill('demo-admin@voltiq.local');
  await page.getByPlaceholder('••••••••').fill('DemoPass123!');
  await page.locator('form').getByRole('button', { name: 'Sign In' }).click();

  // Dashboard loads computed live KPIs from Firestore telemetry
  await expect(page).toHaveURL(/\/dashboard/);
  await expect(page.getByText('Operations Dashboard')).toBeVisible();
  await expect(page.getByText(/Live Power:\s*[1-9]\d*\.\d+\s*kW/)).toBeVisible({
    timeout: 15_000,
  });

  // Simulation & Live page displays ingested ST-01 telemetry packets with SIMULATED badge
  await page.getByRole('link', { name: 'Simulation & Live' }).click();
  await expect(page).toHaveURL(/\/simulation/);
  await expect(page.getByText('Telemetry Stream')).toBeVisible();
  await expect(page.getByRole('cell', { name: 'ST-01' }).first()).toBeVisible({
    timeout: 15_000,
  });
  await expect(page.getByText('SOURCE: SIMULATED / REPLAY').first()).toBeVisible();
});
