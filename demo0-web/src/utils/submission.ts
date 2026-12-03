type SubmissionStorage = Pick<Storage, 'getItem' | 'setItem' | 'removeItem'>
export type SubmissionScene = 'content-publish' | 'answer-publish' | 'comment-send'
export type SubmissionStatus<T> = { status: 'SUCCEEDED' | 'UNCONFIRMED' | 'EXPIRED'; data?: T }
type ReadStatus<T> = (key: string) => Promise<SubmissionStatus<T>>
interface Pending<P> { key: string; payload: P; createdAt: number }

const RETENTION_MS = 7 * 24 * 60 * 60 * 1000

function storageKey(scope: string, context: string) {
  return 'quanta_submission_v1:' + scope + ':' + context
}

export function readPending<P>(storage: SubmissionStorage, scope: string, context: string): Pending<P> | undefined {
  const raw = storage.getItem(storageKey(scope, context))
  if (!raw) return undefined
  try {
    const parsed = JSON.parse(raw) as Pending<P>
    if (typeof parsed?.key === 'string' && Number.isFinite(parsed.createdAt) && parsed.payload != null) return parsed
  } catch {
    // 旧浏览器留下的损坏记录不参与提交。
  }
}

function clearPending(storage: SubmissionStorage, scope: string, context: string, key: string) {
  if (readPending(storage, scope, context)?.key === key) storage.removeItem(storageKey(scope, context))
}

export async function recoverSubmission<T>(storage: SubmissionStorage, scope: string, context: string, status: ReadStatus<T>) {
  const pending = readPending(storage, scope, context)
  if (!pending) return undefined
  const result = await status(pending.key)
  if (result.status === 'SUCCEEDED' && result.data != null) {
    clearPending(storage, scope, context, pending.key)
    return result.data
  }
  if (result.status === 'EXPIRED' || Date.now() - pending.createdAt >= RETENTION_MS) {
    clearPending(storage, scope, context, pending.key)
    throw new Error('原提交已过期，请核对列表后再提交')
  }
  return undefined
}

export async function submitTracked<P, T>(
  storage: SubmissionStorage,
  scope: string,
  context: string,
  payload: P,
  send: (payload: P, key: string) => Promise<T>,
  status: ReadStatus<T>,
): Promise<T> {
  let pending = readPending<P>(storage, scope, context)
  if (pending) {
    if (JSON.stringify(pending.payload) !== JSON.stringify(payload)) {
      throw new Error('原提交尚待确认，请先核对或重试原内容')
    }
    const existing = await recoverSubmission(storage, scope, context, status)
    if (existing !== undefined) return existing
  } else {
    pending = { key: crypto.randomUUID(), payload, createdAt: Date.now() }
    storage.setItem(storageKey(scope, context), JSON.stringify(pending))
  }
  try {
    const result = await send(pending.payload, pending.key)
    clearPending(storage, scope, context, pending.key)
    return result
  } catch (error) {
    if (error instanceof Error && 'code' in error && [400, 401, 403, 404].includes(Number(error.code))) {
      clearPending(storage, scope, context, pending.key)
    }
    throw error
  }
}

export function listPendingContexts(storage: Storage, scope: string, prefix: string): string[] {
  const base = storageKey(scope, '')
  const result: string[] = []
  for (let i = 0; i < storage.length; i++) {
    const key = storage.key(i)
    if (key?.startsWith(base + prefix)) result.push(key.slice(base.length))
  }
  return result
}
