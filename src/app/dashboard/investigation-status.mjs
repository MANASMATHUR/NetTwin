/**
 * @typedef {Object} InvestigationStatusReport
 * @property {string=} execution_status
 * @property {string=} disposition
 * @property {string=} state
 * @property {object|null=} selected_action
 * @property {{verified?: boolean}|null=} verification
 */

/** @typedef {"investigation"|"approval"|null} RequestPhase */
/** @typedef {"RUNNING"|"APPROVAL_IN_PROGRESS"|"FAILED"|"INTERRUPTED"|"PAUSED_RATE_LIMITED"|null} RequestIssue */

/**
 * Derive the visible status from backend report fields and the current request.
 * A persisted RUNNING request is no longer active after page restoration, so it
 * is presented as interrupted until a response confirms its result.
 *
 * @param {InvestigationStatusReport|null} report
 * @param {RequestPhase} requestPhase
 * @param {RequestIssue} requestIssue
 */
export function deriveInvestigationStatus(report, requestPhase = null, requestIssue = null) {
  if (requestPhase === "investigation") return "RUNNING";
  if (requestPhase === "approval") return "APPROVAL IN PROGRESS";

  if (requestIssue === "RUNNING" || requestIssue === "APPROVAL_IN_PROGRESS" || requestIssue === "INTERRUPTED") {
    return "INTERRUPTED";
  }
  if (requestIssue === "PAUSED_RATE_LIMITED") return "PAUSED · RATE LIMITED";
  if (requestIssue === "FAILED") return "FAILED";

  if (!report) return "IDLE";
  if (report.execution_status === "PAUSED_RATE_LIMITED") return "PAUSED · RATE LIMITED";
  if (report.execution_status === "PROVIDER_ERROR") return "PROVIDER ERROR";
  if (report.disposition === "ESCALATED" || report.state === "ESCALATED") return "ESCALATED";
  if (report.disposition === "RESOLVED" || report.state === "RESOLVED") return "RESOLVED";
  if (report.execution_status === "RUNNING") return "INTERRUPTED";
  if (isApprovalPending(report)) return "AWAITING APPROVAL";

  return report.disposition || report.state || "COMPLETED";
}

/** @param {InvestigationStatusReport|null} report */
export function isApprovalPending(report) {
  if (!report?.selected_action || report.verification?.verified === true) return false;
  if (["RUNNING", "PAUSED_RATE_LIMITED", "PROVIDER_ERROR"].includes(report.execution_status || "")) return false;
  if (["RESOLVED", "ESCALATED"].includes(report.disposition || "")) return false;
  if (["RESOLVED", "ESCALATED"].includes(report.state || "")) return false;
  return true;
}

/** @param {string|null} storedIncidentId @param {string|null} activeIncidentId */
export function reportMatchesIncident(storedIncidentId, activeIncidentId) {
  // Legacy reports without an incident marker remain readable. A tagged report
  // must never be restored when the active incident identity is missing.
  return !storedIncidentId || storedIncidentId === activeIncidentId;
}
