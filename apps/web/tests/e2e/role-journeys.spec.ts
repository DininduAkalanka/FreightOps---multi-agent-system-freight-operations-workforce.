import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

const SYNTHETIC_RATE_CSV = [
  "rate_ref,carrier_ref,mode,origin_namespace,origin_code,destination_namespace,destination_code,service,basis,min_qty,max_qty,currency,unit_amount,minimum_charge,effective_from,effective_to,priority,surcharge_rule_ref,volumetric_divisor_ref",
  "AIR-E2E-1,CARR-SYNTH,air,IATA,FRA,IATA,ORD,STANDARD,per_kg,0,5000,USD,3.00,100.00,2026-01-01,2099-12-31,100,SUR_DEMO,VOL_DEMO_6000",
].join("\n");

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

async function signInAs(page: Page, persona: string, name: RegExp) {
  await page.getByRole("button", { name: persona }).click();
  await expect(page.getByText(name)).toBeVisible();
}

test.describe("FreightOps AI — Live All-Role E2E & WCAG Journeys", () => {
  test("J1: Unauthenticated UX, desktop+360px responsive layout & WCAG audit", async ({
    page,
  }) => {
    const consoleErrors: string[] = [];
    const pageErrors: string[] = [];
    page.on("console", (msg) => {
      if (msg.type() === "error") consoleErrors.push(msg.text());
    });
    page.on("pageerror", (err) => pageErrors.push(err.message));

    await page.goto("/");
    await expect(
      page.getByRole("heading", { name: /FreightOps AI — Operations Workspace/i }),
    ).toBeVisible();

    // Unauthenticated tab clicks must guide user rather than silently do nothing.
    const nav = page.getByRole("navigation");
    for (const label of ["Inbox", "Inquiries", "Quotations & Rates", "Review Queue"]) {
      await nav.getByRole("button", { name: label }).click();
      await expect(page.getByText(/Quick Local Sign-In/i).first()).toBeVisible();
    }

    await nav.getByRole("button", { name: "Overview" }).click();
    await expect(page.getByRole("heading", { name: "Module Implementation Status" })).toBeVisible();
    await assertZeroSeriousA11yViolations(page, "Overview (Desktop 1280px)");

    // Mobile 360px responsive check (TC-31: zero horizontal page overflow).
    await page.setViewportSize({ width: 360, height: 780 });
    const hasOverflow = await page.evaluate(
      () => document.documentElement.scrollWidth > document.documentElement.clientWidth,
    );
    expect(hasOverflow, "Desktop/mobile 360px viewport must not overflow horizontally").toBe(false);
    await assertZeroSeriousA11yViolations(page, "Overview (Mobile 360px)");

    expect(consoleErrors).toEqual([]);
    expect(pageErrors).toEqual([]);
  });
});

// One journey in order: a later test uses records made by an earlier one, so a failure skips the rest.
// Records carry the suffix and rows are picked by content, so the journey can run again on used data.
test.describe.serial("FreightOps AI — Live Cross-Role Journey (J2-J5)", () => {
  const suffix = Date.now().toString(36).slice(-5);
  const rateName = `E2E Air Tariff ${suffix}`;
  let server5xx: Array<{ url: string; status: number }> = [];
  let pageErrors: string[] = [];

  test.beforeEach(({ page }) => {
    server5xx = [];
    pageErrors = [];
    page.on("pageerror", (err) => pageErrors.push(err.message));
    page.on("response", (res) => {
      if (res.status() >= 500) server5xx.push({ url: res.url(), status: res.status() });
    });
  });

  test.afterEach(() => {
    expect(server5xx, `Unexpected 5xx API responses: ${JSON.stringify(server5xx)}`).toEqual([]);
    expect(pageErrors).toEqual([]);
  });

  test("J2a: Coordinator reviews the inbox and a request, and cannot import rates", async ({
    page,
  }) => {
    const nav = page.getByRole("navigation");
    const main = page.getByRole("main");
    await page.goto("/");
    await signInAs(page, "Demo Coordinator", /Signed in as.*Acme Coordinator/i);
    await expect(page.locator("#tenant-switcher")).toContainText("Acme Freight Synthetic");

    // Verify token is NEVER written to WebStorage (SEC-01).
    const storageCounts = await page.evaluate(() => ({
      ls: window.localStorage.length,
      ss: window.sessionStorage.length,
    }));
    expect(storageCounts).toEqual({ ls: 0, ss: 0 });

    // Inbox tab: inspect email & extract inquiry.
    await expect(page.getByRole("heading", { name: /Smart Logistics Inbox/i })).toBeVisible();
    const inspectBtn = page.getByRole("button", { name: "Inspect" }).first();
    await inspectBtn.click();
    await expect(page.getByText(/Attachments \(/i)).toBeVisible();
    await assertZeroSeriousA11yViolations(page, "Coordinator Inbox");

    // Offline state: connectivity loss is announced and failed requests show a typed network error.
    await page.context().setOffline(true);
    await expect(page.locator("#offline-banner")).toContainText("Offline:");
    await inspectBtn.click();
    await expect(page.getByRole("main").getByRole("alert")).toContainText("failed (network)");
    await page.context().setOffline(false);
    await expect(page.locator("#offline-banner")).toHaveCount(0);
    await inspectBtn.click();
    await expect(page.getByRole("main").getByRole("alert")).toHaveCount(0);

    // Inbox triage (UX): received time, type and review columns plus allowlisted server-side filters.
    await expect(page.getByRole("columnheader", { name: "Received (UTC)" })).toBeVisible();
    await expect(page.getByRole("columnheader", { name: "Needs Review" })).toBeVisible();
    const filteredInbox = page.waitForResponse((res) =>
      res.url().includes("/api/v1/emails?scan_state=clean"),
    );
    await page.locator("#inbox-scan-filter").selectOption("clean");
    expect((await filteredInbox).status()).toBe(200);
    // Simulate a second page; signed cursors themselves are covered by the backend tests.
    const isInboxList = (url: URL) => url.pathname === "/api/v1/emails";
    await page.route(isInboxList, async (route) => {
      const url = new URL(route.request().url());
      const isSecondPage = url.searchParams.get("cursor") === "e2e-cursor";
      url.searchParams.delete("cursor");
      const response = await route.fetch({ url: url.toString() });
      const body = await response.json();
      const json = isSecondPage
        ? {
            items: [
              { ...body.items[0], id: crypto.randomUUID(), subject: "E2E second page message" },
            ],
            next_cursor: null,
            has_more: false,
          }
        : { ...body, next_cursor: "e2e-cursor", has_more: true };
      await route.fulfill({ response, json });
    });
    const unfilteredInbox = page.waitForResponse((res) => res.url().endsWith("/api/v1/emails"));
    await page.locator("#inbox-scan-filter").selectOption("");
    expect((await unfilteredInbox).status()).toBe(200);
    await expect(inspectBtn).toBeVisible();
    const loadMore = page.getByRole("button", { name: "Load More Messages" });
    await loadMore.click();
    await expect(page.getByRole("cell", { name: "E2E second page message" })).toBeVisible();
    await expect(inspectBtn).toBeVisible();
    await expect(loadMore).toHaveCount(0);
    await page.unroute(isInboxList);

    // Open the seeded email's inquiry, auto-populated fields check (DEF-FE-02), correct & confirm.
    await main
      .getByRole("row", { name: /Air RFQ FRA to ORD 350 kg/ })
      .getByRole("button", { name: "Open Linked Inquiry" })
      .click();
    await expect(
      page.getByRole("heading", { name: /Inquiry Extraction & Split-Source Review/i }),
    ).toBeVisible();
    await expect(page.locator("#inq-origin")).toHaveValue("FRA");
    await expect(page.locator("#inq-dest")).toHaveValue("ORD");
    await page.locator("#inq-weight").fill("350");
    await page.locator("#inq-reason").fill(`E2E verified 350 kg (${suffix})`);
    await page.getByRole("button", { name: "Save New Revision" }).click();
    await expect(page.getByText(/Saved immutable revision/i)).toBeVisible();
    await page.getByRole("button", { name: /Confirm Revision/i }).click();
    await expect(page.getByText(/Confirmed revision.*status: confirmed/i)).toBeVisible();
    // FR-08 provenance: the newest immutable revision shows human origin, reason and confirmer.
    const newestRevision = page.getByTestId("inquiry-revision").first();
    await expect(newestRevision).toContainText("Human-corrected · current");
    await expect(newestRevision).toContainText(`Correction reason: E2E verified 350 kg (${suffix})`);
    await expect(newestRevision).toContainText(
      /Human confirmation: \d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC by user [0-9a-f]{8}\./,
    );
    await expect(main).toContainText("Current values: Human-corrected (revision");
    await assertZeroSeriousA11yViolations(page, "Coordinator Inquiry Review");

    // FR-08/FR-23 manual entry: a request typed by hand is saved unconfirmed, with gaps listed.
    await main.getByRole("button", { name: "New Request" }).click();
    await page.getByLabel("Transport mode").selectOption("air");
    await page.getByLabel("Origin code type", { exact: true }).selectOption("IATA");
    await page.getByLabel("Origin code", { exact: true }).fill("fra");
    await assertZeroSeriousA11yViolations(page, "Coordinator Manual Request Form");
    await page.getByRole("button", { name: "Save Request" }).click();
    await expect(page.getByText(/Saved the request as revision 1/)).toBeVisible();
    await expect(main).toContainText("Missing required fields: destination, gross_weight");
    await expect(main).toContainText("Current values: Manual entry (no AI values)");
    await expect(page.locator("#inq-origin")).toHaveValue("FRA");
    await expect(page.locator("#inq-origin-type")).toHaveValue("IATA");
    // The newest request is first in the list, and opens from there.
    await main.getByRole("button", { name: "Review", exact: true }).first().click();
    await expect(main).toContainText("Current values: Manual entry (no AI values)");

    // Coordinator RBAC negative check on Quotations & Rates CSV import -> must be 403 blocked.
    await nav.getByRole("button", { name: /Quotations & Rates/i }).click();
    await page.locator("#rate-version-name").fill(`Unauthorized Coord Tariff ${suffix}`);
    await page.locator("#rate-csv-input").fill(SYNTHETIC_RATE_CSV);
    await page.getByRole("button", { name: "Validate & Import Draft" }).click();
    await expect(main.getByRole("alert")).toContainText("403");

    // Unsaved-changes guard: leaving the unimported rate draft must ask before discarding it.
    const unsavedPrompts: string[] = [];
    page.once("dialog", async (dialog) => {
      unsavedPrompts.push(`${dialog.type()}: ${dialog.message()}`);
      await dialog.accept();
    });
    await nav.getByRole("button", { name: /Shipments & Exceptions/i }).click();
    await expect.poll(() => unsavedPrompts).toEqual([
      "confirm: You have unsaved changes on this screen. Leave and discard them?",
    ]);
    await expect(page.getByLabel("Customer Name")).toBeVisible();
  });

  test("J2b: Coordinator handles a shipment, its documents and a mismatch", async ({ page }) => {
    const nav = page.getByRole("navigation");
    const main = page.getByRole("main");
    await page.goto("/");
    await signInAs(page, "Demo Coordinator", /Signed in as.*Acme Coordinator/i);

    // Shipments & Exceptions tab (DEF-FE-03): create Customer + Manual Shipment + advance milestone.
    await nav.getByRole("button", { name: /Shipments & Exceptions/i }).click();
    const custRef = `E2E-CUST-${suffix}`;
    const shipRef = `E2E-SHP-${suffix}`;
    await page.getByLabel("Customer Name").fill(`E2E Customer ${suffix}`);
    await page.getByLabel("Customer Reference").fill(custRef);
    await page.getByLabel("Customer Email").fill(`ops-${suffix}@example.invalid`);
    await page.getByRole("button", { name: "Add Customer" }).click();
    await expect(page.getByText("Created tenant-scoped customer record.")).toBeVisible();
    await expect(page.getByText(custRef).first()).toBeVisible();

    await page.getByLabel("Shipment Customer").selectOption({ label: custRef });
    await page.getByLabel("Shipment Reference").fill(shipRef);
    await page.getByLabel("Shipment Origin").fill("FRA");
    await page.getByLabel("Shipment Destination").fill("ORD");
    // Simulate a second shipment page; signed cursors themselves are covered by the backend tests.
    const isShipmentList = (url: URL) => url.pathname === "/api/v1/shipments";
    const pagedShipRef = `E2E-PAGE2-${suffix}`;
    await page.route(isShipmentList, async (route) => {
      if (route.request().method() !== "GET") return route.continue();
      const url = new URL(route.request().url());
      const isSecondPage = url.searchParams.get("cursor") === "e2e-ship-cursor";
      url.searchParams.delete("cursor");
      const response = await route.fetch({ url: url.toString() });
      const body = await response.json();
      const json = isSecondPage
        ? {
            items: [{ ...body.items[0], id: crypto.randomUUID(), external_ref: pagedShipRef }],
            next_cursor: null,
            has_more: false,
          }
        : { ...body, next_cursor: "e2e-ship-cursor", has_more: true };
      await route.fulfill({ response, json });
    });
    await page.getByRole("button", { name: "Create Manual Shipment" }).click();
    await expect(
      page.getByText("Created manual shipment (no carrier API booking in P0)."),
    ).toBeVisible();
    await expect(page.getByText(shipRef).first()).toBeVisible();
    const loadMoreShipments = main.getByRole("button", { name: "Load more shipments" });
    await loadMoreShipments.click();
    await expect(page.getByText(pagedShipRef)).toBeVisible();
    await expect(page.getByText(shipRef).first()).toBeVisible();
    await expect(loadMoreShipments).toHaveCount(0);
    await page.unroute(isShipmentList);

    // Shipment detail (UX): manual milestone history, linked documents and exception list.
    await page.locator("li", { hasText: shipRef }).getByRole("button", { name: "Mark booked" }).click();
    await expect(page.getByText(`Transitioned ${shipRef} to booked`)).toBeVisible();
    await page.locator("li", { hasText: shipRef }).getByRole("button", { name: "View Details" }).click();
    await expect(page.getByRole("heading", { name: `Shipment Detail · ${shipRef}` })).toBeVisible();
    const milestones = page.getByTestId("shipment-milestone");
    await expect(milestones).toHaveCount(2);
    await expect(milestones.nth(0)).toContainText("Created as planned");
    await expect(milestones.nth(1)).toContainText("planned → booked");
    await expect(main).toContainText("No documents linked to this shipment.");
    await expect(main).toContainText("No exceptions on this shipment or its linked documents.");
    await assertZeroSeriousA11yViolations(page, "Coordinator Shipment Detail");

    // Documents: upload in the browser, then verify the scan result, list and filter.
    const documentName = `e2e-packing-list-${suffix}.pdf`;
    const mislabelledName = `e2e-mislabelled-${suffix}.png`;
    const pdfBytes = Buffer.from("%PDF-1.4\n1 0 obj\n<< /Type /Catalog >>\nendobj\n%%EOF");
    await nav.getByRole("button", { name: "Documents", exact: true }).click();
    const uploadButton = main.getByRole("button", { name: "Upload document" });
    await page
      .locator("#document-upload-file")
      .setInputFiles({ name: documentName, mimeType: "application/pdf", buffer: pdfBytes });
    await uploadButton.click();
    await expect(
      main.getByText(`Uploaded ${documentName}. The security scan passed.`),
    ).toBeVisible();
    const documentRow = main.getByRole("row", { name: new RegExp(documentName) });
    await expect(documentRow).toContainText("Clean");
    await expect(documentRow).toContainText("Manual upload");

    // A PDF named as an image must be blocked by the server scan and recorded as blocked.
    await page
      .locator("#document-upload-file")
      .setInputFiles({ name: mislabelledName, mimeType: "image/png", buffer: pdfBytes });
    await uploadButton.click();
    await expect(main.getByRole("alert")).toContainText("MIME_MISMATCH");
    const blockedDocuments = page.waitForResponse((res) =>
      res.url().endsWith("/api/v1/documents?scan_state=blocked"),
    );
    await page.locator("#document-scan-filter").selectOption("blocked");
    expect((await blockedDocuments).status()).toBe(200);
    await expect(main.getByRole("row", { name: new RegExp(mislabelledName) })).toContainText(
      "Blocked (MIME_MISMATCH)",
    );
    await expect(documentRow).toHaveCount(0);
    await assertZeroSeriousA11yViolations(page, "Coordinator Documents");

    // FR-09/FR-10/UC-03: extract two documents, link one, compare them and resolve the mismatch.
    await page.locator("#document-scan-filter").selectOption("");
    for (const [name, weight] of [
      [`e2e-invoice-${suffix}.pdf`, "350 kg"],
      [`e2e-packing-${suffix}.pdf`, "380 kg"],
    ] as const) {
      await page
        .locator("#document-upload-file")
        .setInputFiles({ name, mimeType: "application/pdf", buffer: pdfBytes });
      await uploadButton.click();
      await expect(main.getByText(`Uploaded ${name}. The security scan passed.`)).toBeVisible();
      await expect(main.getByLabel(`Compare ${name}`)).toBeDisabled();
      await main.getByRole("button", { name: `Process ${name}` }).click();
      await page.locator("#document-text").fill(`Packing List\nGross Weight: ${weight}`);
      await main.getByRole("button", { name: "Extract fields" }).click();
      await expect(main.getByText(/Extraction finished\./)).toBeVisible();
      await expect(main.getByText(weight, { exact: true })).toBeVisible();
      await main.getByLabel(`Compare ${name}`).check();
    }
    await page.locator("#document-shipment").selectOption({ index: 1 });
    await main.getByRole("button", { name: "Link shipment" }).click();
    await expect(main.getByText("Document linked to the shipment.")).toBeVisible();
    const compareButton = main.getByRole("button", { name: "Compare selected (2)" });
    await compareButton.click();
    await expect(main.getByText("1 mismatch found; 1 new exception opened.")).toBeVisible();
    await compareButton.click();
    await expect(main.getByText("1 mismatch found; 1 already recorded.")).toBeVisible();
    await assertZeroSeriousA11yViolations(page, "Coordinator Document Processing");
    await nav.getByRole("button", { name: /Shipments & Exceptions/i }).click();
    const mismatchItem = main.locator("li", { hasText: "Gross weight discrepancy" }).first();
    // FR-18: assign the exception and see the change in its history.
    await expect(mismatchItem).toContainText("Assigned to: nobody");
    await mismatchItem.getByRole("button", { name: "Assign & History" }).click();
    await mismatchItem
      .getByLabel("Assign to")
      .selectOption({ label: "Acme Coordinator (Coordinator)" });
    await mismatchItem.getByRole("button", { name: "Confirm assignment" }).click();
    await expect(mismatchItem).toContainText("Assigned to: Acme Coordinator");
    await expect(mismatchItem).toContainText("Assigned to Acme Coordinator by Acme Coordinator");
    await assertZeroSeriousA11yViolations(page, "Coordinator Exception Assignment");
    await mismatchItem.getByRole("button", { name: "Review Mismatch" }).click();
    const packingChoice = mismatchItem.getByRole("radio", {
      name: new RegExp(`380 kg.*e2e-packing-${suffix}`),
    });
    await packingChoice.check();
    await mismatchItem.getByLabel("Reason (required)").fill("Matches the warehouse scale slip");
    await assertZeroSeriousA11yViolations(page, "Coordinator Mismatch Review");
    await mismatchItem.getByRole("button", { name: "Record Decision" }).click();
    await expect(page.getByText("Recorded the mismatch decision.")).toBeVisible();
    await expect(mismatchItem).toContainText("Confirmed value: 380 kg");
  });

  test("J3: Pricing officer drafts rates and a rule, and a reviewer approves them", async ({ page }) => {
    const nav = page.getByRole("navigation");
    const main = page.getByRole("main");
    await page.goto("/");

    // --- PRICING OFFICER (CSV import + self-publish 403 block) ---
    await signInAs(page, "Demo Pricing Officer", /Signed in as.*Acme Pricing/i);
    await page.locator("#rate-version-name").fill(rateName);
    // A bad row is reported by row and column, and nothing is imported.
    await page.locator("#rate-csv-input").fill(SYNTHETIC_RATE_CSV.replace(",USD,", ",XYZ,"));
    await page.getByRole("button", { name: "Validate & Import Draft" }).click();
    await expect(main.getByRole("region", { name: "Rate CSV problems" })).toContainText(
      "Row 2, currency:",
    );
    await page.locator("#rate-csv-input").fill(SYNTHETIC_RATE_CSV);
    await page.getByRole("button", { name: "Validate & Import Draft" }).click();
    await expect(page.getByText(`Imported draft rate version '${rateName}'`)).toBeVisible();

    // Creator attempts self-publish -> must be blocked 403.
    const draftLi = page.locator("li", { hasText: rateName });
    await draftLi.getByRole("button", { name: "View Rates" }).click();
    await draftLi.getByRole("button", { name: "Publish (Reviewer)" }).click();
    await expect(main.getByRole("alert")).toContainText("403");

    // FR-11: a new pricing rule is only a draft, and the pricing officer cannot approve it.
    const ruleRef = `E2E_FUEL_${suffix}`;
    await main.getByRole("button", { name: "View Pricing Rules" }).click();
    const ruleForm = main.getByRole("form", { name: "New pricing rule" });
    await ruleForm.getByLabel("Rule reference").fill(ruleRef);
    await ruleForm.getByLabel("What the rule is for").selectOption("surcharge");
    await ruleForm.getByRole("button", { name: "Add a charge" }).click();
    await ruleForm.getByLabel("Code", { exact: true }).fill("FUEL");
    await ruleForm.getByLabel("Amount", { exact: true }).fill("25.00");
    await ruleForm.getByRole("button", { name: "Save draft rule" }).click();
    await expect(ruleForm.getByRole("alert")).toContainText("choose a currency");
    await ruleForm.getByLabel("Charge currency").selectOption("USD");
    await assertZeroSeriousA11yViolations(page, "Pricing Rule Form");
    // Currency rates have their own fields, and need an end date.
    await ruleForm.getByLabel("What the rule is for").selectOption("fx");
    await ruleForm.getByRole("button", { name: "Add a currency rate" }).click();
    await ruleForm.getByRole("button", { name: "Save draft rule" }).click();
    await expect(ruleForm.getByRole("alert")).toContainText("Choose the last day");
    await assertZeroSeriousA11yViolations(page, "Currency Rule Form");
    await ruleForm.getByLabel("What the rule is for").selectOption("surcharge");
    await ruleForm.getByRole("button", { name: "Save draft rule" }).click();
    const rulesRegion = main.getByRole("region", { name: "Pricing rules" });
    const newRule = rulesRegion.getByRole("listitem").filter({ hasText: ruleRef });
    await expect(newRule).toContainText("Waiting for approval");
    await expect(newRule).toContainText("FUEL: 25.00 USD per shipment");
    await expect(newRule.getByRole("button")).toHaveCount(0);
    await main.getByRole("button", { name: "Hide Pricing Rules" }).click();

    // --- REVIEWER (Publish rate sheet) ---
    await signInAs(page, "Demo Reviewer (MFA)", /Signed in as.*Acme Reviewer/i);
    await nav.getByRole("button", { name: /Quotations & Rates/i }).click();
    // FR-11: the reviewer sees the prices before publishing them.
    const reviewLi = page.locator("li", { hasText: rateName });
    await reviewLi.getByRole("button", { name: "View Rates" }).click();
    await expect(reviewLi.getByRole("row", { name: /FRA to IATA ORD.* 3 USD per kg/ })).toBeVisible();
    await assertZeroSeriousA11yViolations(page, "Reviewer Rate Review");
    // The extra charges those rates refer to can be read too.
    await main.getByRole("button", { name: "View Pricing Rules" }).click();
    const ruleLi = rulesRegion.getByRole("listitem").filter({ hasText: "SUR_DEMO" });
    await expect(ruleLi).toContainText("In use");
    await expect(ruleLi).toContainText("HANDLING: 100.00 per shipment");
    await assertZeroSeriousA11yViolations(page, "Reviewer Pricing Rules");
    await newRule.getByRole("button", { name: `Approve ${ruleRef} version 1.0.0` }).click();
    await expect(newRule).toContainText("In use");
    await main.getByRole("button", { name: "Hide Pricing Rules" }).click();
    await reviewLi.getByRole("button", { name: "Publish (Reviewer)" }).click();
    await expect(page.getByText(`Published rate version '${rateName}'`)).toBeVisible();
  });

  test("J4: Coordinator quotes, a different reviewer approves, and the quote is exported", async ({ page }) => {
    const nav = page.getByRole("navigation");
    const main = page.getByRole("main");
    await page.goto("/");

    // --- COORDINATOR creates Golden 1300.00 USD quote & submits for approval ---
    await signInAs(page, "Demo Coordinator", /Signed in as.*Acme Coordinator/i);
    await nav.getByRole("button", { name: /Quotations & Rates/i }).click();
    await page.locator("#quote-inquiry-select").selectOption({ index: 1 });
    await page.locator("#quote-rate-select").selectOption({ label: rateName });
    await page.getByRole("button", { name: "Calculate Deterministic Quote" }).click();
    await expect(page.getByRole("heading", { name: /Total:\s*1300\.00 USD/ })).toBeVisible();
    // Quote editor evidence: inputs, rate version and expiry of the calculated revision.
    await expect(main.getByRole("heading", { name: "Calculation Inputs" })).toBeVisible();
    await expect(main.getByText(`${rateName} [published]`, { exact: true })).toBeVisible();
    await expect(main.getByText("Valid until", { exact: true })).toBeVisible();
    await assertZeroSeriousA11yViolations(page, "Quote Editor Evidence");

    // Draft quote cannot be exported prior to distinct reviewer approval -> 422 blocked.
    await page.getByRole("button", { name: "Export Approved Draft (Manual)" }).click();
    await expect(main.getByRole("alert")).toContainText("422");

    // FR-13/FR-15: recalculating adds a revision and keeps the earlier one.
    await main.getByText("Recalculate this quote").click();
    await page.locator("#recalculate-rate").selectOption({ label: rateName });
    await assertZeroSeriousA11yViolations(page, "Quote Recalculation");
    await main.getByRole("button", { name: "Create revision 2" }).click();
    await expect(
      main.getByRole("heading", { name: /Quote Revision 2 \(draft\).*1300\.00 USD/ }),
    ).toBeVisible();
    await expect(main.getByText(/^Revision 1 · 1300\.00 USD/)).toBeVisible();

    await page.getByRole("button", { name: /Submit Revision \d+ for Approval/i }).click();
    await expect(page.getByText(/Submitted revision \d+ for distinct reviewer approval/i)).toBeVisible();

    // Creator self-approval attempt in Review Queue -> 403 blocked cleanly.
    await nav.getByRole("button", { name: /Review Queue/i }).click();
    await main.getByRole("button", { name: "Review Decision" }).first().click();
    await expect(main).toContainText("Evidence check passed");
    await page.locator("#review-decision-reason").fill("Self approval negative test");
    await main.getByRole("button", { name: "Approve", exact: true }).click();
    await expect(main.getByRole("alert")).toContainText("403");

    // --- DISTINCT REVIEWER approves & exports quote ---
    await signInAs(page, "Demo Reviewer (MFA)", /Signed in as.*Acme Reviewer/i);
    await expect(page.getByRole("heading", { name: /Review Queue/i })).toBeVisible();
    // Reviewer must see the bound revision's evidence (lines, totals, hash check) before approving.
    await main.getByRole("button", { name: "Review Decision" }).first().click();
    await expect(main).toContainText("Evidence check passed");
    await expect(main).toContainText("Total: 1300.00 USD");
    await expect(main.getByRole("region", { name: "Quote revision line items" })).toBeVisible();
    await page.locator("#review-decision-reason").fill(`Approved E2E golden quote (${suffix})`);
    await main.getByRole("button", { name: "Approve", exact: true }).click();
    await expect(page.getByText(/Recorded approved on quote revision/i)).toBeVisible();
    await assertZeroSeriousA11yViolations(page, "Reviewer Approval Queue");

    // Manual export succeeds post-approval.
    await nav.getByRole("button", { name: /Quotations & Rates/i }).click();
    await page.locator("li", { hasText: "approved" }).first().getByRole("button", { name: "Inspect Lines" }).click();
    await page.getByRole("button", { name: "Export Approved Draft (Manual)" }).click();
    await expect(page.getByText(/Generated approved manual export bundle/i)).toBeVisible();
  });

  test("J5: Admin manages privacy, limits, invitations, roles and members", async ({ page }) => {
    const nav = page.getByRole("navigation");
    const main = page.getByRole("main");
    const apiBaseUrl = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
    const acmeTenantId = "11111111-1111-4111-8111-111111111111";
    await page.goto("/");

    // --- TENANT ADMIN MFA (Privacy Export & Restore Tombstone Reconcile) ---
    await signInAs(page, "Demo Admin (MFA)", /Signed in as.*Acme Admin/i);
    await expect(page.getByRole("heading", { name: /Privacy Export, Deletion Holds/i })).toBeVisible();
    await page.getByRole("button", { name: "Generate Tenant Export" }).click();
    await expect(page.getByText(/Generated tenant privacy export/i)).toBeVisible();
    await page.getByRole("button", { name: "Reconcile Tombstones" }).click();
    await expect(page.getByText(/Reconciled \d+ deletion tombstone/i)).toBeVisible();

    // FR-21: record a held and an unheld deletion request for a synthetic customer, run the unheld one.
    const coordToken = await page.request.post(`${apiBaseUrl}/api/v1/auth/mock-token`, {
      data: {
        subject: "demo-coord",
        email: "coord@acme.example.invalid",
        display_name: "Acme Coordinator",
        mfa_verified: true,
      },
    });
    expect(coordToken.status()).toBe(200);
    const leaving = await page.request.post(`${apiBaseUrl}/api/v1/customers`, {
      headers: {
        Authorization: `Bearer ${((await coordToken.json()) as { access_token: string }).access_token}`,
        "X-Tenant-ID": acmeTenantId,
      },
      data: {
        name: `E2E Leaving Shipper ${suffix}`,
        external_ref: `E2E-LEAVING-${suffix}`,
        contact_email: `leaving-${suffix}@shipper.example.invalid`,
      },
    });
    expect(leaving.status()).toBe(201);
    const leavingId = ((await leaving.json()) as { id: string }).id;
    const deletionForm = main.getByRole("form", { name: "Request a deletion" });
    const requestDeletion = async (hold: boolean) => {
      await deletionForm.getByLabel("Record type").selectOption("customer");
      await deletionForm.getByLabel("Record ID").fill(leavingId);
      await deletionForm.getByLabel("Legal basis").fill(`E2E erasure request ${suffix}`);
      if (hold) {
        await deletionForm.getByLabel(/A legal hold applies/).check();
        await deletionForm.getByLabel("Hold reason").fill("E2E open claim");
      }
      await deletionForm.getByRole("button", { name: "Record deletion request" }).click();
    };
    await requestDeletion(true);
    await expect(page.getByText(/recorded: Blocked by legal hold/)).toBeVisible();
    const requestRows = main.getByRole("listitem").filter({ hasText: leavingId.slice(0, 8) });
    const heldRow = requestRows.filter({ hasText: "Blocked by legal hold" });
    await expect(heldRow).toHaveCount(1);
    await expect(heldRow.getByRole("button", { name: "Run deletion" })).toHaveCount(0);
    await requestDeletion(false);
    await expect(page.getByText(/recorded: Waiting to run/)).toBeVisible();
    const waitingRow = requestRows.filter({ hasText: "Waiting to run" });
    await waitingRow.getByRole("button", { name: "Run deletion" }).click();
    await waitingRow.getByRole("button", { name: "Confirm permanent deletion" }).click();
    await expect(page.getByText(/Deletion request \w{8}: Deleted\./)).toBeVisible();
    await expect(requestRows.filter({ hasText: "Deleted" })).toHaveCount(1);
    // Admin records: members, usage limit and the append-only audit trail.
    await expect(main.getByRole("region", { name: "Workspace members", exact: true })).toContainText("Tenant administrator");
    await expect(main.getByText(/\d+ of \d+ AI operations used in/)).toBeVisible();
    // FR-23: change the AI limit.
    await page.locator("#ai-usage-limit").fill("500");
    await main.getByRole("button", { name: "Save limit" }).click();
    await expect(main.getByText(/\d+ of 500 AI operations used in/)).toBeVisible();
    const auditRegion = main.getByRole("region", { name: "Audit trail events" });
    await expect(auditRegion).toContainText("usage.quota_updated");
    await expect(auditRegion).toContainText("Allowed");
    await assertZeroSeriousA11yViolations(page, "Admin Privacy Governance");

    // FR-03: invite, accept as the invited person, then remove that member again.
    const inviteEmail = `invitee-${suffix}@acme.example.invalid`;
    const invitationRow = main
      .getByRole("region", { name: "Invitation list" })
      .getByRole("row", { name: new RegExp(inviteEmail) });
    const invite = async () => {
      await page.locator("#invite-email").fill(inviteEmail);
      await page.locator("#invite-role").selectOption("coordinator");
      await main.getByRole("button", { name: "Create invitation" }).click();
      await expect(invitationRow.filter({ hasText: "Waiting for acceptance" })).toHaveCount(1);
    };
    await invite();
    await main.getByRole("button", { name: `Cancel invitation for ${inviteEmail}` }).click();
    await expect(invitationRow).toContainText("Cancelled");
    await invite();
    const inviteCode = await invitationRow.locator("code").innerText();
    await assertZeroSeriousA11yViolations(page, "Admin Invitations");

    const inviteeToken = await page.request.post(`${apiBaseUrl}/api/v1/auth/mock-token`, {
      data: {
        subject: `sub-invitee-${suffix}`,
        email: inviteEmail,
        display_name: `Invitee ${suffix}`,
      },
    });
    expect(inviteeToken.status()).toBe(200);
    const { access_token: inviteeAccessToken } = (await inviteeToken.json()) as {
      access_token: string;
    };
    // Open panels must not use a token that is only typed in the box.
    const inviteeRequests: string[] = [];
    page.on("request", (req) => {
      if (req.headers().authorization === `Bearer ${inviteeAccessToken}`) {
        inviteeRequests.push(req.url());
      }
    });
    await page.locator("#mock-token-input").fill(inviteeAccessToken);
    await expect(invitationRow.locator("code")).toHaveText(inviteCode);
    expect(inviteeRequests).toEqual([]);
    await page.getByRole("button", { name: "Verify Session" }).click();
    await expect(page.locator("#tenant-switcher")).toContainText("No active memberships");
    await page.locator("#invitation-code").fill(inviteCode);
    await page.getByRole("button", { name: "Accept invitation" }).click();
    await expect(page.locator("#tenant-switcher")).toContainText("Acme Freight Synthetic (coordinator)");

    // FR-03: change that member's role. The shared demo people keep their roles.
    await signInAs(page, "Demo Admin (MFA)", /Signed in as.*Acme Admin/i);
    const inviteeRow = main
      .getByRole("region", { name: "Workspace members", exact: true })
      .getByRole("row", { name: new RegExp(inviteEmail) });
    await inviteeRow.getByRole("button", { name: /^Change role of/ }).click();
    await page.locator("#member-role").selectOption("manager");
    await main.getByRole("button", { name: "Confirm role change" }).click();
    await expect(main.getByText(`Changed the role of Invitee ${suffix}.`)).toBeVisible();
    await expect(inviteeRow).toContainText("Manageractive");
    await expect(auditRegion).toContainText("membership.role_changed");
    await inviteeRow.getByRole("button", { name: `Remove Invitee ${suffix}` }).click();
    await assertZeroSeriousA11yViolations(page, "Member removal confirmation");
    await main.getByRole("button", { name: "Confirm removal" }).click();
    await expect(inviteeRow).toContainText("revoked");

    // FR-22: the background job list opens on jobs out of attempts and pages every stage.
    await nav.getByRole("button", { name: "Background Jobs" }).click();
    await expect(main.getByRole("heading", { name: "Background Jobs" })).toBeVisible();
    await expect(main.locator("#job-stage-filter")).toHaveValue("dead_letter");
    await expect(main.getByText(/^(Showing \d+ jobs|Loading jobs)/)).toBeVisible();
    await main.locator("#job-stage-filter").selectOption("");
    await expect(main.getByText(/^Showing \d+ jobs/)).toBeVisible();
    await assertZeroSeriousA11yViolations(page, "Background Jobs");
  });
});

// J6: one person in two workspaces. An answer for the workspace left behind must never show in
// the workspace now on screen, even when it arrives after the switch.
test.describe("FreightOps AI — Workspace Switch (J6)", () => {
  const ACME_TENANT_ID = "11111111-1111-4111-8111-111111111111";
  const BETA_TENANT_ID = "22222222-2222-4222-8222-222222222222";
  const apiBaseUrl = process.env.NEXT_PUBLIC_API_BASE_URL ?? "http://localhost:8000";
  const ACME_SUBJECT = /Air RFQ FRA to ORD 350 kg/;
  const ACME_DETAIL = /From: buyer@shipper\.example\.invalid/;

  test("J6: A late answer from the workspace left behind never shows after a switch", async ({
    page,
  }) => {
    const suffix = Date.now().toString(36).slice(-5);
    const inviteEmail = `two-workspaces-${suffix}@example.invalid`;
    const mockToken = async (subject: string, email: string, displayName: string) => {
      const res = await page.request.post(`${apiBaseUrl}/api/v1/auth/mock-token`, {
        data: { subject, email, display_name: displayName, mfa_verified: true },
      });
      expect(res.status()).toBe(200);
      return ((await res.json()) as { access_token: string }).access_token;
    };
    const asTenant = (token: string, tenantId: string) => ({
      Authorization: `Bearer ${token}`,
      "X-Tenant-ID": tenantId,
    });

    // Invite one synthetic person into both workspaces as a coordinator, and accept both.
    const admins = [
      { tenantId: ACME_TENANT_ID, token: await mockToken("demo-admin", "admin@acme.example.invalid", "Acme Admin") },
      { tenantId: BETA_TENANT_ID, token: await mockToken("demo-admin-b", "admin@beta.example.invalid", "Beta Admin") },
    ];
    const invitee = await mockToken(`sub-two-${suffix}`, inviteEmail, `Two Workspaces ${suffix}`);
    for (const admin of admins) {
      const invited = await page.request.post(`${apiBaseUrl}/api/v1/memberships/invitations`, {
        headers: asTenant(admin.token, admin.tenantId),
        data: { email: inviteEmail, role: "coordinator" },
      });
      expect(invited.status()).toBe(201);
      const { id } = (await invited.json()) as { id: string };
      const accepted = await page.request.post(
        `${apiBaseUrl}/api/v1/memberships/invitations/${id}/accept`,
        { headers: asTenant(invitee, admin.tenantId) },
      );
      expect(accepted.ok()).toBe(true);
    }

    const pageErrors: string[] = [];
    page.on("pageerror", (err) => pageErrors.push(err.message));
    // Slow down email detail answers so a switch happens while one is still on its way.
    let delivered = 0;
    await page.route(/\/api\/v1\/emails\/[0-9a-f-]{36}$/, async (route) => {
      const response = await route.fetch();
      await new Promise((resolve) => setTimeout(resolve, 1500));
      await route.fulfill({ response });
      delivered += 1;
    });

    await page.goto("/");
    await page.locator("#mock-token-input").fill(invitee);
    await page.getByRole("button", { name: "Verify Session" }).click();
    const switcher = page.locator("#tenant-switcher");
    await expect(switcher).toContainText("Acme Freight Synthetic (coordinator)");
    await expect(switcher).toContainText("Beta Maritime Synthetic (coordinator)");
    await switcher.selectOption(ACME_TENANT_ID);
    await page.getByRole("navigation").getByRole("button", { name: "Inbox" }).click();
    const main = page.getByRole("main");
    const acmeRow = main.getByRole("row", { name: ACME_SUBJECT });

    // Control: without a switch, the slow answer is shown, so the check below is not empty.
    await acmeRow.getByRole("button", { name: "Inspect" }).click();
    await expect(main.getByText(ACME_DETAIL)).toBeVisible();

    // Open it again, then switch before the slow answer arrives.
    await acmeRow.getByRole("button", { name: "Inspect" }).click();
    await switcher.selectOption(BETA_TENANT_ID);
    await expect.poll(() => delivered, { timeout: 10_000 }).toBe(2);
    await page.waitForTimeout(500);
    await expect(switcher).toHaveValue(BETA_TENANT_ID);
    await expect(main.getByText(ACME_DETAIL)).toHaveCount(0);
    await expect(main.getByText(ACME_SUBJECT)).toHaveCount(0);

    // Back in Acme the screen starts fresh: the list is there, no detail is open.
    await switcher.selectOption(ACME_TENANT_ID);
    await expect(acmeRow).toBeVisible();
    await expect(main.getByText(ACME_DETAIL)).toHaveCount(0);
    expect(pageErrors).toEqual([]);
  });
});
