import assert from "node:assert/strict";
import test from "node:test";

import {
  MAX_LINKED_DOCUMENTS,
  describeMilestone,
  formatShipmentEta,
  shipmentExceptions,
} from "../src/lib/shipment-detail.ts";

const shipment = { id: "sh-1", linked_document_ids: ["doc-1", "doc-2"] };

test("UX shipment: exceptions include the shipment's own and its linked documents' only", () => {
  const exceptions = [
    { id: "e1", linked_type: "shipment", linked_id: "sh-1" },
    { id: "e2", linked_type: "document", linked_id: "doc-2" },
    { id: "e3", linked_type: "shipment", linked_id: "sh-2" },
    { id: "e4", linked_type: "document", linked_id: "doc-9" },
    { id: "e5", linked_type: "quote", linked_id: "sh-1" },
  ];
  assert.deepEqual(
    shipmentExceptions(exceptions, shipment).map((e) => e.id),
    ["e1", "e2"],
  );
});

test("UX shipment: milestones read as plain transitions; unknown values are labeled", () => {
  assert.equal(describeMilestone({ event: "created", from_status: null, to_status: "planned" }), "Created as planned");
  assert.equal(
    describeMilestone({ event: "updated", from_status: "planned", to_status: "booked" }),
    "planned → booked",
  );
  assert.equal(
    describeMilestone({ event: "updated", from_status: "booked", to_status: "booked" }),
    "Updated (status unchanged: booked)",
  );
  assert.equal(
    describeMilestone({ event: "updated", from_status: null, to_status: null }),
    "unrecognized status → unrecognized status",
  );
});

test("UX shipment: ETA is never estimated and linked-document fan-out is bounded", () => {
  assert.equal(formatShipmentEta(null, () => "x"), "None recorded (not estimated)");
  assert.equal(formatShipmentEta("2026-12-09T10:00:00Z", (iso) => `t:${iso}`), "t:2026-12-09T10:00:00Z");
  assert.ok(MAX_LINKED_DOCUMENTS > 0 && MAX_LINKED_DOCUMENTS <= 50);
});
