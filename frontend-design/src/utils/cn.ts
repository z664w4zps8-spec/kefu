/**
 * 合并 CSS 类名工具函数
 * 简化版 clsx/tailwind-merge
 */
export function cn(...classes: (string | boolean | undefined | null)[]): string {
  return classes.filter(Boolean).join(' ')
}
