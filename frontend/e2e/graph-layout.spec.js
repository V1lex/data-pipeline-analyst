import { test, expect } from '@playwright/test';

test('conditional routes remain separate and point to the shared end', async ({ page }) => {
  const graph = { states: ['Получить идентификатор', 'Проверить загрузку', 'Загрузить файл', 'Валидировать файл', 'Отправить результат', 'Конец'], transitions: [
    { source: 'Получить идентификатор', target: 'Проверить загрузку' },
    { source: 'Проверить загрузку', target: 'Загрузить файл', condition: 'Файл новый' },
    { source: 'Проверить загрузку', target: 'Конец', condition: 'Файл уже загружен' },
    { source: 'Загрузить файл', target: 'Валидировать файл' },
    { source: 'Валидировать файл', target: 'Отправить результат' },
    { source: 'Отправить результат', target: 'Конец', condition: 'Проверка успешна' },
    { source: 'Отправить результат', target: 'Конец', condition: 'Проверка неуспешна' },
  ] };
  const project = { id: 'p1', name: 'Проверка графа', messages: [{ role: 'assistant', content: 'Схема готова' }], specifications: [], analyst: { process_graph: graph } };
  await page.route('**/api/v1/**', async route => {
    const path = new URL(route.request().url()).pathname;
    await route.fulfill({ json: path.endsWith('/auth/me') ? { name: 'Тест', email: 'test@example.com' } : path.endsWith('/projects/p1') ? project : path.endsWith('/projects') ? [project] : {} });
  });
  await page.goto(process.env.FRONTEND_E2E_URL || 'http://127.0.0.1:5174');
  await page.getByRole('button', { name: 'Проверка графа', exact: true }).click();
  await page.getByRole('button', { name: 'Схема', exact: true }).click();
  const graphView = page.locator('.pa-process-graph');
  await expect(graphView.locator('.react-flow__edge-path')).toHaveCount(7);
  await expect(graphView.locator('.react-flow__edge-path[marker-end]')).toHaveCount(7);
  await expect(graphView.getByText('Проверка неуспешна')).toBeVisible();
  if (process.env.GRAPH_SCREENSHOT) await page.screenshot({path: process.env.GRAPH_SCREENSHOT});
});
