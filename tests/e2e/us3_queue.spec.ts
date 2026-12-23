import { test, expect } from '../../frontend/tests/twoContexts'

test('queue pause and refresh are visible to both users', async ({ twoContexts }) => {
  const [first, second] = await Promise.all(twoContexts.map(context => context.newPage()))
  const creds = [[process.env.ORCA_TEST_USERNAME ?? 'researcher-one', process.env.ORCA_TEST_PASSWORD ?? 'alice-password'],
    [process.env.ORCA_TEST_USERNAME_TWO ?? 'researcher-two', process.env.ORCA_TEST_PASSWORD_TWO ?? 'bob-password']]
  for (const [i, page] of [first, second].entries()) {
    await page.goto('/login')
    await page.getByLabel('Имя пользователя').fill(creds[i][0])
    await page.getByLabel('Пароль').fill(creds[i][1])
    await page.getByRole('button', { name: 'Войти' }).click()
    await expect(page).toHaveURL(/dashboard/)
    await page.goto('/jobs/queue')
  }
  const queue = first.getByRole('region', { name: 'computer-one' })
  const otherQueue = second.getByRole('region', { name: 'computer-one' })
  await expect(queue.getByRole('button', { name: 'Приостановить' })).toBeVisible()
  await queue.getByRole('button', { name: 'Приостановить' }).click()
  await expect(otherQueue.getByRole('button', { name: 'Возобновить' })).toBeVisible({ timeout: 15000 })
  await otherQueue.getByRole('button', { name: 'Возобновить' }).click()
  await expect(queue.getByRole('button', { name: 'Приостановить' })).toBeVisible({ timeout: 15000 })
})
