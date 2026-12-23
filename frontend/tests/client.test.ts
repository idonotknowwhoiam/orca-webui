import { afterEach, expect, test, vi } from 'vitest'
import { api, ApiError, session, signIn, signOut } from '../src/api/client'

const identity = { user: { id: 'user', username: 'alice' }, csrf_token: 'csrf', expires_at: '2026-01-01T00:00:00Z' }

afterEach(() => {
  session.value = null
  vi.unstubAllGlobals()
})

test('signs in and includes CSRF in same-origin mutations', async () => {
  const fetchMock = vi.fn()
    .mockResolvedValueOnce(new Response(JSON.stringify(identity), { status: 200 }))
    .mockResolvedValueOnce(new Response(null, { status: 204 }))
  vi.stubGlobal('fetch', fetchMock)
  await signIn('alice', 'password')
  expect(session.value).toEqual(identity)
  await signOut()
  const [path, options] = fetchMock.mock.calls[1]!
  expect(path).toBe('/api/v1/session')
  expect(options.credentials).toBe('same-origin')
  expect(options.headers.get('X-CSRF-Token')).toBe('csrf')
  expect(session.value).toBeNull()
})

test('expires frontend session after a 401', async () => {
  session.value = identity
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue(
    new Response(JSON.stringify({ code: 'authentication_required', message: 'Expired' }), { status: 401 }),
  ))
  await expect(api('/session')).rejects.toBeInstanceOf(ApiError)
  expect(session.value).toBeNull()
})
