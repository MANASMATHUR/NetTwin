import assert from "node:assert/strict";
import test from "node:test";
import {
  deriveInvestigationStatus,
  isApprovalPending,
  reportMatchesIncident,
} from "../../src/app/dashboard/investigation-status.mjs";

const pendingApproval = {
  execution_status: "COMPLETED",
  disposition: "UNRESOLVED",
  state: "SIMULATING_FIX",
  selected_action: { action_id: "ACT-01" },
  verification: { verified: false },
};

test("reports active request and separates approval from investigation completion", () => {
  assert.equal(deriveInvestigationStatus(null, "investigation"), "RUNNING");
  assert.equal(deriveInvestigationStatus(pendingApproval), "AWAITING APPROVAL");
  assert.equal(isApprovalPending(pendingApproval), true);
  assert.equal(deriveInvestigationStatus(pendingApproval, "approval"), "APPROVAL IN PROGRESS");
});

test("shows successful and failed recovery from backend disposition", () => {
  const resolved = {
    ...pendingApproval,
    state: "RESOLVED",
    disposition: "RESOLVED",
    verification: { verified: true },
  };
  const escalated = {
    ...pendingApproval,
    state: "ESCALATED",
    disposition: "ESCALATED",
    verification: { verified: false },
  };

  assert.equal(deriveInvestigationStatus(resolved), "RESOLVED");
  assert.equal(isApprovalPending(resolved), false);
  assert.equal(deriveInvestigationStatus(escalated), "ESCALATED");
  assert.equal(isApprovalPending(escalated), false);
});

test("shows provider, rate-limit, failed, and interrupted states accurately", () => {
  assert.equal(deriveInvestigationStatus({ execution_status: "PROVIDER_ERROR" }), "PROVIDER ERROR");
  assert.equal(deriveInvestigationStatus({ execution_status: "PAUSED_RATE_LIMITED" }), "PAUSED · RATE LIMITED");
  assert.equal(deriveInvestigationStatus(null, null, "FAILED"), "FAILED");
  assert.equal(deriveInvestigationStatus(null, null, "PAUSED_RATE_LIMITED"), "PAUSED · RATE LIMITED");
  assert.equal(deriveInvestigationStatus(null, null, "INTERRUPTED"), "INTERRUPTED");
  assert.equal(deriveInvestigationStatus({ execution_status: "RUNNING" }), "INTERRUPTED");
});

test("restored reports retain completed status and old incidents cannot match a new one", () => {
  assert.equal(deriveInvestigationStatus(pendingApproval), "AWAITING APPROVAL");
  assert.equal(deriveInvestigationStatus({ ...pendingApproval, disposition: "RESOLVED", state: "RESOLVED" }), "RESOLVED");
  assert.equal(reportMatchesIncident("incident-a", "incident-a"), true);
  assert.equal(reportMatchesIncident("incident-a", "incident-b"), false);
  assert.equal(reportMatchesIncident("incident-a", null), false);
  assert.equal(reportMatchesIncident(null, "incident-b"), true);
});
