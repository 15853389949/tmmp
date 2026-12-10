/** 达标率后端以小数存储（1 = 100%），展示统一乘 100 并保留两位小数。 */
export function formatPercent(rate: string | number | null | undefined): string {
  const n = Number(rate ?? 0)
  if (!Number.isFinite(n)) return '0.00%'
  return `${(n * 100).toFixed(2)}%`
}

/** 供图表/阈值比较使用：把小数率换算成百分数数值。 */
export function percentNumber(rate: string | number | null | undefined): number {
  const n = Number(rate ?? 0)
  return Number.isFinite(n) ? n * 100 : 0
}

export function rateTag(rate: string | number): 'ok' | 'warn' | 'bad' {
  const n = percentNumber(rate)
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
