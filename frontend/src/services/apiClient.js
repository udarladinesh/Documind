/**
 * Centralized API client for DocuMind.
 *
 * MVP Token Storage Note:
 * The JWT bearer token is stored in `localStorage` under `documind_access_token`
 * so sessions persist across page reloads. In production deployments, consider
 * HttpOnly, Secure, SameSite cookies managed by the backend.
 */

const TOKEN_STORAGE_KEY = 'documind_access_token';

function normalizeBaseUrl(rawUrl) {
  const fallback = 'http://127.0.0.1:8000/api';
  const trimmed = (rawUrl || fallback).trim().replace(/\/+$/, '');
  return trimmed.endsWith('/api') ? trimmed : `${trimmed}/api`;
}

export const API_BASE_URL = normalizeBaseUrl(import.meta.env.VITE_API_BASE_URL);

export class ApiError extends Error {
  constructor(message, status, data = null) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.data = data;
  }
}

let unauthorizedHandler = null;

export function setUnauthorizedHandler(handler) {
  unauthorizedHandler = handler;
}

export function getStoredToken() {
  try {
    return localStorage.getItem(TOKEN_STORAGE_KEY);
  } catch {
    return null;
  }
}

export function setStoredToken(token) {
  try {
    if (token) {
      localStorage.setItem(TOKEN_STORAGE_KEY, token);
    } else {
      localStorage.removeItem(TOKEN_STORAGE_KEY);
    }
  } catch {
    // Ignore storage failures in restricted browser modes
  }
}

export function clearStoredToken() {
  setStoredToken(null);
}

function buildUrl(path) {
  const cleanPath = path.startsWith('/') ? path : `/${path}`;
  return `${API_BASE_URL}${cleanPath}`;
}

async function parseErrorMessage(response) {
  try {
    const data = await response.json();
    if (typeof data?.detail === 'string') {
      return { message: data.detail, data };
    }
    if (Array.isArray(data?.detail) && data.detail.length > 0) {
      const firstMsg = data.detail[0]?.msg || 'Validation error.';
      return { message: firstMsg, data };
    }
    if (typeof data?.message === 'string') {
      return { message: data.message, data };
    }
    return { message: `Request failed with status ${response.status}.`, data };
  } catch {
    return { message: `Request failed with status ${response.status}.`, data: null };
  }
}

function handleUnauthorized(status, skipUnauthorizedCallback) {
  if (status === 401 && !skipUnauthorizedCallback && typeof unauthorizedHandler === 'function') {
    unauthorizedHandler();
  }
}

const DEFAULT_TIMEOUT_MS = 30000;
const LONG_TIMEOUT_MS = 90000;

function resolveTimeout(path, explicitTimeout) {
  if (typeof explicitTimeout === 'number') return explicitTimeout;
  const longPaths = ['/chat/ask', '/summarize', '/compare', '/suggested-questions', '/export'];
  return longPaths.some((segment) => path.includes(segment))
    ? LONG_TIMEOUT_MS
    : DEFAULT_TIMEOUT_MS;
}

export async function apiRequest(path, options = {}) {
  const {
    method = 'GET',
    body,
    headers = {},
    auth = true,
    skipUnauthorizedCallback = false,
    timeoutMs,
  } = options;

  const requestHeaders = { ...headers };
  if (auth) {
    const token = getStoredToken();
    if (token) {
      requestHeaders.Authorization = `Bearer ${token}`;
    }
  }

  let payload = body;
  if (body !== undefined && !(body instanceof FormData) && typeof body !== 'string') {
    requestHeaders['Content-Type'] = 'application/json';
    payload = JSON.stringify(body);
  }

  const controller = new AbortController();
  const timeout = resolveTimeout(path, timeoutMs);
  const timerId = setTimeout(() => controller.abort(), timeout);

  let response;
  try {
    response = await fetch(buildUrl(path), {
      method,
      headers: requestHeaders,
      body: payload,
      signal: controller.signal,
    });
  } catch (err) {
    if (err?.name === 'AbortError') {
      throw new ApiError('The request timed out. Please try again.', 408);
    }
    throw new ApiError(
      'Unable to reach the DocuMind server. Ensure the backend is running.',
      0,
    );
  } finally {
    clearTimeout(timerId);
  }

  if (!response.ok) {
    const { message, data } = await parseErrorMessage(response);
    handleUnauthorized(response.status, skipUnauthorizedCallback);
    throw new ApiError(message, response.status, data);
  }

  if (response.status === 204) {
    return null;
  }

  const contentType = response.headers.get('content-type') || '';
  if (contentType.includes('application/json')) {
    return response.json();
  }
  return response.text();
}

export async function apiBlobRequest(path, options = {}) {
  const {
    method = 'GET',
    body,
    headers = {},
    auth = true,
    skipUnauthorizedCallback = false,
    timeoutMs,
  } = options;

  const requestHeaders = { ...headers };
  if (auth) {
    const token = getStoredToken();
    if (token) {
      requestHeaders.Authorization = `Bearer ${token}`;
    }
  }

  let payload = body;
  if (body !== undefined && typeof body !== 'string') {
    requestHeaders['Content-Type'] = 'application/json';
    payload = JSON.stringify(body);
  }

  const controller = new AbortController();
  const timeout = resolveTimeout(path, timeoutMs);
  const timerId = setTimeout(() => controller.abort(), timeout);

  let response;
  try {
    response = await fetch(buildUrl(path), {
      method,
      headers: requestHeaders,
      body: payload,
      signal: controller.signal,
    });
  } catch (err) {
    if (err?.name === 'AbortError') {
      throw new ApiError('The file request timed out. Please try again.', 408);
    }
    throw new ApiError(
      'Unable to reach the DocuMind server. Ensure the backend is running.',
      0,
    );
  } finally {
    clearTimeout(timerId);
  }

  if (!response.ok) {
    const { message, data } = await parseErrorMessage(response);
    handleUnauthorized(response.status, skipUnauthorizedCallback);
    throw new ApiError(message, response.status, data);
  }

  const blob = await response.blob();
  const disposition = response.headers.get('content-disposition') || '';
  const match = disposition.match(/filename\*?=(?:UTF-8'')?["']?([^"';]+)["']?/i);
  const filename = match ? decodeURIComponent(match[1]) : null;
  return { blob, filename };
}

export function apiUploadWithProgress(path, formData, onProgress) {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open('POST', buildUrl(path));
    xhr.timeout = 120000;

    const token = getStoredToken();
    if (token) {
      xhr.setRequestHeader('Authorization', `Bearer ${token}`);
    }

    xhr.upload.onprogress = (event) => {
      if (event.lengthComputable && typeof onProgress === 'function') {
        const percent = Math.round((event.loaded / event.total) * 100);
        onProgress(percent);
      }
    };

    xhr.onload = () => {
      let data = null;
      try {
        data = xhr.responseText ? JSON.parse(xhr.responseText) : null;
      } catch {
        data = null;
      }

      if (xhr.status >= 200 && xhr.status < 300) {
        resolve(data);
        return;
      }

      handleUnauthorized(xhr.status, false);
      const message =
        typeof data?.detail === 'string'
          ? data.detail
          : `Upload failed with status ${xhr.status}.`;
      reject(new ApiError(message, xhr.status, data));
    };

    xhr.onerror = () => {
      reject(
        new ApiError(
          'Network error during upload. Ensure the backend server is running.',
          0,
        ),
      );
    };

    xhr.ontimeout = () => {
      reject(
        new ApiError(
          'Upload timed out while processing the PDF. Please try again.',
          408,
        ),
      );
    };

    xhr.send(formData);
  });
}
