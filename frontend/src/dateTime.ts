const dateFormatter = new Intl.DateTimeFormat('ru-RU', {
  day: '2-digit',
  month: '2-digit',
  year: 'numeric',
})

const timeFormatter = new Intl.DateTimeFormat('ru-RU', {
  hour: '2-digit',
  minute: '2-digit',
  second: '2-digit',
  hourCycle: 'h23',
})

function validDate(value: Date | string | null) {
  if (value === null) return null
  const date = typeof value === 'string' ? new Date(value) : value
  return Number.isNaN(date.getTime()) ? null : date
}

export function formatDateTime(value: Date | string | null) {
  const date = validDate(value)
  return date ? `${dateFormatter.format(date)} ${timeFormatter.format(date)}` : '—'
}

export function formatTime(value: Date | string) {
  const date = validDate(value)
  return date ? timeFormatter.format(date) : '—'
}
