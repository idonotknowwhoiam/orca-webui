import { test, expect } from '../../frontend/tests/twoContexts'

const groups = [
  ['Черновик', ['draft']],
  ['В очереди', ['queued', 'waiting_dependency']],
  ['В работе', ['preparing', 'running', 'transferring_results']],
  ['Заблокирован', ['blocked']],
  ['Завершён', ['succeeded']],
  ['Ошибка', ['failed']],
  ['Прерван', ['interrupted']],
  ['Отменён', ['cancelled']],
] as const

test('jobs group queue and work while filtering blocked jobs and each outcome separately', async ({ twoContexts }) => {
  const page = await twoContexts[0].newPage()
  const fixtures = groups.flatMap(([label, states]) => states.map(state => ({
    id: state, title: state, state, label, project_name: 'Project', author: { username: 'alice' },
    created_at: '2026-12-25T12:00:00Z', computer_id: null,
    block_reason: state === 'blocked' ? { message: 'Нужный выходной файл отсутствует' } : null,
  })))
  await page.route('**/api/v1/**', route => {
    const url = new URL(route.request().url())
    switch (url.pathname) {
      case '/api/v1/session':
        return route.fulfill({ json: { user: { username: 'alice' }, csrf_token: 'test' } })
      case '/api/v1/projects':
        return route.fulfill({ json: { items: [], next_cursor: null } })
      case '/api/v1/computers':
        return route.fulfill({ json: [] })
      case '/api/v1/jobs': {
        const states = url.searchParams.get('state')?.split(',')
        const view = url.searchParams.get('view')
        const rows = fixtures.filter(row => (!states || states.includes(row.state)) &&
          (view !== 'queue' || ['queued', 'waiting_dependency', 'blocked'].includes(row.state)))
        return route.fulfill({ json: { items: rows, next_cursor: null } })
      }
      default:
        return route.fallback()
    }
  })
  await page.goto('/jobs')
  const rowBadges = page.locator('tbody .status')
  await expect(rowBadges).toHaveText(fixtures.map(row => row.label))
  await expect(page.getByText('Нужный выходной файл отсутствует')).toBeVisible()
  await expect(page.getByText('Передача результатов', { exact: true })).toBeVisible()

  const filter = page.getByRole('combobox', { name: 'Состояние расчёта' })
  await filter.click()
  await expect(page.getByRole('option')).toHaveText(groups.map(([label]) => label))
  await filter.press('Escape')

  for (const [label, states] of groups) {
    await filter.click()
    await page.getByRole('option', { name: label, exact: true }).click()
    await expect(page.locator('tbody tr td:first-child')).toHaveText([...states])
  }

  await page.goto('/jobs?view=queue&state=blocked')
  await expect(filter).toHaveText('Заблокирован')
  await expect(page.locator('tbody tr td:first-child')).toHaveText('blocked')
  await expect(page.getByText('Нужный выходной файл отсутствует')).toBeVisible()
})
