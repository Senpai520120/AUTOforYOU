// Visitors walking through the main pages, ramping to 50 virtual users (readiness.yml, job "load").
//
// A shared GitHub runner runs the whole stack and k6 on the same few cores: it is not the production server.
// The thresholds catch a collapse (errors, pages that take seconds), they do not measure real capacity.
//
// The request limits are relaxed by E2E_RELAX_THROTTLES on the stand: all visitors share one address here.
import { check, sleep } from 'k6';
import http from 'k6/http';

const BASE_URL = __ENV.BASE_URL || 'http://localhost';
// Seeded by e2e_seed.
const MODEL_PAGE = '/prigon/e2e-toyota-camry';
const CATALOGUE = '/ua';
const THINK_MIN_SECONDS = 2;
const THINK_SPREAD_SECONDS = 4;

const CALCULATION = JSON.stringify({
  auction_price_usd: '5000',
  fuel_type: 'petrol',
  engine_cc: 2000,
  vehicle_year: 2018,
  auction: 'copart',
  auction_location: 'general',
  us_port: 'houston',
  eu_port: 'klaipeda',
});

export const options = {
  stages: [
    { duration: '1m', target: 50 },
    { duration: '1m45s', target: 50 },
    { duration: '15s', target: 0 },
  ],
  thresholds: {
    http_req_failed: ['rate<0.01'],
    'http_req_duration{kind:page}': ['p(95)<800'],
    'http_req_duration{kind:api}': ['p(95)<500'],
  },
};

function think() {
  sleep(THINK_MIN_SECONDS + Math.random() * THINK_SPREAD_SECONDS);
}

function open(path) {
  const response = http.get(`${BASE_URL}${path}`, { tags: { kind: 'page', name: path } });
  check(response, { 'page answers 200': (r) => r.status === 200 });
  think();
}

function calculate() {
  const response = http.post(`${BASE_URL}/api/v1/pricing/calculate/`, CALCULATION, {
    headers: { 'Content-Type': 'application/json' },
    tags: { kind: 'api', name: 'calculate' },
  });
  check(response, { 'calculation answers 200': (r) => r.status === 200 });
  think();
}

export default function () {
  open('/');
  open('/calculator');
  calculate();
  open(MODEL_PAGE);
  open(CATALOGUE);
}
