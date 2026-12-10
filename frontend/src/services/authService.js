import { apiRequest } from './apiClient';

export function registerUser({ name, email, password }) {
  return apiRequest('/auth/register', {
    method: 'POST',
    body: { name, email, password },
    auth: false,
  });
}

export function loginUser({ email, password }) {
  return apiRequest('/auth/login', {
    method: 'POST',
    body: { email, password },
    auth: false,
    skipUnauthorizedCallback: true,
  });
}

export function fetchCurrentUser() {
  return apiRequest('/auth/me', {
    method: 'GET',
    auth: true,
  });
}
