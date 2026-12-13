import { expect, test } from '@playwright/test';

test('dataset import flow: register new org -> import real & synthetic datasets -> run optimization -> see results', async ({
  page,
}) => {
  const uniqueEmail = `e2e-${String(Date.now())}@voltiq.local`;

  // 1. Register a brand-new user and onboard a fresh organization (starts with 0 vehicles/stations)
  await page.goto('/login');
  await page.getByRole('button', { name: 'Register', exact: true }).click();
  await page.getByPlaceholder('operator@company.com').fill(uniqueEmail);
  await page.getByPlaceholder('••••••••').fill('DemoPass123!');
  await page.getByRole('button', { name: 'Create Account' }).click();

  await expect(page.getByPlaceholder('Acme Campus EV Ops')).toBeVisible({ timeout: 15_000 });
  await page.getByPlaceholder('Acme Campus EV Ops').fill('Dataset Test Campus');
  await page.getByPlaceholder('Facility Manager').fill('E2E Operator');
  await page.getByRole('button', { name: 'Create Organization & Continue' }).click();

  await expect(page).toHaveURL(/\/dashboard/, { timeout: 15_000 });

  // 2. Navigate to Optimization Lab and import real ACN dataset with 1 click
  await page.getByRole('link', { name: 'Optimization Lab', exact: true }).click();
  await expect(page).toHaveURL(/\/optimization/);

  const acnButton = page.getByRole('button', { name: /Load ACN-Data-Static \(Office_01\)/ });
  await expect(acnButton).toBeEnabled({ timeout: 15_000 });

  const acnRespPromise = page.waitForResponse(
    (resp) =>
      resp.url().includes('/api/v1/datasets/import') && resp.request().method() === 'POST',
  );
  await acnButton.click();
  const acnResp = await acnRespPromise;
  expect(acnResp.status()).toBe(201);
  await expect(page.getByText(/Imported ACN-Data-Static/)).toBeVisible({ timeout: 15_000 });

  // 3. Load the 30-EV / 8-Charger / 30-Worker synthetic corporate scenario & verify workers appear
  const mediumBtn = page.getByRole('button', { name: /Load Medium Corporate Campus \(30 EVs\)/ });
  await expect(mediumBtn).toBeEnabled({ timeout: 15_000 });
  const medRespPromise = page.waitForResponse(
    (resp) =>
      resp.url().includes('/api/v1/datasets/import') && resp.request().method() === 'POST',
  );
  await mediumBtn.click();
  const medResp = await medRespPromise;
  expect(medResp.status()).toBe(201);
  await expect(page.getByText(/\+30 vehicles, \+8 stations, \+30 workers/)).toBeVisible({
    timeout: 15_000,
  });

  // 4. Load Small Office Fleet (10 EVs) and run full multi-solver comparison
  const smallBtn = page.getByRole('button', { name: /Load Small Office Fleet \(10 EVs\)/ });
  const smallRespPromise = page.waitForResponse(
    (resp) =>
      resp.url().includes('/api/v1/datasets/import') && resp.request().method() === 'POST',
  );
  await smallBtn.click();
  const smallResp = await smallRespPromise;
  expect(smallResp.status()).toBe(201);
  await expect(page.getByText(/\+10 vehicles, \+4 stations, \+10 workers/)).toBeVisible({
    timeout: 15_000,
  });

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

  await expect(page.getByText(new RegExp(`Run ${runId}\\s*·\\s*Status:\\s*COMPLETED`))).toBeVisible({
    timeout: 60_000,
  });
  await expect(page.getByRole('cell', { name: 'greedy_edf' })).toBeVisible();
  await expect(page.getByRole('cell', { name: 'milp_highs' })).toBeVisible();
  await expect(page.getByRole('cell', { name: 'qubo_qaoa' })).toBeVisible();

  // 5. Verify imported workers & EVs appear in Employees & EVs page
  await page.getByRole('link', { name: 'Employees & EVs', exact: true }).click();
  await expect(page).toHaveURL(/\/employees/);
  await expect(page.getByText('Employee 01')).toBeVisible({ timeout: 15_000 });
  await expect(page.getByText('WRK001')).toBeVisible();
});
