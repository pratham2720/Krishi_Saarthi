import { logger } from './logger';

export const API_BASE_URL = import.meta.env.VITE_API_BASE_URL || '';

let onUnauthorized: (() => void) | null = null;

export function setUnauthorizedHandler(handler: () => void) {
  onUnauthorized = handler;
}

export class ApiError extends Error {
  status: number;
  data: any;

  constructor(status: number, message: string, data?: any) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.data = data;
  }
}

function formatErrorMessage(errorData: any, statusText: string): string {
  if (!errorData) return statusText || 'Request failed';
  if (typeof errorData === 'string') return errorData;
  if (errorData.detail) return errorData.detail;
  if (errorData.error) return errorData.error;
  if (errorData.message) return errorData.message;

  if (typeof errorData === 'object') {
    const messages: string[] = [];
    for (const [key, val] of Object.entries(errorData)) {
      const fieldName = key.charAt(0).toUpperCase() + key.slice(1);
      if (Array.isArray(val)) {
        messages.push(`${fieldName}: ${val.join(' ')}`);
      } else if (typeof val === 'string') {
        messages.push(`${fieldName}: ${val}`);
      }
    }
    if (messages.length > 0) {
      return messages.join('\n');
    }
  }

  return statusText || 'Request failed';
}

export async function apiFetch<T = any>(endpoint: string, options: RequestInit = {}): Promise<T> {
  const url = endpoint.startsWith('http') ? endpoint : `${API_BASE_URL}${endpoint}`;
  const token = localStorage.getItem('authToken');

  const headers = new Headers(options.headers || {});
  if (!headers.has('Content-Type') && !(options.body instanceof FormData)) {
    headers.set('Content-Type', 'application/json');
  }
  if (token && !headers.has('Authorization')) {
    headers.set('Authorization', `Token ${token}`);
  }

  const response = await fetch(url, {
    ...options,
    headers,
  });

  if (response.status === 401 && !url.includes('/login') && !url.includes('/signup')) {
    if (onUnauthorized) {
      onUnauthorized();
    }
  }

  if (!response.ok) {
    let errorData: any = null;
    try {
      errorData = await response.json();
    } catch {
      errorData = await response.text();
    }
    const message = formatErrorMessage(errorData, response.statusText);
    throw new ApiError(response.status, message, errorData);
  }

  if (response.status === 204) {
    return {} as T;
  }

  return response.json();
}

export async function apiGet<T = any>(endpoint: string, options: RequestInit = {}): Promise<T> {
  return apiFetch<T>(endpoint, { ...options, method: 'GET' });
}

export async function apiPost<T = any>(endpoint: string, body?: any, options: RequestInit = {}): Promise<T> {
  return apiFetch<T>(endpoint, {
    ...options,
    method: 'POST',
    body: body instanceof FormData ? body : JSON.stringify(body),
  });
}

export async function apiPut<T = any>(endpoint: string, body?: any, options: RequestInit = {}): Promise<T> {
  return apiFetch<T>(endpoint, {
    ...options,
    method: 'PUT',
    body: body instanceof FormData ? body : JSON.stringify(body),
  });
}

export async function apiDelete<T = any>(endpoint: string, options: RequestInit = {}): Promise<T> {
  return apiFetch<T>(endpoint, { ...options, method: 'DELETE' });
}
