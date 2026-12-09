// Stress test: push past normal load in steps to find where the transfer flow starts to break.
//   k6 run perf/stress-transfer.js
// Read the result step by step: the breaking point is where p95 latency climbs sharply
// or errors appear while throughput (requests per second) stops growing.
import { sleep } from 'k6';
import { createUsers, transferAndCheck } from './lib.js';

export const options = {
  stages: [
    { duration: '30s', target: 20 },
    { duration: '30s', target: 50 },
    { duration: '30s', target: 100 },
    { duration: '30s', target: 150 },
    { duration: '30s', target: 0 },     // recovery: does the system come back cleanly?
  ],
  thresholds: {
    // Recorded, not enforced: a stress test is expected to cross them.
    http_req_failed: [{ threshold: 'rate<0.05', abortOnFail: false }],
    'http_req_duration{name:POST /transfers}': [{ threshold: 'p(95)<1500', abortOnFail: false }],
  },
};

export function setup() {
  return { users: createUsers(50) };
}

export default function (data) {
  transferAndCheck(data.users);
  sleep(0.5);
}

export function handleSummary(data) {
  return { 'perf/results/stress-summary.json': JSON.stringify(data, null, 2) };
}
