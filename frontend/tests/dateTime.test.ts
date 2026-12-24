import { expect, test } from 'vitest'
import { formatDateTime, formatTime } from '../src/dateTime'

test('formats an API timestamp in the local time zone with a day-first date and 24-hour time', () => {
  const localDate = new Date(2026, 1, 3, 18, 7, 9)

  expect(formatDateTime(localDate.toISOString())).toBe('03.02.2026 18:07:09')
  expect(formatTime(localDate.toISOString())).toBe('18:07:09')
})

test('displays midnight as 00:00:00', () => {
  const midnight = new Date(2026, 1, 3, 0, 0, 0)

  expect(formatDateTime(midnight)).toBe('03.02.2026 00:00:00')
  expect(formatTime(midnight)).toBe('00:00:00')
})

test('displays a dash for missing or invalid timestamps', () => {
  expect(formatDateTime(null)).toBe('—')
  expect(formatDateTime('invalid')).toBe('—')
  expect(formatTime(new Date(NaN))).toBe('—')
})
