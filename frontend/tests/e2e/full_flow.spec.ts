import { expect, test } from '@playwright/test';

test('end-to-end: login -> dashboard shows data -> run optimization -> see compared results', async ({
  page,
}) => {
  await page.goto('/login');
  await page.getByPlaceholder('operator@company.com').fill('demo-admin@voltiq.local');
  await page.getByPlaceholder('••••••••').fill('DemoPass123!');
  await page.locator('form').getByRole('button', { name: 'Sign In' }).click();

  // 1. Dashboard loads real computed KPIs from seeded Firestore records
  await expect(page).toHaveURL(/\/dashboard/);
  await expect(page.getByText('Operations Dashboard')).toBeVisible();
  await expect(page.getByText(/Chargers Active \/ Total/)).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText(/2 EVs/)).toBeVisible({ timeout: 15_000 });

  // 2. Navigate to Optimization Lab and trigger a new multi-solver comparison
  await page.getByRole('link', { name: 'Optimization Lab', exact: true }).click();
  await expect(page).toHaveURL(/\/optimization/);

  const createResponsePromise = page.waitForResponse(
    (resp) =>
      resp.url().includes('/api/v1/optimization/runs') &&
      resp.request().method() === 'POST',
  );
  await page.getByRole('button', { name: 'Run Comparison' }).click();
  const createResponse = await createResponsePromise;
  expect(createResponse.status()).toBe(202);
  const createdJson = (await createResponse.json()) as { data: { runId: string } };
  const runId = createdJson.data.runId;

  // 3. Wait specifically for this new run to complete and verify compared solver results
  await expect(page.getByText(new RegExp(`Run ${runId}\\s*·\\s*Status:\\s*COMPLETED`))).toBeVisible({
    timeout: 60_000,
  });
  await expect(page.getByRole('cell', { name: 'greedy_edf' })).toBeVisible();
  await expect(page.getByRole('cell', { name: 'milp_highs' })).toBeVisible();
  await expect(page.getByRole('cell', { name: 'qubo_qaoa' })).toBeVisible();
  await expect(page.getByText(/SIMULATED · max \d+q/).first()).toBeVisible();

  // 4. Generate grounded explanation for the completed run
  await page.getByRole('button', { name: 'Explain Run' }).click();
  await expect(page.getByText('NUMERICALLY GROUNDED')).toBeVisible({ timeout: 15_000 });
});
