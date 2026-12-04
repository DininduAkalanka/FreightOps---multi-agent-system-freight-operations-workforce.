// FreightOps AI — G2 Staging k6 Load & Availability Verification (TC-28, NFR-01, NFR-02)
// Usage:
//   k6 run -e K6_BASE_URL=http://localhost:8000 -e K6_TENANT_ID=11111111-1111-4111-8111-111111111111 \
//     -e K6_COORD_TOKEN=... -e K6_ADMIN_TOKEN=... tests/load/tc28_k6_load.js

import http from "k6/http";
import { check, sleep } from "k6";

export const options = {
  stages: [
    { duration: "15s", target: 10 },
    { duration: "45s", target: 25 },
    { duration: "15s", target: 0 },
  ],
  thresholds: {
    http_req_failed: ["rate<0.005"], // NFR-01 >= 99.5% core success
    "http_req_duration{endpoint:core}": ["p(95)<500"], // NFR-02 p95 <= 500 ms
  },
};

const BASE_URL = __ENV.K6_BASE_URL || "http://localhost:8000";
const TENANT_ID = __ENV.K6_TENANT_ID || "11111111-1111-4111-8111-111111111111";
const COORD_TOKEN = __ENV.K6_COORD_TOKEN || "";
const ADMIN_TOKEN = __ENV.K6_ADMIN_TOKEN || "";

export default function () {
  const coordHeaders = {
    Authorization: `Bearer ${COORD_TOKEN}`,
    "X-Tenant-ID": TENANT_ID,
  };
  const adminHeaders = {
    Authorization: `Bearer ${ADMIN_TOKEN}`,
    "X-Tenant-ID": TENANT_ID,
  };

  const r1 = http.get(`${BASE_URL}/health/ready`, { tags: { endpoint: "core" } });
  check(r1, { "readyz 200": (r) => r.status === 200 });

  const r2 = http.get(`${BASE_URL}/api/v1/inquiries?limit=25`, {
    headers: coordHeaders,
    tags: { endpoint: "core" },
  });
  check(r2, { "inquiries 200": (r) => r.status === 200 });

  const r3 = http.get(`${BASE_URL}/api/v1/shipments?limit=25`, {
    headers: coordHeaders,
    tags: { endpoint: "core" },
  });
  check(r3, { "shipments 200": (r) => r.status === 200 });

  const r4 = http.get(`${BASE_URL}/api/v1/customers?limit=25`, {
    headers: coordHeaders,
    tags: { endpoint: "core" },
  });
  check(r4, { "customers 200": (r) => r.status === 200 });

  const r5 = http.get(`${BASE_URL}/api/v1/metrics`, {
    headers: adminHeaders,
    tags: { endpoint: "core" },
  });
  check(r5, { "metrics 200": (r) => r.status === 200 });

  sleep(0.1);
}
