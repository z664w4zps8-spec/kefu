/** 北京时间时区标识 */
const BEIJING_TZ = 'Asia/Shanghai'

/**
 * 格式化时间戳为可读字符串（北京时间）
 */
export function formatTime(ts: number): string {
  const date = new Date(ts)
  const now = new Date()
  const diff = now.getTime() - ts

  if (diff < 60_000) return '刚刚'
  if (diff < 3_600_000) return `${Math.floor(diff / 60_000)} 分钟前`
  if (diff < 86_400_000) return `${Math.floor(diff / 3_600_000)} 小时前`
  if (diff < 7 * 86_400_000) return `${Math.floor(diff / 86_400_000)} 天前`

  return date.toLocaleDateString('zh-CN', {
    timeZone: BEIJING_TZ,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  })
}

/**
 * 格式化日期为北京时间完整字符串
 * @param value - ISO 日期字符串或时间戳
 */
export function formatBeijingTime(value: string | number | null | undefined): string {
  if (!value) return '-'
  // 后端 SQLite 存储的是 UTC 时间，但 isoformat() 不带 Z 后缀
  // 需要手动补 Z 让 JS 按 UTC 解析，再转为北京时间显示
  const isoString = typeof value === 'number' ? null : value
  let date: Date
  if (isoString) {
    const hasTz = /[Zz]|[+-]\d{2}:?\d{2}$/.test(isoString)
    date = new Date(hasTz ? isoString : isoString + 'Z')
  } else {
    date = new Date(value as number)
  }
  if (isNaN(date.getTime())) return '-'
  return date.toLocaleString('zh-CN', {
    timeZone: BEIJING_TZ,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  })
}

/**
 * 格式化日期为北京时间日期字符串（不含时间）
 * @param value - ISO 日期字符串或时间戳
 */
export function formatBeijingDate(value: string | number | null | undefined): string {
  if (!value) return '-'
  const isoString = typeof value === 'number' ? null : value
  let date: Date
  if (isoString) {
    const hasTz = /[Zz]|[+-]\d{2}:?\d{2}$/.test(isoString)
    date = new Date(hasTz ? isoString : isoString + 'Z')
  } else {
    date = new Date(value as number)
  }
  if (isNaN(date.getTime())) return '-'
  return date.toLocaleDateString('zh-CN', {
    timeZone: BEIJING_TZ,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  })
}

/**
 * 格式化时间为北京时间 HH:mm:ss
 * @param ts - 时间戳（毫秒）
 */
export function formatBeijingClock(ts: number): string {
  return new Date(ts).toLocaleTimeString('zh-CN', {
    timeZone: BEIJING_TZ,
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
    hour12: false,
  })
}

/**
 * 格式化时长（毫秒 → 可读字符串）
 */
export function formatDuration(ms: number): string {
  if (ms < 1000) return `${ms}ms`
  if (ms < 60_000) return `${(ms / 1000).toFixed(1)}s`
  const minutes = Math.floor(ms / 60_000)
  const seconds = Math.floor((ms % 60_000) / 1000)
  return `${minutes}m ${seconds}s`
}

/**
 * 格式化数字（添加千分位）
 */
export function formatNumber(num: number): string {
  return num.toLocaleString('zh-CN')
}

/**
 * 截断文本
 */
export function truncate(text: string, maxLength: number): string {
  if (text.length <= maxLength) return text
  return text.slice(0, maxLength) + '...'
}
