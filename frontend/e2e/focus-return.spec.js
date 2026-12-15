import { test, expect } from '@playwright/test';

test('returning to the page during a graph drag does not block navigation', async ({ browser }) => {
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();
  const graph = { states: ['Начало', 'Конец'], transitions: [{ source: 'Начало', target: 'Конец' }] };
  const project = { id: 'p1', name: 'Тест', messages: [{ role: 'assistant', content: 'Схема готова' }], specifications: [], analyst: { process_graph: graph } };
  await page.route('**/api/v1/**', async route => {
    const path = new URL(route.request().url()).pathname;
    const body = path.endsWith('/auth/me') ? { name: 'Тест', email: 'test@example.com' } : path.endsWith('/projects/p1') ? project : path.endsWith('/projects') ? [project] : {};
    await route.fulfill({ json: body });
  });
  await page.goto(process.env.FRONTEND_E2E_URL || 'http://127.0.0.1:5174');
  await page.getByRole('button', { name: 'Тест', exact: true }).click();
  await page.getByRole('button', { name: 'Схема', exact: true }).click();
  const pane = page.locator('.react-flow__pane').first();
  await expect(pane).toBeVisible();
  const box = await pane.boundingBox();
  await page.mouse.move(box.x + 30, box.y + 30);
  await page.mouse.down();
  await page.mouse.move(box.x + 55, box.y + 55);
  const second = await context.newPage();
  await second.goto('about:blank');
  await second.bringToFront();
  // Headless Chrome does not reliably emit native blur when switching pages.
  await page.evaluate(() => window.dispatchEvent(new Event('blur')));
  await second.mouse.up();
  await page.bringToFront();
  await page.getByRole('button', { name: 'Новый диалог' }).click({ timeout: 5000 });
  await expect(page.getByRole('heading', { name: 'С чего начнём?' })).toBeVisible();
  await context.close();
});
