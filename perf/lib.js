// Shared helpers for the k6 scripts.
import http from 'k6/http';
import { check, fail } from 'k6';

export const BASE_URL = __ENV.BASE_URL || 'http://localhost:8000';
const JSON_HEADERS = { 'Content-Type': 'application/json' };

function uuid() {
  return 'xxxxxxxxxxxx4xxxyxxxxxxxxxxxxxxx'.replace(/[xy]/g, (c) => {
    const r = (Math.random() * 16) | 0;
    return (c === 'x' ? r : (r & 0x3) | 0x8).toString(16);
  });
}

// Creates `count` funded users before the test starts and returns their emails and tokens.
export function createUsers(count, fundEach = '5000.00') {
  const users = [];
  const run = Date.now();
  for (let i = 0; i < count; i++) {
    const email = `perf.${run}.${i}@example.com`;
    const password = 'Perf-Passw0rd';
    const reg = http.post(`${BASE_URL}/auth/register`, JSON.stringify({ email, name: `Perf User ${i}`, password }), { headers: JSON_HEADERS });
    if (reg.status !== 201) fail(`register failed: ${reg.status} ${reg.body}`);
    const login = http.post(`${BASE_URL}/auth/login`, JSON.stringify({ email, password }), { headers: JSON_HEADERS });
    const token = login.json('access_token');
    const top = http.post(`${BASE_URL}/wallets/topup`, JSON.stringify({ amount: fundEach, method: 'FPX' }), {
      headers: { ...JSON_HEADERS, Authorization: `Bearer ${token}`, 'Idempotency-Key': uuid() },
    });
    if (top.status !== 201) fail(`top-up failed: ${top.status} ${top.body}`);
    users.push({ email, token });
  }
  return users;
}

// One user journey: send RM1.00 to the next user, then check the balance.
export function transferAndCheck(users) {
  const i = (__VU - 1) % users.length;
  const sender = users[i];
  const receiver = users[(i + 1) % users.length];
  const auth = { ...JSON_HEADERS, Authorization: `Bearer ${sender.token}` };

  const t = http.post(`${BASE_URL}/transfers`, JSON.stringify({ to_email: receiver.email, amount: '1.00' }),
    { headers: auth, tags: { name: 'POST /transfers' } });
  check(t, { 'transfer is 201': (r) => r.status === 201 });

  const w = http.get(`${BASE_URL}/wallets/me`, { headers: auth, tags: { name: 'GET /wallets/me' } });
  check(w, { 'wallet is 200': (r) => r.status === 200 });
}
