import { test, expect } from '../../frontend/tests/twoContexts'

test('draft dependency editor saves relative target and rejects collision', async ({ twoContexts }) => {
  const page = await twoContexts[0].newPage()
  await page.goto('/login')
  await page.getByLabel('Имя пользователя').fill(process.env.ORCA_TEST_USERNAME ?? 'researcher-one')
  await page.getByLabel('Пароль').fill(process.env.ORCA_TEST_PASSWORD ?? 'alice-password')
  await page.getByRole('button', { name: 'Войти' }).click()
  await expect(page).toHaveURL(/dashboard/)
  const session = await (await page.request.get('/api/v1/session')).json()
  const headers = { Origin: new URL(page.url()).origin, 'X-CSRF-Token': session.csrf_token }
  const project = await (await page.request.post('/api/v1/projects', { headers, data: { name: `Dependencies ${Date.now()}` } })).json()
  const source = await (await page.request.post('/api/v1/jobs', { headers, data: { project_id: project.id, title: 'Source geometry' } })).json()
  const target = await (await page.request.post('/api/v1/jobs', { headers, data: { project_id: project.id, title: 'Dependent' } })).json()
  await page.goto(`/jobs/${target.id}?tab=input`)
  await page.locator('input[type=file][multiple]').first().setInputFiles({ name: 'main.inp', mimeType: 'text/plain', buffer: Buffer.from('! SP\n* xyzfile 0 1 alias.xyz\n') })
  await page.getByText('main.inp', { exact: true }).click()
  await page.getByRole('button', { name: 'Основной .inp' }).click()
  await page.getByRole('button', { name: 'Добавить зависимость' }).click()
  await page.getByRole('combobox', { name: 'Исходный расчёт' }).click()
  await page.getByRole('option', { name: `${project.name} / Source geometry`, exact: true }).click()
  await page.getByLabel('Файл из результатов исходного расчёта').fill('results/geometry.xyz')
  await page.getByLabel('Имя или путь в текущем расчёте').fill('main.inp')
  await page.getByRole('button', { name: 'Сохранить зависимости' }).click()
  await expect(page.getByRole('alert')).toBeVisible()
  await page.getByLabel('Имя или путь в текущем расчёте').fill('alias.xyz')
  await page.getByRole('button', { name: 'Сохранить зависимости' }).click()
  await expect.poll(async () => (await (await page.request.get(`/api/v1/jobs/${target.id}`)).json()).dependencies[0]).toMatchObject({
    source_job_id: source.id,
    source_path: 'results/geometry.xyz',
    target_path: 'alias.xyz',
    canonical_target_path: 'alias.xyz',
  })
})
