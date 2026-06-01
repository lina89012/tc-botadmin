const API_BASE = import.meta.env.VITE_API_BASE || 'http://localhost:8000';
const tokenKey = 'rental_bot_token';

export function getToken() { return localStorage.getItem(tokenKey); }
export function setToken(t) { localStorage.setItem(tokenKey, t); }
export function clearToken() { localStorage.removeItem(tokenKey); }

async function request(path, opts = {}) {
  const headers = { 'Content-Type': 'application/json', ...(opts.headers || {}) };
  const token = getToken();
  if (token) headers.Authorization = `Bearer ${token}`;

  const res = await fetch(`${API_BASE}${path}`, { ...opts, headers });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(`${res.status} ${text}`);
  }
  return res.json();
}

export async function login(username, password) {
  const body = new URLSearchParams();
  body.set('username', username);
  body.set('password', password);
  const res = await fetch(`${API_BASE}/api/auth/login`, { method: 'POST', body });
  if (!res.ok) throw new Error('Неверный логин или пароль');
  const data = await res.json();
  setToken(data.access_token);
  return data;
}

export const api = {
  listContracts:   () => request('/api/contracts'),
  createContract:  (body) => request('/api/contracts', { method: 'POST', body: JSON.stringify(body) }),
  updateContract:  (id, body) => request(`/api/contracts/${id}`, { method: 'PATCH', body: JSON.stringify(body) }),
  listImpEx:       () => request('/api/requests/import-export'),
  listWork:        () => request('/api/requests/work'),
  listPass:        () => request('/api/requests/pass'),
  listMessages:    () => request('/api/messages'),
  markHandled:     (id) => request(`/api/messages/${id}/handled`, { method: 'POST' }),
};
