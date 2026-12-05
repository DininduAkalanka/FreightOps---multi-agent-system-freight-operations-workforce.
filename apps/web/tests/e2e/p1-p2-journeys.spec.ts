import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

async function assertZeroSeriousA11yViolations(page: Page, contextLabel: string) {
  const results = await new AxeBuilder({ page })
    .withTags(["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"])
    .analyze();
  const serious = results.violations.filter(
    (v) => v.impact === "critical" || v.impact === "serious",
  );
  expect(
    serious,
    `${contextLabel}: serious/critical axe violations: ${JSON.stringify(serious, null, 2)}`,
  ).toEqual([]);
}

test.describe("FreightOps AI — Phase 1 & Phase 2 Live E2E & WCAG Journeys", () => {
  test("P1-P2: Knowledge RAG, Outbound Dispatch, Native Mail OAuth, Carrier Tracking & Invoice Variance", async ({
    page,
    request,
  }) => {
    const apiBaseUrl = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
    const capsRes = await request.get(`${apiBaseUrl}/api/v1/system/capabilities`);
    expect(capsRes.ok()).toBe(true);
    const caps = (await capsRes.json()) as {
      phase: string;
      p1_capabilities?: Record<string, boolean>;
      p2_capabilities?: Record<string, boolean>;
    };

    const allEnabled = Boolean(
      caps.p1_capabilities?.knowledge_rag &&
        caps.p1_capabilities?.outbound_send &&
        caps.p1_capabilities?.native_mail &&
        caps.p1_capabilities?.carrier_tracking &&
        caps.p2_capabilities?.invoice_reconciliation,
    );

    if (process.env.REQUIRE_P1_P2_E2E === "1") {
      expect(
        allEnabled,
        `REQUIRE_P1_P2_E2E=1 set, expected all P1/P2 flags active but got: ${JSON.stringify(caps)}`,
      ).toBe(true);
    } else if (!allEnabled) {
      test.skip(true, "Skipping P1/P2 E2E because P1/P2 feature flags are disabled in this P0 stack.");
      return;
    }

    // Verify SRE Prometheus exposition on live Compose API before UI journeys.
    const promRes = await request.get(`${apiBaseUrl}/metrics/prometheus`);
    expect(promRes.ok()).toBe(true);
    const promText = await promRes.text();
    for (const metricName of [
      "freightops_http_requests_total",
      "freightops_http_request_duration_seconds_bucket",
      "freightops_ai_kill_switch_enabled",
      "freightops_db_pool_size",
    ]) {
      expect(promText).toContain(metricName);
    }

    const server5xx: Array<{ url: string; status: number }> = [];
    const pageErrors: string[] = [];
    page.on("pageerror", (err) => pageErrors.push(err.message));
    page.on("response", (res) => {
      if (res.status() >= 500) server5xx.push({ url: res.url(), status: res.status() });
    });

    const suffix = Date.now().toString(36).slice(-5);
    await page.goto("/");

    // --- FR-28 KNOWLEDGE RAG (Draft -> MFA Approve -> Grounded Citation & Abstention) ---
    await page.getByRole("button", { name: "Demo Pricing Officer" }).click();
    await expect(page.getByText(/Signed in as.*Acme Pricing/i)).toBeVisible();

    const nav = page.getByRole("navigation");
    const main = page.getByRole("main");

    await nav.getByRole("button", { name: /Knowledge & SOPs/i }).click();
    const sopTitle = `Lithium Battery SOP ${suffix}`;
    await page.locator("#sop-title-input").fill(sopTitle);
    await page
      .locator("#sop-content-input")
      .fill(
        "[Page 1] # Packaging Controls\nApply IATA PI 965 / UN3481 packaging checks and insulated terminals for lithium batteries.",
      );
    await page.getByRole("button", { name: "Create Draft SOP" }).click();
    await expect(page.getByText(/Created draft SOP/i)).toBeVisible();

    await page.getByRole("button", { name: "Demo Reviewer (MFA)" }).click();
    await expect(page.getByText(/Signed in as.*Acme Reviewer/i)).toBeVisible();
    await nav.getByRole("button", { name: /Knowledge & SOPs/i }).click();
    await page.locator("tr", { hasText: sopTitle }).getByRole("button", { name: "Approve" }).click();
    await expect(page.getByText(/Approved SOP/i)).toBeVisible();

    await page.getByRole("button", { name: "Demo Coordinator" }).click();
    await expect(page.getByText(/Signed in as.*Acme Coordinator/i)).toBeVisible();
    await nav.getByRole("button", { name: /Knowledge & SOPs/i }).click();
    await page
      .locator("#sop-query-input")
      .fill("What packaging controls apply to lithium UN3481 shipments?");
    await page.getByRole("button", { name: "Ask SOP RAG" }).click();
    await expect(page.getByText(/Grounded Citations \(/i)).toBeVisible();
    await expect(main.getByText(sopTitle).first()).toBeVisible();

    // Live-rate question must safely abstain rather than hallucinate pricing.
    await page.locator("#sop-query-input").fill("What is our spot ocean freight rate per TEU today?");
    await page.getByRole("button", { name: "Ask SOP RAG" }).click();
    await expect(page.getByText(/Abstained \(/i)).toBeVisible();
    await assertZeroSeriousA11yViolations(page, "P1 Knowledge RAG");

    // --- FR-25 CARRIER TRACKING (Observed timeline, as-of timestamp, zero guessed ETA) ---
    await nav.getByRole("button", { name: /Shipments & Exceptions/i }).click();
    await page.getByRole("button", { name: "Sync Tracking" }).first().click();
    await expect(page.getByText(/Tracking Timeline/i)).toBeVisible();
    await expect(page.getByText(/Observed ETA:/i)).toBeVisible();
    await assertZeroSeriousA11yViolations(page, "P1 Carrier Tracking");

    // --- FR-26 FLAG-GATED OUTBOUND DISPATCH ---
    await nav.getByRole("button", { name: /Quotations & Rates/i }).click();
    await page.locator("li", { hasText: "approved" }).first().getByRole("button", { name: "Inspect Lines" }).click();
    await expect(page.getByText(/Flag-Gated Outbound Dispatch \(FR-26 · Enabled\)/i)).toBeVisible();
    await page.locator("#outbound-recipient-email").fill(`e2e-${suffix}@client.example.invalid`);
    await page.getByRole("button", { name: "Send Approved Quote" }).click();
    await expect(page.getByText(/Dispatched approved quote rev/i)).toBeVisible();
    await assertZeroSeriousA11yViolations(page, "P1 Outbound Dispatch");

    // --- FR-27 P2 INVOICE RECONCILIATION VARIANCE ENGINE (Zero Payment Action) ---
    await page.getByRole("button", { name: "Demo Reviewer (MFA)" }).click();
    await expect(page.getByText(/Signed in as.*Acme Reviewer/i)).toBeVisible();
    await nav.getByRole("button", { name: /Finance Variance/i }).click();
    await expect(page.getByText("Read-Only Variance · No Payment Action")).toBeVisible();
    const invNum = `INV-E2E-${suffix}`;
    await page.locator("#fin-inv-num").fill(invNum);
    await page.getByRole("button", { name: "Compare Invoice Variance" }).click();
    await expect(page.getByText(new RegExp(`Reconciled ${invNum}:`, "i"))).toBeVisible();
    const invRow = page.locator("tr", { hasText: invNum });
    await expect(invRow).toContainText("Never Authorized");
    await invRow.getByRole("button", { name: "Acknowledge (No Pay)" }).click();
    await expect(page.getByText(new RegExp(`Acknowledged variance for ${invNum}`, "i"))).toBeVisible();
    await assertZeroSeriousA11yViolations(page, "P2 Invoice Variance Reconciliation");

    // --- FR-24 NATIVE MAIL OAUTH CONNECTOR (Settings & Privacy -> Consent -> Callback -> Sync -> Revoke) ---
    await page.getByRole("button", { name: "Demo Admin (MFA)" }).click();
    await expect(page.getByText(/Signed in as.*Acme.*Admin/i)).toBeVisible();
    await nav.getByRole("button", { name: /Settings & Privacy/i }).click();
    const mailboxEmail = `e2e-${suffix}@client.example.invalid`;
    await page.locator("#oauth-mailbox-input").fill(mailboxEmail);
    await page.locator("#oauth-binding-input").fill(`acct-e2e-${suffix}`);
    await page.getByRole("button", { name: "Start OAuth Consent" }).click();
    await expect(page.getByText(/Started OAuth consent flow/i)).toBeVisible();
    await page.getByRole("button", { name: "Complete Callback" }).click();
    await expect(page.getByText(/Fernet-encrypted token reference/i)).toBeVisible();
    const mailItem = page.locator("li", { hasText: mailboxEmail });
    await mailItem.getByRole("button", { name: "Sync Mail" }).click();
    await expect(page.getByText(/Synced \d+ messages/i)).toBeVisible();
    await mailItem.getByRole("button", { name: "Revoke" }).click();
    await expect(page.getByText(/Revoked OAuth token/i)).toBeVisible();
    await assertZeroSeriousA11yViolations(page, "P1 Native Mail OAuth");

    expect(server5xx, `Unexpected 5xx API responses: ${JSON.stringify(server5xx)}`).toEqual([]);
    expect(pageErrors).toEqual([]);
  });
});
