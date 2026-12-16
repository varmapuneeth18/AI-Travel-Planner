import type { ChatResponse, SessionDetail, SessionSummary } from './types';

export const API_BASE = process.env.NEXT_PUBLIC_API_URL ?? 'http://localhost:8000';

/** Send a message and stream progress updates; resolves with the final response. */
export async function sendMessage(
  message: string,
  sessionId: string | null,
  onProgress: (text: string) => void,
): Promise<ChatResponse> {
  const res = await fetch(`${API_BASE}/api/chat/stream`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message, session_id: sessionId }),
  });
  if (!res.ok || !res.body) {
    const detail = await res.json().then((d) => d.detail).catch(() => res.statusText);
    throw new Error(typeof detail === 'string' ? detail : 'Request failed');
  }
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  let result: ChatResponse | null = null;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const frames = buffer.split('\n\n');
    buffer = frames.pop() ?? '';
    for (const frame of frames) {
      if (!frame.startsWith('data: ')) continue;
      const event = JSON.parse(frame.slice(6));
      if (event.type === 'progress') onProgress(event.message);
      else if (event.type === 'result') result = event.data as ChatResponse;
      else if (event.type === 'error') throw new Error(event.message);
    }
  }
  if (!result) throw new Error('The connection ended before a result arrived.');
  return result;
}

export async function listSessions(): Promise<SessionSummary[]> {
  const res = await fetch(`${API_BASE}/api/sessions`);
  return res.ok ? res.json() : [];
}

export async function getSession(id: string): Promise<SessionDetail> {
  const res = await fetch(`${API_BASE}/api/sessions/${id}`);
  if (!res.ok) throw new Error('Session not found');
  return res.json();
}

export async function deleteSession(id: string): Promise<void> {
  await fetch(`${API_BASE}/api/sessions/${id}`, { method: 'DELETE' });
}
