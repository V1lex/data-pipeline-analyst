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
  await page.getByRole('button',{name:'Открыть схему',exact:true}).click();
  await expect(page.getByRole('button',{name:'Подготовить к проверке',exact:true})).toHaveCount(1);
  await page.getByRole('button',{name:'Подготовить к проверке',exact:true}).click();
  await expect(page.locator('.pa-context-drawer')).toBeVisible();
  await expect(page.getByRole('button',{name:'Согласовать',exact:true})).toBeVisible();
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

test('the side panel can be resized for files and schema and remembers its width', async ({page}) => {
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
  const widened = (await panel.boundingBox()).width;
  await page.getByRole('button',{name:'Файлы',exact:true}).click();
  await expect.poll(async () => (await panel.boundingBox()).width).toBeCloseTo(widened, 0);
  await handle.focus();
  await page.keyboard.press('ArrowRight');
  await expect.poll(async () => (await panel.boundingBox()).width).toBeLessThan(widened);
  const narrowed = (await panel.boundingBox()).width;
  await page.reload();
  await page.getByRole('button',{name:'Файлы',exact:true}).click();
  await expect.poll(async () => (await panel.boundingBox()).width).toBeCloseTo(narrowed, 0);
});

test('chat to approved model, real TLC, saved code, reload and version-bound download',async({page})=>{
  await prepare(page);
  await page.getByRole('tab',{name:'Спецификация',exact:true}).click();
  await expect(page.locator('.pa-specification-json')).toContainText('raw_orders');
  await page.getByRole('button',{name:'Согласовать',exact:true}).click();
  await expect(page.getByRole('button',{name:'Проверить модель',exact:true})).toBeEnabled();
  await page.getByRole('button',{name:'Проверить модель',exact:true}).click();
  await expect(page.locator('.pa-verification-summary')).toHaveText('Модель проверена',{timeout:30000});
  await page.getByRole('button',{name:'Получить код',exact:true}).click();
  await expect(page.locator('.pa-file-name')).toContainText('pipeline-');
  await expect(page.getByRole('button',{name:'Сгенерировать заново',exact:true})).toHaveCount(0);
  await screenshot(page,'chat-desktop-files.png');
  const downloadEvent=page.waitForEvent('download');
  await page.locator('.pa-file-download').click();
  const download=await downloadEvent;
  expect(download.suggestedFilename()).toMatch(/^pipeline-.*\.py$/);
  expect(await download.failure()).toBeNull();
  await page.getByRole('button',{name:'Закрыть панель',exact:true}).click();
  await expect(page.locator('.pa-artifacts__answer')).toContainText('Готово');
  await screenshot(page,'chat-desktop.png');
  await page.reload();
  await expect(page.getByText('Требования собраны. Проверьте спецификацию.',{exact:true})).toBeVisible();
  await expect(page.locator('.pa-artifacts__answer')).toContainText('Готово');
  await page.getByRole('button',{name:'Файлы',exact:true}).click();
  await expect(page.locator('.pa-file-name')).toContainText('pipeline-');
  await page.locator('.pa-file-name').click();
  await expect(page.locator('.pa-file-preview pre')).toHaveText('print(1)\n');
});

test('mobile drawer errors stay readable and close restores composer/focus',async({page})=>{
  await page.setViewportSize({width:390,height:844});
  await prepare(page);
  const dialog=page.getByRole('dialog',{name:'Конвейер данных',exact:true});
  await expect(dialog).toBeVisible();
  await page.route('**/api/v1/specifications/*/approve',route=>route.fulfill({status:503,contentType:'application/json',body:JSON.stringify({error:{code:'STORAGE_ERROR',message:'Не удалось согласовать. Повторите запрос.'}})}));
  await dialog.getByRole('button',{name:'Согласовать',exact:true}).click();
  await expect(dialog.getByRole('alert')).toContainText('Не удалось согласовать');
  await screenshot(page,'chat-mobile-drawer.png');
  await page.keyboard.press('Escape');
  await expect(dialog).not.toBeVisible();
  await expect(page.getByRole('textbox',{name:'Сообщение аналитику'})).toBeFocused();
  await page.getByRole('button',{name:'Открыть историю диалогов'}).click();
  await expect(page.getByRole('dialog',{name:'Pipeline',exact:true})).toBeVisible();
  await expect(page.getByText('user',{exact:true})).toBeVisible();
  await page.keyboard.press('Escape');
  await expect(page.getByRole('button',{name:'Открыть историю диалогов'})).toBeFocused();
  await screenshot(page,'chat-mobile.png');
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

test('uploads a source and restores its profile after reload', async ({page}) => {
  await page.goto('/');
  await page.locator('input[type=file]').setInputFiles({name:'orders.csv',mimeType:'text/csv',buffer:Buffer.from('город;сумма\nМосква;42\n')});
  await expect(page.getByLabel('Прикреплённые файлы').getByText('orders.csv')).toBeVisible();
  await page.getByRole('textbox',{name:'Сообщение аналитику'}).fill('Данные о продажах');
  await page.getByRole('textbox',{name:'Сообщение аналитику'}).press('Enter');
  await expect(page.getByText('Требования собраны. Проверьте спецификацию.',{exact:true})).toBeVisible();
  await expect(page.getByLabel('Ваше сообщение').getByText('orders.csv',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Файлы',exact:true}).click();
  await expect(page.getByText('orders.csv',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Профиль',exact:true}).click();
  await expect(page.getByText('город · string · пропусков в выборке: 0')).toBeVisible();
  await page.reload();
  await expect(page.getByLabel('Ваше сообщение').getByText('orders.csv',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Файлы',exact:true}).click();
  await expect(page.getByText('orders.csv',{exact:true})).toBeVisible();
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
  await expect(page.getByText('Требования собраны. Проверьте спецификацию.',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Файлы',exact:true}).click();
  await expect(page.getByLabel('Технический ID')).toHaveCount(0);
  await expect(page.getByText('Обработать сообщение',{exact:true})).toHaveCount(0);
});

test('execution confirmation shows code, maps inputs and displays mocked result', async ({page}) => {
  const sourceId = '00000000-0000-4000-8000-000000000001';
  let submitted = null;
  await page.route('**/api/v1/specifications/*', async route => {
    const response = await route.fetch();
    if (route.request().method() !== 'GET' || !response.ok()) return route.fulfill({response});
    const body = await response.json();
    body.context_json = {...body.context_json, source_files:[{id:sourceId,filename:'orders.csv'}]};
    await route.fulfill({response,json:body});
  });
  await page.route('**/api/v1/specifications/*/executions', async route => {
    if (route.request().method() === 'POST') {
      submitted = route.request().postDataJSON();
      return route.fulfill({status:202,json:{id:submitted.request_id,status:'QUEUED'}});
    }
    const runs = submitted ? [{id:submitted.request_id,status:'SUCCEEDED',artifact_id:submitted.artifact_id,inputs:submitted.inputs,parameters:submitted.parameters,result_preview:{rows:[{city:'Москва',revenue:300}],csv_available:true}}] : [];
    return route.fulfill({status:200,json:runs});
  });
  await prepare(page);
  await page.getByRole('button',{name:'Согласовать',exact:true}).click();
  await page.getByRole('button',{name:'Проверить модель',exact:true}).click();
  await expect(page.locator('.pa-verification-summary')).toHaveText('Модель проверена',{timeout:30000});
  await page.getByRole('button',{name:'Получить код',exact:true}).click();
  await page.locator('.pa-file-name').click();
  await expect(page.locator('.pa-file-preview pre')).toHaveText('print(1)\n');
  await page.getByRole('button',{name:'Подготовить запуск',exact:true}).click();
  await expect(page.getByLabel('Аргумент для orders.csv')).toHaveValue('--orders');
  await expect(page.locator('.pa-file-preview pre')).toHaveCSS('white-space', 'pre');
  const addButton = await page.getByRole('button',{name:'Добавить параметр',exact:true}).boundingBox();
  const confirmButton = await page.getByRole('button',{name:'Подтвердить запуск',exact:true}).boundingBox();
  expect(confirmButton.y).toBeGreaterThanOrEqual(addButton.y + addButton.height);
  await page.getByRole('button',{name:'Добавить параметр',exact:true}).click();
  await page.getByLabel('Аргумент', {exact:true}).fill('--minimum');
  await page.getByLabel('Значение', {exact:true}).fill('5');
  await page.getByRole('button',{name:'Подтвердить запуск',exact:true}).click();
  await expect(page.getByText('Выполнено',{exact:true})).toBeVisible();
  expect(submitted.inputs).toEqual({'--orders':sourceId});
  expect(submitted.parameters).toEqual({'--minimum':'5'});
  await expect(page.getByText('Москва',{exact:true})).toBeVisible();
  await expect(page.getByRole('link',{name:'Скачать CSV'})).toBeVisible();
});

test('violation, rejection, confirmation and recheck preserve old version (mocked proposal)', async ({page}) => {
  await page.goto('/');
  const message = page.getByRole('textbox',{name:'Сообщение аналитику'});
  await message.fill('Нарушение: проверьте синтетическую модель заказов');
  await message.press('Enter');
  await expect(page.getByText('Требования собраны. Проверьте спецификацию.',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Открыть схему',exact:true}).click();
  await page.getByRole('button',{name:'Подготовить к проверке',exact:true}).click();
  await page.getByRole('button',{name:'Согласовать',exact:true}).click();
  await page.getByRole('button',{name:'Проверить модель',exact:true}).click();
  await expect(page.locator('.pa-verification-summary')).toHaveText('Найдено нарушение',{timeout:30000});
  await page.getByRole('button',{name:'Предложить исправление',exact:true}).click();
  await expect(page.getByText('Добавить проверку данных в переход Read',{exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Отклонить',exact:true}).click();
  await expect(page.locator('#specification-version option')).toHaveCount(2);
  await page.getByRole('button',{name:'Предложить исправление',exact:true}).click();
  await page.getByRole('button',{name:'Создать версию для проверки',exact:true}).click();
  await expect(page.locator('#specification-version option')).toHaveCount(3);
  await expect(page.getByRole('button',{name:'Согласовать',exact:true})).toBeVisible();
  await page.getByRole('button',{name:'Согласовать',exact:true}).click();
  await page.getByRole('button',{name:'Проверить модель',exact:true}).click();
  await expect(page.locator('.pa-verification-summary')).toHaveText('Модель проверена',{timeout:30000});
  await page.reload();
  await page.getByRole('button',{name:'Схема',exact:true}).click();
  await expect(page.locator('#specification-version option')).toHaveCount(3);
  await page.locator('#specification-version').selectOption({index:1});
  await page.getByRole('button',{name:'Результат проверки',exact:true}).click();
  await expect(page.locator('.pa-verification-summary')).toHaveText('Найдено нарушение');
});
