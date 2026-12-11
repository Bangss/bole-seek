export const API = '/api/v1'

export async function api<T>(resource: string, method = 'GET', data?: unknown): Promise<T> {
  const multipart = data instanceof FormData
  const response = await fetch(API + resource, {
    method,
    headers: data === undefined || multipart ? undefined : { 'Content-Type': 'application/json' },
    body: data === undefined ? undefined : multipart ? data : JSON.stringify(data),
  })
  if (!response.ok) {
    const payload = await response.json().catch(() => ({}))
    const detail: unknown = payload.detail
    const label = typeof detail === 'string' ? detail : Array.isArray(detail)
      ? detail.map(item => (item.loc?.slice(1).join('.') || '输入') + ' ' + item.msg).join('；')
      : '请求失败，请检查服务后重试（' + response.status + '）。'
    throw new Error(label)
  }
  return (response.status === 204 ? undefined : await response.json()) as T
}

export function clone<T>(value: T): T {
  return JSON.parse(JSON.stringify(value)) as T
}

export function key(): string {
  return crypto.randomUUID().replaceAll('-', '')
}

export function dateLabel(value: string): string {
  const iso = value.endsWith('Z') || /[+-]\d{2}:\d{2}$/.test(value) ? value : value + 'Z'
  return new Date(iso).toLocaleString('zh-CN', { dateStyle: 'medium', timeStyle: 'short' })
}
