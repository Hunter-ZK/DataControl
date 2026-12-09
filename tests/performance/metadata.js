import http from 'k6/http';
import { check, sleep } from 'k6';

const base = __ENV.DC_BASE_URL || 'http://127.0.0.1:8000';
const tokens = (__ENV.DC_TEST_TOKENS || '').split(',').filter(Boolean);
if (!tokens.length) throw new Error('Set DC_TEST_TOKENS to synthetic user session tokens');
const vus = Number(__ENV.DC_VUS || '10');
export const options = {
  vus,
  duration: __ENV.DC_DURATION || '60s',
  thresholds: {
    http_req_duration: ['p(95)<1000'],
    http_req_failed: ['rate<0.001'],
    checks: ['rate>0.999'],
  },
};
export default function () {
  const token = tokens[(__VU - 1) % tokens.length];
  const response = http.get(base + '/api/v1/tables/page?limit=20', {
    headers: { Authorization: 'Bearer ' + token },
    tags: { name: 'metadata_page' },
  });
  check(response, { 'metadata page authorized': r => r.status === 200 });
  sleep(1);
}
