import { test, expect } from '@playwright/test';
import { mkdir } from 'node:fs/promises';
import path from 'node:path';

test.skip(!process.env.FRONTEND_E2E_URL, 'Start the isolated QA API and set FRONTEND_E2E_URL.');

async function prepare(page) {
  await page.goto('/');
  await expect(page.getByRole('heading',{name:'С чего начнём?'})).toBeVisible();
  const message=page.getByRole('textbox',{name:'Сообщение аналитику'});
  await message.fill('Выручка по городам\nЗаказы из s3://lake/orders/, только COMPLETED, результат в s3://lake/mart/orders/.');
  await message.press('Enter');
  await expect(page.getByText('Требования собраны. Проверьте спецификацию.',{exact:true})).toBeVisible();
  await expect(page.getByRole('button',{name:'Да, я согласен',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Схема',exact:true}).click();
  await expect(page.locator('.pa-context-drawer')).toBeVisible();
}
async function screenshot(page,name) {
  if(!process.env.DPA_QA_SCREENSHOTS)return;
  await mkdir(process.env.DPA_QA_SCREENSHOTS,{recursive:true});
  await page.screenshot({path:path.join(process.env.DPA_QA_SCREENSHOTS,name),fullPage:true});
}

test('schema opens in an accessible full-window view and closes on Escape', async ({page}) => {
  await prepare(page);
  await page.getByRole('button',{name:'На весь экран',exact:true}).click();
  const dialog = page.getByRole('dialog',{name:'Схема конвейера'});
  await expect(dialog).toBeVisible();
  await expect(dialog.locator('.react-flow')).toBeVisible();
  const box = await dialog.boundingBox();
  expect(box.width).toBeGreaterThan(1200);
  expect(box.height).toBeGreaterThan(800);
  await screenshot(page, 'schema-full.png');
  await page.keyboard.press('Escape');
  await expect(dialog).toHaveCount(0);
});

test('schema panel can be resized and reopened', async ({page}) => {
  await prepare(page);
  const handle = page.getByRole('separator', {name:'Изменить ширину панели'});
  const panel = page.locator('.pa-context-drawer__panel');
  const before = await panel.boundingBox();
  const grip = await handle.boundingBox();
  await page.mouse.move(grip.x + grip.width / 2, grip.y + grip.height / 2);
  await page.mouse.down();
  await page.mouse.move(grip.x - 100, grip.y + grip.height / 2, {steps:5});
  await page.mouse.up();
  await expect.poll(async () => (await panel.boundingBox()).width).toBeGreaterThan(before.width);
  await page.keyboard.press('Escape');
  await page.getByRole('button',{name:'Схема',exact:true}).click();
  await expect(page.locator('.pa-context-drawer')).toBeVisible();
});

test('agreement starts TLC and generated file remains downloadable after reload', async ({page}) => {
  await prepare(page);
  await page.keyboard.press('Escape');
  await page.getByRole('button',{name:'Да, я согласен',exact:true}).click();
  const getCode = page.getByRole('button',{name:'Получить код',exact:true});
  await expect(getCode).toBeVisible({timeout:30000});
  await getCode.click();
  const file = page.locator('.pa-artifacts__file');
  await expect(file).toBeVisible({timeout:30000});
  const downloadEvent=page.waitForEvent('download');
  await file.click();
  expect((await downloadEvent).suggestedFilename()).toMatch(/\.py$/);
  await page.reload();
  await expect(page.locator('.pa-artifacts__file')).toBeVisible();
});

test('process graph is approved, checked by TLC and produces a reviewed download', async ({page}) => {
  await page.goto('/');
  const message=page.getByRole('textbox',{name:'Сообщение аналитику'});
  await message.fill('Тест процесса: начало, затем конец');
  await message.press('Enter');
  await expect(page.getByText('Схема процесса готова.',{exact:false})).toBeVisible();
  await page.getByRole('button',{name:'Схема',exact:true}).click();
  await expect(page.locator('.pa-process-graph')).toBeVisible();
  await page.keyboard.press('Escape');
  await page.getByRole('button',{name:'Да, я согласен',exact:true}).click();
  await expect(page.getByText('Проверка TLC завершилась успешно',{exact:false})).toBeVisible({timeout:30000});
  await page.getByRole('button',{name:'Получить код',exact:true}).click();
  await expect(page.locator('.pa-artifacts__file')).toBeVisible({timeout:30000});
  await expect(page.getByText('Проверка кода второй моделью недоступна',{exact:false})).toHaveCount(0);
});

test('violated process invariant blocks code generation', async ({page}) => {
  await page.goto('/');
  const message=page.getByRole('textbox',{name:'Сообщение аналитику'});
  await message.fill('Тест процесса: нарушаем инвариант');
  await message.press('Enter');
  await expect(page.getByText('Схема процесса готова.',{exact:false})).toBeVisible();
  await page.getByRole('button',{name:'Да, я согласен',exact:true}).click();
  await expect(page.getByText('Проверка обнаружила проблему в модели.',{exact:false})).toBeVisible({timeout:30000});
  await expect(page.getByRole('button',{name:'Получить код',exact:true})).toHaveCount(0);
});

test('mobile schema drawer closes on Escape without horizontal overflow', async ({page}) => {
  await page.setViewportSize({width:390,height:844});
  await prepare(page);
  const dialog=page.getByRole('dialog',{name:'Схема',exact:true});
  await expect(dialog).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(dialog).not.toBeVisible();
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
});

test('provider error preserves first-turn draft and retry does not create another conversation',async({page})=>{
  await page.goto('/');
  const text=page.getByRole('textbox',{name:'Сообщение аналитику'});
  await text.fill('Ошибка провайдера');
  await text.press('Enter');
  await expect(page.getByRole('alert')).toContainText('Модель не смогла обработать запрос');
  await expect(text).toHaveValue('Ошибка провайдера');
  const selected=await page.locator('.pa-navigation__project[aria-current="page"]').textContent();
  await text.fill('Исправленные требования');
  await text.press('Enter');
  await expect(page.getByText('Требования собраны. Проверьте спецификацию.',{exact:true})).toBeVisible();
  await expect(page.locator('.pa-navigation__project[aria-current="page"]')).toHaveText(selected);
  await expect(page.locator('.pa-conversation__message--user')).toHaveCount(1);
});

test('sidebar rename persists, delete needs confirmation, and typing has one rounded focus border',async({page})=>{
  await prepare(page);
  await page.keyboard.press('Escape');
  const selected=page.locator('.pa-navigation__project[aria-current="page"]');
  const oldName=(await selected.textContent()).trim();
  await selected.locator('..').getByRole('button',{name:`Действия диалога ${oldName}`,exact:true}).click();
  await page.getByRole('button',{name:'Переименовать',exact:true}).click();
  await page.getByRole('textbox',{name:'Название диалога',exact:true}).fill('Новый заголовок');
  await page.getByRole('button',{name:'Сохранить',exact:true}).click();
  await expect(selected).toHaveText('Новый заголовок');
  await page.reload();
  await expect(page.locator('.pa-conversation-title')).toHaveText('Новый заголовок');
  const text=page.getByRole('textbox',{name:'Сообщение аналитику'});
  await text.fill('Ещё сообщение');
  await expect(text).toBeFocused();
  expect(await text.evaluate(el=>getComputedStyle(el).outlineStyle)).toBe('none');
  expect(await page.locator('.pa-conversation__composer').evaluate(el=>getComputedStyle(el).outlineStyle)).toBe('none');
  await screenshot(page,'chat-management-composer.png');
  await page.getByRole('button',{name:'Действия диалога Новый заголовок',exact:true}).click();
  await page.getByRole('button',{name:'Удалить',exact:true}).click();
  await screenshot(page,'chat-management-confirm.png');
  await page.getByRole('button',{name:'Отмена',exact:true}).click();
  await expect(selected).toHaveText('Новый заголовок');
  await page.getByRole('button',{name:'Действия диалога Новый заголовок',exact:true}).click();
  await page.getByRole('button',{name:'Удалить',exact:true}).click();
  await page.getByRole('button',{name:'Удалить диалог',exact:true}).click();
  await expect(page.getByRole('heading',{name:'С чего начнём?'})).toBeVisible();
  await expect(page.locator('.pa-navigation__project').filter({hasText:'Новый заголовок'})).toHaveCount(0);
  await page.reload();
  await expect(page.getByRole('heading',{name:'С чего начнём?'})).toBeVisible();
  await expect(page.locator('.pa-navigation__project').filter({hasText:'Новый заголовок'})).toHaveCount(0);
});

test('typing focus uses the rounded composer without nested rectangles',async({page})=>{
  await page.goto('/');
  const text=page.getByRole('textbox',{name:'Сообщение аналитику'});
  await text.fill('Текст в поле');
  expect(await text.evaluate(el=>getComputedStyle(el).outlineStyle)).toBe('none');
  expect(await page.locator('.pa-conversation__composer').evaluate(el=>getComputedStyle(el).outlineStyle)).toBe('none');
});

test('mobile rename failure keeps the form accessible and Escape cancels without closing history',async({page})=>{
  await page.setViewportSize({width:390,height:844});
  await prepare(page);
  await page.keyboard.press('Escape');
  await page.getByRole('button',{name:'Открыть историю диалогов'}).click();
  const history=page.getByRole('dialog',{name:'Pipeline',exact:true});
  const name=(await history.locator('.pa-navigation__project[aria-current="page"]').textContent()).trim();
  await history.locator('.pa-navigation__project[aria-current="page"]').locator('..').getByRole('button',{name:`Действия диалога ${name}`,exact:true}).click();
  await history.getByRole('button',{name:'Переименовать',exact:true}).click();
  const title=history.getByRole('textbox',{name:'Название диалога',exact:true});
  await title.fill('Переименовать на телефоне');
  await page.route('**/api/v1/projects/*',route=>route.request().method()==='PATCH' ? route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({error:{code:'STORAGE_ERROR',message:'Сохранение недоступно'}})}) : route.continue());
  await history.getByRole('button',{name:'Сохранить',exact:true}).click();
  await expect(history.getByRole('alert')).toBeVisible();
  await expect(title).toHaveValue('Переименовать на телефоне');
  await page.keyboard.press('Escape');
  await expect(title).not.toBeVisible();
  await expect(history).toBeVisible();
  await expect(history.locator('.pa-navigation__project[aria-current="page"]').locator('..').getByRole('button',{name:`Действия диалога ${name}`,exact:true})).toBeFocused();
  await page.unroute('**/api/v1/projects/*');
  await history.locator('.pa-navigation__project[aria-current="page"]').locator('..').getByRole('button',{name:`Действия диалога ${name}`,exact:true}).click();
  await history.getByRole('button',{name:'Переименовать',exact:true}).click();
  await history.getByRole('textbox',{name:'Название диалога',exact:true}).fill('Мобильный диалог');
  await history.getByRole('button',{name:'Сохранить',exact:true}).click();
  await expect(history.locator('.pa-navigation__project[aria-current="page"]')).toHaveText('Мобильный диалог');
  await screenshot(page,'chat-management-mobile.png');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth)).toBe(true);
});

test('uploaded source remains visible in conversation after reload', async ({page}) => {
  await page.goto('/');
  await page.locator('input[type=file]').setInputFiles({name:'orders.csv',mimeType:'text/csv',buffer:Buffer.from('город;сумма\nМосква;42\n')});
  await page.getByRole('textbox',{name:'Сообщение аналитику'}).fill('Данные о продажах');
  await page.getByRole('textbox',{name:'Сообщение аналитику'}).press('Enter');
  await expect(page.getByLabel('Ваше сообщение').getByText('orders.csv',{exact:true})).toBeVisible();
  await page.reload();
  await expect(page.getByLabel('Ваше сообщение').getByText('orders.csv',{exact:true})).toBeVisible();
});

test('pending attachment appears once and returns to composer after failure', async ({page}) => {
  let release;
  const gate = new Promise(resolve => { release = resolve; });
  await page.route('**/api/v1/projects/*/messages', async route => {
    await gate;
    await route.fulfill({status:502, json:{error:{code:'LLM_TRANSIENT_ERROR',message:'Попробуйте ещё раз'}}});
  });
  await page.goto('/');
  await page.locator('input[type=file]').setInputFiles({name:'one.csv', mimeType:'text/csv', buffer:Buffer.from('value\n1\n')});
  await page.getByRole('textbox',{name:'Сообщение аналитику'}).fill('Проверь файл');
  await page.getByRole('button',{name:'Отправить сообщение'}).click();
  await expect(page.getByLabel('Ваше отправляемое сообщение').getByText('one.csv')).toBeVisible();
  await expect(page.getByLabel('Прикреплённые файлы')).toHaveCount(0);
  await expect(page.getByRole('textbox',{name:'Сообщение аналитику'})).toHaveValue('');
  release();
  await expect(page.getByLabel('Прикреплённые файлы').getByText('one.csv')).toBeVisible();
  await expect(page.getByRole('textbox',{name:'Сообщение аналитику'})).toHaveValue('Проверь файл');
});

test('file attachment does not expose technical ingestion controls', async ({page}) => {
  await page.goto('/');
  await page.locator('input[type=file]').setInputFiles({name:'input.csv',mimeType:'text/csv',buffer:Buffer.from('id,amount\nA,10\n')});
  await page.getByRole('textbox',{name:'Сообщение аналитику'}).fill('Проверить файл');
  await page.getByRole('button',{name:'Отправить сообщение'}).click();
  await expect(page.getByLabel('Ваше сообщение').getByText('input.csv')).toBeVisible();
  await expect(page.getByLabel('Технический ID')).toHaveCount(0);
  await expect(page.getByText('Обработать сообщение',{exact:true})).toHaveCount(0);
});
