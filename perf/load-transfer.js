// Load test: expected everyday traffic on the transfer flow.
//   k6 run perf/load-transfer.js                      (full run, about 2 minutes)
//   k6 run -e PROFILE=smoke perf/load-transfer.js     (20-second smoke run, used in CI)
import { sleep } from 'k6';
import { createUsers, transferAndCheck } from './lib.js';

const smoke = __ENV.PROFILE === 'smoke';

export const options = {
  stages: smoke
    ? [{ duration: '5s', target: 5 }, { duration: '10s', target: 5 }, { duration: '5s', target: 0 }]
    : [{ duration: '30s', target: 20 }, { duration: '1m', target: 20 }, { duration: '30s', target: 0 }],
  thresholds: {
    http_req_failed: ['rate<0.01'],                               // under 1% errors
    'http_req_duration{name:POST /transfers}': ['p(95)<500'],     // 95% of transfers under 500 ms
    'http_req_duration{name:GET /wallets/me}': ['p(95)<300'],
    checks: ['rate>0.99'],
  },
};

export function setup() {
  return { users: createUsers(20) };
}

export default function (data) {
  transferAndCheck(data.users);
  sleep(1);   // think time between user actions
}

export function handleSummary(data) {
  return { 'perf/results/load-summary.json': JSON.stringify(data, null, 2), stdout: textSummary(data) };
}

function textSummary(data) {
  const d = data.metrics;
  const p95 = (m) => (d[m] ? d[m].values['p(95)'].toFixed(1) : 'n/a');
  return [
    '',
    `Requests:          ${d.http_reqs.values.count} (${d.http_reqs.values.rate.toFixed(1)}/s)`,
    `Error rate:        ${(d.http_req_failed.values.rate * 100).toFixed(2)}%`,
    `p95 transfer:      ${p95('http_req_duration{name:POST /transfers}')} ms`,
    `p95 wallet read:   ${p95('http_req_duration{name:GET /wallets/me}')} ms`,
    '',
  ].join('\n');
}
