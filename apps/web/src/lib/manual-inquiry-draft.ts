/**
 * Turns the manual request form into a request (FR-08, FR-23). Dependency-free for `node --test`.
 * The server checks every value again. Empty fields stay empty, so the review shows them as
 * missing instead of guessing a value.
 */

export interface ManualInquiryDraft {
  mode: string;
  originType: string;
  originCode: string;
  destinationType: string;
  destinationCode: string;
  grossWeight: string;
  weightUnit: string;
  /** Cubic metres. */
  volume: string;
  commodity: string;
  packageCount: string;
  incoterm: string;
  /** ISO date the cargo is ready. */
  readinessDate: string;
}

export interface ManualInquiryRequest {
  mode?: string;
  origin_code?: string;
  origin_namespace?: string;
  destination_code?: string;
  destination_namespace?: string;
  gross_weight?: string;
  weight_unit?: string;
  volume?: string;
  volume_unit?: string;
  commodity?: string;
  package_count?: number;
  incoterm?: string;
  readiness_date?: string;
}

/** The same lists the rate import accepts, so an entered request can be priced. */
export const TRANSPORT_MODES = ["air", "ocean", "road", "rail"] as const;
export const LOCATION_TYPES = [
  { value: "UNLOCODE", label: "UN/LOCODE (port or city, such as CNSHA)" },
  { value: "IATA", label: "IATA (airport, such as LAX)" },
  { value: "CARRIER_LOC", label: "Carrier location code" },
] as const;
export const WEIGHT_UNITS = ["kg", "lbs", "mt"] as const;

export const EMPTY_INQUIRY_DRAFT: ManualInquiryDraft = {
  mode: "",
  originType: "UNLOCODE",
  originCode: "",
  destinationType: "UNLOCODE",
  destinationCode: "",
  grossWeight: "",
  weightUnit: "kg",
  volume: "",
  commodity: "",
  packageCount: "",
  incoterm: "",
  readinessDate: "",
};

// Plain digits only: "1,50" or "1e3" would be misread.
const AMOUNT = /^[0-9]{1,10}(\.[0-9]{1,6})?$/;
const COUNT = /^[0-9]{1,7}$/;
const ISO_DATE = /^[0-9]{4}-[0-9]{2}-[0-9]{2}$/;

type Built =
  | { request: ManualInquiryRequest; error: null }
  | { request: null; error: string };

const fail = (error: string): Built => ({ request: null, error });

function isPositive(value: string): boolean {
  return AMOUNT.test(value) && Number(value) > 0;
}

/** The request to send, or the first thing to fix. */
export function buildManualInquiry(draft: ManualInquiryDraft): Built {
  const request: ManualInquiryRequest = {};

  if (draft.mode !== "") {
    if (!(TRANSPORT_MODES as readonly string[]).includes(draft.mode)) {
      return fail("Transport mode: choose one from the list.");
    }
    request.mode = draft.mode;
  }

  const route = [
    ["Origin", draft.originType, draft.originCode, "origin"],
    ["Destination", draft.destinationType, draft.destinationCode, "destination"],
  ] as const;
  for (const [name, type, rawCode, key] of route) {
    const code = rawCode.trim().toUpperCase();
    if (code === "") continue;
    if (code.length > 32) return fail(`${name}: the code is over 32 characters.`);
    if (!LOCATION_TYPES.some((option) => option.value === type)) {
      return fail(`${name}: choose the type of location code.`);
    }
    request[`${key}_code`] = code;
    request[`${key}_namespace`] = type;
  }

  const weight = draft.grossWeight.trim();
  if (weight !== "") {
    if (!isPositive(weight)) return fail("Gross weight: enter a number above 0, such as 1200.");
    if (!(WEIGHT_UNITS as readonly string[]).includes(draft.weightUnit)) {
      return fail("Gross weight: choose a unit.");
    }
    request.gross_weight = weight;
    request.weight_unit = draft.weightUnit;
  }

  const volume = draft.volume.trim();
  if (volume !== "") {
    if (!isPositive(volume)) return fail("Volume: enter cubic metres above 0, such as 2.5.");
    request.volume = volume;
    request.volume_unit = "cbm";
  }

  const commodity = draft.commodity.trim();
  if (commodity.length > 200) return fail("Commodity: use up to 200 characters.");
  if (commodity !== "") request.commodity = commodity;

  const packages = draft.packageCount.trim();
  if (packages !== "") {
    if (!COUNT.test(packages) || Number(packages) < 1) {
      return fail("Packages: enter a whole number of 1 or more.");
    }
    request.package_count = Number(packages);
  }

  const incoterm = draft.incoterm.trim().toUpperCase();
  if (incoterm.length > 16) return fail("Incoterm: use up to 16 characters, such as FOB.");
  if (incoterm !== "") request.incoterm = incoterm;

  if (draft.readinessDate !== "") {
    if (!ISO_DATE.test(draft.readinessDate)) return fail("Ready date: choose a date.");
    request.readiness_date = draft.readinessDate;
  }

  if (Object.keys(request).length === 0) return fail("Enter at least one detail of the request.");
  return { request, error: null };
}
