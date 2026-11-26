export function rateTag(rate: string | number): 'ok' | 'warn' | 'bad' {
  const n = Number(rate)
  return n >= 95 ? 'ok' : n >= 85 ? 'warn' : 'bad'
}

export function statusTag(status: string): 'ok' | 'info' | 'warn' {
  if (status === '已锁定' || status === '已汇总') return 'ok'
  if (status === '已确认' || status === '进行中' || status === '待签字') return 'info'
  return 'warn'
}

export function formatTime(t: string): string {
  return t ? t.replace('T', ' ').slice(0, 19) : ''
}

export function currentMonth(): string {
  const now = new Date()
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`
}
