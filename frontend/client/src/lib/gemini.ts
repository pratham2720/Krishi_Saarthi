import { apiPost } from './api';

let currentSessionId: string | null = null;

export async function askCropQuestion(question: string): Promise<string> {
  try {
    const data = await apiPost<{ response: string; sessionId?: string }>('/api/', {
      question,
      sessionId: currentSessionId,
    });
    if (data.sessionId) {
      currentSessionId = data.sessionId;
    }
    return data.response;
  } catch (error: any) {
    throw new Error(error?.message || 'Failed to get answer from agricultural assistant.');
  }
}

export async function clearConversationHistory(): Promise<void> {
  if (!currentSessionId) return;
  try {
    await apiPost('/api/', {
      question: 'clear',
      clearHistory: true,
      sessionId: currentSessionId,
    });
  } catch {
    // Ignore clear errors
  }
}
