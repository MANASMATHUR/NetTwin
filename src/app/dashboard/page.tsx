"use client";

import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import Link from "next/link";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Cpu,
  Play,
  RotateCcw,
  ShieldCheck,
  Terminal,
  Zap,
} from "lucide-react";
import NetworkMap, { NetLink, NetNode } from "../../components/NetworkMap";
import { deriveInvestigationStatus, isApprovalPending, reportMatchesIncident } from "./investigation-status.mjs";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "";
const REPORT_SESSION_KEY = "nettwin:last-investigation";
const REPORT_INCIDENT_SESSION_KEY = "nettwin:last-investigation-incident";
const ACTIVE_INCIDENT_SESSION_KEY = "nettwin:active-incident";
const REQUEST_STATUS_SESSION_KEY = "nettwin:request-status";

type RequestPhase = "investigation" | "approval" | null;
type RequestStatus = "RUNNING" | "APPROVAL_IN_PROGRESS" | "FAILED" | "INTERRUPTED" | "PAUSED_RATE_LIMITED";

let fallbackIncidentId: string | null = null;

interface KPIRecord {
  tick: number;
  timestamp: string;
  latency_ms: number;
  packet_loss_pct: number;
  prb_utilization: number;
  throughput_mbps: number;
}

interface ContextualBaseline {
  mean: number;
  std: number;
}

interface AgentToolCall {
  step: number;
  state: string;
  tool_name: string;
  arguments: Record<string, unknown>;
  result_summary: string;
  duration_ms: number;
}

interface InvestigationReport {
  investigation_id: string;
  started_at: string;
  completed_at: string;
  state: string;
  execution_status?: string;
  disposition?: string;
  mode: string;
  model_name: string;
  active_anomaly_count: number;
  alarm_compression_ratio: number;
  token_usage?: { prompt_tokens: number; completion_tokens: number; total_tokens: number };
  hypothesis: {
    root_cause_id: string;
    root_cause_kind: string;
    fault_type_guess: string;
    confidence: number;
    suppressed_symptom_count: number;
    affected_nodes: string[];
    evidence: string[];
    uncertainty_notes: string[];
  } | null;
  selected_action: {
    action_id: string;
    action_type: string;
    target_id: string;
    description: string;
    predicted_impact_score: number;
  } | null;
  counterfactual_assessment?: {
    action_id: string;
    target_id: string;
    selected_backup_path: string[];
    backup_link_id: string | null;
    current_capacity_mbps: number | null;
    current_traffic_load_mbps: number | null;
    available_capacity_mbps: number | null;
    additional_rerouted_load_mbps: number | null;
    projected_traffic_load_mbps: number | null;
    remaining_capacity_mbps: number | null;
    current_utilization_pct: number | null;
    projected_utilization_pct: number | null;
    capacity_status: string;
    capacity_data_status: string;
    secondary_impact_status: string;
    overall_status: string;
    feasible: boolean;
    reason: string | null;
    secondary_impacts: Array<{ node_id?: string; link_id?: string; projected_utilization_pct: number; status: string }>;
  } | null;
  verification: {
    verified: boolean;
    verification_steps: number;
    sampled_metrics: Array<{
      tick: number;
      latency_ms: number;
      packet_loss_pct: number;
      throughput_mbps: number;
      clean_throughput_mbps: number;
      throughput_recovery_pct: number;
      anomaly_count: number;
      secondary_path_utilization_pct: number;
    }>;
    secondary_path_max_utilization_pct: number;
    acceptance_criteria: string[];
    before_avg_latency_ms: number;
    after_avg_latency_ms: number;
    before_avg_loss_pct: number;
    after_avg_loss_pct: number;
    before_anomaly_count: number;
    after_anomaly_count: number;
    recovery_pct: number;
    summary: string;
  } | null;
  tool_calls: AgentToolCall[];
  errors?: string[];
}

interface FaultInjectionResult {
  fault: {
    fault_type: string;
    target_id: string;
    severity: number;
    description?: string;
  };
  anomaly_count: number;
}

const reportListeners = new Set<() => void>();

function subscribeToReport(onChange: () => void) {
  reportListeners.add(onChange);
  return () => {
    reportListeners.delete(onChange);
  };
}

function getReportSnapshot() {
  try {
    const storedIncidentId = window.sessionStorage.getItem(REPORT_INCIDENT_SESSION_KEY);
    if (!reportMatchesIncident(storedIncidentId, getActiveIncidentId())) return null;
    return window.sessionStorage.getItem(REPORT_SESSION_KEY);
  } catch {
    return null;
  }
}

function getActiveIncidentId() {
  try {
    const stored = window.sessionStorage.getItem(ACTIVE_INCIDENT_SESSION_KEY);
    if (stored) fallbackIncidentId = stored;
  } catch {
    // Fall back to an in-memory ID when browser storage is unavailable.
  }
  return fallbackIncidentId;
}

function createIncidentId() {
  return typeof crypto !== "undefined" && typeof crypto.randomUUID === "function"
    ? crypto.randomUUID()
    : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
}

function getOrCreateIncidentId() {
  const current = getActiveIncidentId();
  if (current) return current;
  const created = createIncidentId();
  fallbackIncidentId = created;
  try {
    window.sessionStorage.setItem(ACTIVE_INCIDENT_SESSION_KEY, created);
  } catch {
    // Keep the in-memory ID for this page lifetime.
  }
  return created;
}

function beginNewIncident() {
  const incidentId = createIncidentId();
  fallbackIncidentId = incidentId;
  try {
    window.sessionStorage.setItem(ACTIVE_INCIDENT_SESSION_KEY, incidentId);
  } catch {
    // Keep the in-memory ID for this page lifetime.
  }
  storeReport(null);
  storeRequestStatus(null, incidentId);
  return incidentId;
}

function getRequestStatusSnapshot() {
  try {
    const snapshot = window.sessionStorage.getItem(REQUEST_STATUS_SESSION_KEY);
    if (!snapshot) return null;
    const stored = JSON.parse(snapshot) as { incidentId?: string; status?: RequestStatus };
    if (!reportMatchesIncident(stored.incidentId ?? null, getActiveIncidentId())) return null;
    return snapshot;
  } catch {
    return null;
  }
}

function storeRequestStatus(status: RequestStatus | null, expectedIncidentId?: string) {
  if (expectedIncidentId && getActiveIncidentId() !== expectedIncidentId) return;
  try {
    if (status) {
      const incidentId = expectedIncidentId ?? getActiveIncidentId();
      window.sessionStorage.setItem(REQUEST_STATUS_SESSION_KEY, JSON.stringify({ incidentId, status }));
    } else {
      window.sessionStorage.removeItem(REQUEST_STATUS_SESSION_KEY);
    }
  } catch {
    // Storage can be unavailable in private or restricted browser contexts.
  }
  reportListeners.forEach((listener) => listener());
}

function storeReport(report: InvestigationReport | null, expectedIncidentId?: string) {
  if (report && expectedIncidentId && getActiveIncidentId() !== expectedIncidentId) return;
  try {
    if (report) {
      window.sessionStorage.setItem(REPORT_SESSION_KEY, JSON.stringify(report));
      const incidentId = expectedIncidentId ?? getActiveIncidentId();
      if (incidentId) window.sessionStorage.setItem(REPORT_INCIDENT_SESSION_KEY, incidentId);
      else window.sessionStorage.removeItem(REPORT_INCIDENT_SESSION_KEY);
    } else {
      window.sessionStorage.removeItem(REPORT_SESSION_KEY);
      window.sessionStorage.removeItem(REPORT_INCIDENT_SESSION_KEY);
    }
  } catch {
    // Storage can be unavailable in private or restricted browser contexts.
  }
  reportListeners.forEach((listener) => listener());
}

export default function DashboardPage() {
  const [nodes, setNodes] = useState<NetNode[]>([]);
  const [links, setLinks] = useState<NetLink[]>([]);
  const [selectedNodeId, setSelectedNodeId] = useState<string>("TOWER-01");
  const [kpiSeries, setKpiSeries] = useState<KPIRecord[]>([]);
  const [baselineLat, setBaselineLat] = useState<ContextualBaseline | null>(null);
  const [baselineLoss, setBaselineLoss] = useState<ContextualBaseline | null>(null);
  const reportSnapshot = useSyncExternalStore(subscribeToReport, getReportSnapshot, () => null);
  const requestStatusSnapshot = useSyncExternalStore(subscribeToReport, getRequestStatusSnapshot, () => null);
  const report = useMemo(() => {
    if (!reportSnapshot) return null;
    try {
      const parsed = JSON.parse(reportSnapshot) as InvestigationReport;
      return parsed && typeof parsed.investigation_id === "string" && Array.isArray(parsed.tool_calls)
        ? parsed
        : null;
    } catch {
      return null;
    }
  }, [reportSnapshot]);
  const persistedRequestStatus = useMemo(() => {
    if (!requestStatusSnapshot) return null;
    try {
      return (JSON.parse(requestStatusSnapshot) as { status?: RequestStatus }).status ?? null;
    } catch {
      return null;
    }
  }, [requestStatusSnapshot]);
  const [loading, setLoading] = useState<boolean>(false);
  const [requestPhase, setRequestPhase] = useState<RequestPhase>(null);
  const [error, setError] = useState<string | null>(null);
  const [injectedFault, setInjectedFault] = useState<FaultInjectionResult | null>(null);
  const [selectedFault, setSelectedFault] = useState<string>("fiber");
  const requestEpochRef = useRef(0);

  const investigationStatus = deriveInvestigationStatus(report, requestPhase, persistedRequestStatus);
  const approvalPending = isApprovalPending(report) && !persistedRequestStatus;

  const fetchTopology = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/topology`, { cache: "no-store" });
      if (!res.ok) throw new Error("Failed to fetch topology");
      const data = await res.json();
      setNodes(data.nodes);
      setLinks(data.links);
      setError(null);
    } catch {
      setError("Backend API unreachable at " + API_BASE);
    }
  }, []);

  const fetchNodeKpis = useCallback(async (nodeId: string) => {
    try {
      const res = await fetch(`${API_BASE}/api/kpis/${nodeId}?window=36`);
      if (!res.ok) return;
      const data = await res.json();
      setKpiSeries(data.records);
      setBaselineLat(data.baselines?.latency_ms ?? null);
      setBaselineLoss(data.baselines?.packet_loss_pct ?? null);
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const res = await fetch(`${API_BASE}/api/topology`, { cache: "no-store" });
        if (!res.ok) throw new Error("Failed to fetch topology");
        const data = await res.json();
        if (!cancelled) {
          setNodes(data.nodes);
          setLinks(data.links);
          setError(null);
        }
      } catch {
        if (!cancelled) setError("Backend API unreachable at " + API_BASE);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (!selectedNodeId) return;
    let cancelled = false;
    void (async () => {
      try {
        const res = await fetch(`${API_BASE}/api/kpis/${selectedNodeId}?window=36`);
        if (!res.ok) return;
        const data = await res.json();
        if (!cancelled) {
          setKpiSeries(data.records);
          setBaselineLat(data.baselines?.latency_ms ?? null);
          setBaselineLoss(data.baselines?.packet_loss_pct ?? null);
        }
      } catch {
        // ignore
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [selectedNodeId]);

  const injectSelectedFault = async () => {
    const requestId = ++requestEpochRef.current;
    beginNewIncident();
    setRequestPhase(null);
    setLoading(true);
    setError(null);
    setInjectedFault(null);
    const map: Record<string, { fault_type: string; target_id: string }> = {
      fiber: { fault_type: "fiber_degradation", target_id: "LNK-CORE-01-AGG-01" },
      congestion: { fault_type: "backhaul_congestion", target_id: "AGG-03" },
      equipment: { fault_type: "equipment_fault", target_id: "TOWER-05" },
    };
    const cfg = map[selectedFault] || map.fiber;
    try {
      const res = await fetch(`${API_BASE}/api/faults/inject`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...cfg, severity: 0.85 }),
      });
      if (!res.ok) throw new Error(`Fault injection failed (${res.status})`);
      const result = await res.json() as FaultInjectionResult;
      if (!result?.fault || typeof result.anomaly_count !== "number") {
        throw new Error("Fault injection returned an invalid response");
      }
      setInjectedFault(result);
      await fetchTopology();
      await fetchNodeKpis(selectedNodeId);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Fault injection failed");
    } finally {
      if (requestId === requestEpochRef.current) setLoading(false);
    }
  };

  const resetNetwork = async () => {
    const requestId = ++requestEpochRef.current;
    beginNewIncident();
    setRequestPhase(null);
    setLoading(true);
    setError(null);
    setInjectedFault(null);
    try {
      const res = await fetch(`${API_BASE}/api/faults/reset`, { method: "POST" });
      if (!res.ok) throw new Error(`Network reset failed (${res.status})`);
      await fetchTopology();
      await fetchNodeKpis(selectedNodeId);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Network reset failed");
    } finally {
      if (requestId === requestEpochRef.current) setLoading(false);
    }
  };

  const runInvestigation = async (commitFix: boolean) => {
    const approval = commitFix ? report?.selected_action : null;
    if (commitFix && (!approval || !isApprovalPending(report) || persistedRequestStatus)) {
      setError("There is no confirmed action awaiting approval");
      return;
    }

    const requestId = ++requestEpochRef.current;
    const incidentId = getOrCreateIncidentId();
    const phase: RequestPhase = commitFix ? "approval" : "investigation";
    setLoading(true);
    setRequestPhase(phase);
    setError(null);
    storeRequestStatus(commitFix ? "APPROVAL_IN_PROGRESS" : "RUNNING", incidentId);
    if (!commitFix) storeReport(null);

    const requestIsCurrent = () =>
      requestId === requestEpochRef.current && getActiveIncidentId() === incidentId;

    try {
      const endpoint = approval ? "approve" : "investigate";
      const body =
        approval && report
          ? { investigation_id: report.investigation_id, action_id: approval.action_id }
          : { commit_fix: false };
      const res = await fetch(`${API_BASE}/api/agent/${endpoint}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!res.ok) {
        let detail = "";
        try {
          const errorBody = await res.json() as { detail?: string };
          detail = errorBody.detail ? `: ${errorBody.detail}` : "";
        } catch {
          // Keep the HTTP status when the error body is not JSON.
        }
        throw Object.assign(new Error(`Investigation failed (${res.status})${detail}`), { status: res.status });
      }
      const data: InvestigationReport = await res.json();
      if (!data || typeof data.investigation_id !== "string" || !Array.isArray(data.tool_calls)) {
        throw new Error("The investigation service returned an invalid report");
      }
      if (!requestIsCurrent()) return;
      const mergedReport = commitFix && report
        ? {
            ...data,
            tool_calls: [
              ...report.tool_calls,
              ...data.tool_calls.filter((call) => !report.tool_calls.some((prior) =>
                prior.tool_name === call.tool_name &&
                JSON.stringify(prior.arguments) === JSON.stringify(call.arguments) &&
                prior.result_summary === call.result_summary,
              )),
            ].map((call, index) => ({ ...call, step: index + 1 })),
          }
        : data;
      // The agent response is complete now. Network refreshes below must not keep
      // the investigation or approval request marked as running.
      storeRequestStatus(null, incidentId);
      setRequestPhase(null);
      storeReport(mergedReport, incidentId);
      setError(null);
      if (commitFix) {
        await fetchTopology();
        await fetchNodeKpis(selectedNodeId);
      }
    } catch (cause) {
      if (requestIsCurrent()) {
        const status = cause instanceof TypeError || (cause instanceof Error && cause.name === "AbortError")
          ? "INTERRUPTED"
          : (cause as Error & { status?: number })?.status === 429
            ? "PAUSED_RATE_LIMITED"
            : "FAILED";
        storeRequestStatus(status, incidentId);
        setRequestPhase(null);
        setError(cause instanceof Error ? cause.message : "Investigation failed");
      }
    } finally {
      if (requestIsCurrent()) {
        setRequestPhase(null);
        setLoading(false);
      }
    }
  };

  const anomalousCount = nodes.filter((n) => n.status !== "normal").length;
  const selectedNode = nodes.find((n) => n.id === selectedNodeId);
  const avgLat = nodes.length
    ? (nodes.reduce((acc, n) => acc + n.current_kpi.latency_ms, 0) / nodes.length).toFixed(1)
    : "—";

  const maxLat = Math.max(40, ...kpiSeries.map((r) => r.latency_ms));
  const points = kpiSeries
    .map((r, i) => {
      const x = (i / Math.max(1, kpiSeries.length - 1)) * 260;
      const y = 65 - (r.latency_ms / maxLat) * 55;
      return `${x},${y}`;
    })
    .join(" ");

  return (
    <div className="dashboard-shell relative h-screen w-screen overflow-hidden bg-slate-100 text-slate-900 font-sans">
      <div className="dashboard-map absolute inset-0 z-0">
        <NetworkMap
          nodes={nodes}
          links={links}
          selectedNodeId={selectedNodeId}
          rootCauseId={report?.hypothesis?.root_cause_id ?? null}
          affectedNodeIds={report?.hypothesis?.affected_nodes ?? []}
          onSelectNode={setSelectedNodeId}
        />
      </div>

      <header className="dashboard-header absolute top-4 left-1/2 -translate-x-1/2 z-20 flex items-center gap-2 bg-white/95 backdrop-blur-md border border-slate-200/90 shadow-lg rounded-full px-4 py-2">
        <Link
          href="/"
          className="flex items-center gap-1.5 pr-3 border-r border-slate-200 text-slate-600 hover:text-slate-900"
        >
          <Activity className="w-4 h-4 text-emerald-600" />
          <span className="text-xs font-bold tracking-tight text-slate-900">NetTwin AI</span>
        </Link>

        <span className="hidden lg:inline text-[10px] uppercase tracking-widest text-slate-500">Bengaluru network</span>
        <span className="inline-flex items-center gap-1.5 text-[10px] uppercase tracking-wider text-slate-600" aria-live="polite"><i className={`status-indicator ${anomalousCount ? "is-degraded" : "is-healthy"}`} />{anomalousCount ? `${anomalousCount} affected` : "Network nominal"}</span>
        {report && <span className="hidden xl:inline text-[10px] font-mono text-slate-500">{report.mode} · {report.model_name}</span>}

        <select
          value={selectedFault}
          onChange={(e) => setSelectedFault(e.target.value)}
          className="text-xs bg-slate-100 border border-slate-200 rounded-full px-3 py-1 font-medium text-slate-800 focus:outline-none"
        >
          <option value="fiber">Scenario: Fiber Degradation (LNK-CORE-01-AGG-01)</option>
          <option value="congestion">Scenario: Backhaul Congestion (AGG-03)</option>
          <option value="equipment">Scenario: Tower Radio Fault (TOWER-05)</option>
        </select>

        <button
          onClick={injectSelectedFault}
          disabled={loading}
          className="px-3 py-1 text-xs font-semibold bg-amber-500 text-white rounded-full hover:bg-amber-600 flex items-center gap-1 disabled:opacity-50"
        >
          <Zap className="w-3 h-3" /> Inject
        </button>

        <button
          onClick={() => runInvestigation(false)}
          disabled={loading}
          className="px-3.5 py-1 text-xs font-semibold bg-slate-900 text-white rounded-full hover:bg-slate-800 flex items-center gap-1.5 disabled:opacity-50"
        >
          <Play className="w-3 h-3" /> {requestPhase === "investigation" ? "Running..." : "Investigate"}
        </button>

        <button
          onClick={resetNetwork}
          disabled={loading}
          title="Reset Network"
          className="p-1.5 text-slate-600 hover:text-slate-900 hover:bg-slate-100 rounded-full"
        >
          <RotateCcw className="w-3.5 h-3.5" />
        </button>
      </header>

      {error && (
        <div className="dashboard-error absolute top-16 left-1/2 -translate-x-1/2 z-30 bg-red-600 text-white text-xs px-4 py-1.5 rounded-full shadow">
          {error}
        </div>
      )}

      <aside className="dashboard-node-inspector absolute top-20 left-4 z-10 w-72 bg-white/95 backdrop-blur-md border border-slate-200/90 shadow-lg rounded-lg p-3.5 flex flex-col gap-3">
        <div className="flex items-center justify-between border-b border-slate-100 pb-2">
          <span className="text-[11px] font-bold uppercase tracking-wider text-slate-500">
            Node Inspector
          </span>
          <span className="text-xs font-mono font-semibold text-slate-900">{selectedNodeId}</span>
        </div>

        {selectedNode && (
          <div className="space-y-2 text-xs">
            <div className="flex items-center justify-between">
              <span className="text-slate-500">Status</span>
              <span
                className={`font-mono font-semibold uppercase px-2 py-0.5 rounded-full text-[10px] ${
                  selectedNode.status === "normal"
                    ? "bg-emerald-100 text-emerald-800"
                    : "bg-red-100 text-red-800"
                }`}
              >
                {selectedNode.status}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-slate-500">Node type</span>
              <span className="font-medium capitalize text-slate-800">{selectedNode.node_type}</span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-slate-500">Region</span>
              <span className="font-medium text-slate-800">{selectedNode.region}</span>
            </div>
            <div className="border-t border-slate-200 pt-2 text-[10px] leading-relaxed text-slate-600">
              <div><span className="font-semibold text-slate-700">Primary upstream:</span> {selectedNode.parent_id ?? "Network root"}</div>
              {selectedNode.backup_parent_id && <div><span className="font-semibold text-slate-700">Backup upstream:</span> {selectedNode.backup_parent_id}</div>}
              <div><span className="font-semibold text-slate-700">Downstream:</span> {nodes.filter((node) => node.parent_id === selectedNode.id).map((node) => node.id).join(", ") || "None"}</div>
            </div>
            <div className="grid grid-cols-2 gap-2 pt-1">
              <div className="bg-slate-50 p-2 rounded border border-slate-100">
                <div className="text-[10px] text-slate-500">Latency</div>
                <div className="font-mono font-semibold text-slate-900">
                  {selectedNode.current_kpi.latency_ms} ms
                </div>
              </div>
              <div className="bg-slate-50 p-2 rounded border border-slate-100">
                <div className="text-[10px] text-slate-500">Packet Loss</div>
                <div className="font-mono font-semibold text-slate-900">
                  {selectedNode.current_kpi.packet_loss_pct}%
                </div>
              </div>
              <div className="bg-slate-50 p-2 rounded border border-slate-100">
                <div className="text-[10px] text-slate-500">PRB Util</div>
                <div className="font-mono font-semibold text-slate-900">
                  {selectedNode.current_kpi.prb_utilization}%
                </div>
              </div>
              <div className="bg-slate-50 p-2 rounded border border-slate-100">
                <div className="text-[10px] text-slate-500">SINR</div>
                <div className="font-mono font-semibold text-slate-900">
                  {selectedNode.current_kpi.sinr_db} dB
                </div>
              </div>
            </div>
          </div>
        )}

        <div>
          <div className="flex items-center justify-between text-[10px] text-slate-500 mb-1">
            <span>Latency observations ({kpiSeries.length})</span>
            {selectedNode?.current_kpi.timestamp && <span className="font-mono">{selectedNode.current_kpi.timestamp}</span>}
          </div>
          <svg viewBox="0 0 260 70" className="w-full h-16 bg-slate-50 rounded border border-slate-100">
            {baselineLat && (
              <line
                x1="0"
                y1={65 - (baselineLat.mean / maxLat) * 55}
                x2="260"
                y2={65 - (baselineLat.mean / maxLat) * 55}
                stroke="#94a3b8"
                strokeDasharray="3 3"
                strokeWidth="1"
              />
            )}
            {points && <polyline fill="none" stroke="#0f172a" strokeWidth="1.8" points={points} />}
          </svg>
          <div className="mt-1 grid grid-cols-2 gap-2 text-[9px] text-slate-500">
            <span>Latency baseline: {baselineLat ? `${baselineLat.mean} ± ${baselineLat.std} ms` : "Unavailable"}</span>
            <span>Loss baseline: {baselineLoss ? `${baselineLoss.mean} ± ${baselineLoss.std}%` : "Unavailable"}</span>
          </div>
        </div>
      </aside>

      <div className="dashboard-metrics absolute bottom-4 left-4 z-10 flex items-center gap-4 bg-white/95 backdrop-blur-md border border-slate-200/90 shadow-lg rounded-lg px-4 py-2.5 text-xs">
        <div>
          <div className="text-[10px] uppercase tracking-wider text-slate-500">Active Nodes</div>
          <div className="font-mono font-bold text-sm text-slate-900">{nodes.length}</div>
        </div>
        <div className="h-6 w-px bg-slate-200" />
        <div>
          <div className="text-[10px] uppercase tracking-wider text-slate-500">Avg Latency</div>
          <div className="font-mono font-bold text-sm text-slate-900">{avgLat} ms</div>
        </div>
        <div className="h-6 w-px bg-slate-200" />
        <div>
          <div className="text-[10px] uppercase tracking-wider text-slate-500">Anomalies</div>
          <div className={`font-mono font-bold text-sm ${anomalousCount > 0 ? "text-red-600" : "text-emerald-600"}`}>
            {anomalousCount}
          </div>
        </div>
      </div>

      <aside className="dashboard-inspector absolute top-20 right-4 bottom-4 z-10 w-96 bg-white/95 backdrop-blur-md border border-slate-200/90 shadow-lg rounded-lg p-4 flex flex-col gap-3 overflow-hidden">
        <div className="flex items-center justify-between border-b border-slate-100 pb-2">
          <div className="flex items-center gap-2">
            <Cpu className="w-4 h-4 text-slate-800" />
            <span className="text-xs font-bold uppercase tracking-wider text-slate-800">
              Agent Investigation
            </span>
          </div>
          {(report || requestPhase || persistedRequestStatus) && (
            <span className="text-[10px] font-mono px-2 py-0.5 rounded-full bg-slate-900 text-white">
              <span data-testid="investigation-status" aria-live="polite">{investigationStatus}</span>
            </span>
          )}
        </div>

        {!report ? (
          <div className="flex-1 flex flex-col items-center justify-center text-center px-4 text-xs text-slate-500">
            {injectedFault ? (
              <div className="w-full rounded border border-amber-200 bg-amber-50 p-3 text-left text-slate-700 space-y-2">
                <strong className="block text-amber-900">Fault injected</strong>
                <div>Scenario: {injectedFault.fault.fault_type.replaceAll("_", " ")}</div>
                <div>Target: <span className="font-mono">{injectedFault.fault.target_id}</span></div>
                <div>Severity: {Math.round(injectedFault.fault.severity * 100)}%</div>
                <div className="font-semibold text-red-700">{injectedFault.anomaly_count} anomalous nodes detected</div>
                <p>Click <strong>Investigate</strong> to inspect the fault and run the agent.</p>
              </div>
            ) : (
              <p>Select a fault scenario above, click <strong>Inject</strong>, then click <strong>Investigate</strong> to run the Groq function-calling agent.</p>
            )}
          </div>
        ) : (
          <div className="flex-1 overflow-y-auto space-y-3 pr-1">
            <div className="flex items-center justify-between text-[11px] font-mono bg-slate-50 px-2.5 py-1.5 rounded border border-slate-200">
              <span>{report.mode} ({report.model_name})</span>
              {report.token_usage?.total_tokens ? (
                <span>{report.token_usage.total_tokens} tok</span>
              ) : null}
            </div>
            <div className="text-[9px] text-slate-500">Investigation timeline · {new Date(report.started_at).toLocaleTimeString()} → {new Date(report.completed_at).toLocaleTimeString()}</div>

            {report.hypothesis && (
              <div className="border border-amber-200 bg-amber-50/60 rounded p-2.5 space-y-1">
                <div className="flex items-center justify-between text-xs font-semibold text-slate-900">
                  <span className="flex items-center gap-1">
                    <AlertTriangle className="w-3.5 h-3.5 text-amber-600" />
                    {report.hypothesis.root_cause_id}
                  </span>
                  <span className="font-mono text-[11px]">
                    {(report.hypothesis.confidence * 100).toFixed(0)}% • {report.active_anomaly_count} anomalies
                  </span>
                </div>
                <ul className="text-[11px] text-slate-700 list-disc pl-4 space-y-0.5">
                  {report.hypothesis.evidence.map((e, i) => (
                    <li key={i}>{e}</li>
                  ))}
                </ul>
              </div>
            )}

            {report.counterfactual_assessment && (
              <div className={`rounded border p-2.5 space-y-1 ${report.counterfactual_assessment.feasible ? "border-sky-200 bg-sky-50/60" : "border-red-200 bg-red-50/70"}`}>
                <div className="flex items-center justify-between text-xs font-semibold text-slate-900">
                  <span>Backup capacity assessment</span>
                  <span>{report.counterfactual_assessment.overall_status}</span>
                </div>
                <div className="text-[10px] text-slate-700 font-mono">
                  Path {report.counterfactual_assessment.selected_backup_path.join(" → ") || "unavailable"}
                </div>
                <div className="grid grid-cols-2 gap-1 text-[10px] text-slate-700">
                  <span>Capacity {report.counterfactual_assessment.current_capacity_mbps ?? "Unavailable"} Mbps</span>
                  <span>Current load {report.counterfactual_assessment.current_traffic_load_mbps ?? "Unavailable"} Mbps</span>
                  <span>Available {report.counterfactual_assessment.available_capacity_mbps ?? "Unavailable"} Mbps</span>
                  <span>Rerouted {report.counterfactual_assessment.additional_rerouted_load_mbps ?? "Unavailable"} Mbps</span>
                  <span>Projected {report.counterfactual_assessment.projected_traffic_load_mbps ?? "Unavailable"} Mbps</span>
                  <span>Remaining {report.counterfactual_assessment.remaining_capacity_mbps ?? "Unavailable"} Mbps</span>
                  <span>Utilization {report.counterfactual_assessment.current_utilization_pct ?? "Unavailable"}% → {report.counterfactual_assessment.projected_utilization_pct ?? "Unavailable"}%</span>
                </div>
                {report.counterfactual_assessment.reason && <small className="block text-[10px] text-red-700">{report.counterfactual_assessment.reason}</small>}
                {report.counterfactual_assessment.secondary_impacts.map((impact) => <small className="block text-[10px] text-red-700" key={impact.node_id || impact.link_id}>Secondary impact: {impact.node_id || impact.link_id} at {impact.projected_utilization_pct}%</small>)}
              </div>
            )}

            {report.selected_action && report.verification && (
              <div className="border border-emerald-200 bg-emerald-50/60 rounded p-2.5 space-y-2">
                <div className="flex items-center justify-between text-xs font-semibold text-emerald-900">
                  <span className="flex items-center gap-1">
                    <ShieldCheck className="w-3.5 h-3.5 text-emerald-600" />
                    {report.verification.verified ? "Recovery verified" : "Counterfactual estimate"}
                  </span>
                  <span className="font-mono text-[11px] text-emerald-700">
                    +{report.verification.recovery_pct}% recovery
                  </span>
                </div>
                <div className="text-[10px] text-slate-600 font-mono">{report.selected_action.action_id} · {report.selected_action.action_type} · {report.selected_action.target_id} · impact {report.selected_action.predicted_impact_score}</div>
                <div className="grid grid-cols-2 gap-2 text-[11px] font-mono">
                  <div className="bg-white p-1.5 rounded border border-slate-200">
                    Latency: {report.verification.before_avg_latency_ms} →{" "}
                    <span className="text-emerald-600 font-bold">{report.verification.after_avg_latency_ms}ms</span>
                  </div>
                  <div className="bg-white p-1.5 rounded border border-slate-200">
                    Loss: {report.verification.before_avg_loss_pct} →{" "}
                    <span className="text-emerald-600 font-bold">{report.verification.after_avg_loss_pct}%</span>
                  </div>
                </div>
                {report.verification.verified && <div className="recovery-window">
                  <span>{report.verification.verification_steps} fresh simulator observations</span>
                  <div aria-label={`${report.verification.verification_steps} fresh verification observations passed`}>{report.verification.sampled_metrics.map((sample) => <i key={sample.tick} />)}</div>
                  <small>{report.verification.summary}</small>
                  <div className="verification-samples" aria-label="Fresh recovery observations">
                    {report.verification.sampled_metrics.map((sample, index) => (
                      <div className="verification-sample" key={sample.tick}>
                        <b>Observation {index + 1}<span>Tick {sample.tick}</span></b>
                        <span>Latency <strong>{sample.latency_ms} ms</strong> · Packet loss <strong>{sample.packet_loss_pct}%</strong></span>
                        <span>Throughput recovery <strong>{sample.throughput_recovery_pct}%</strong> · Anomalies <strong>{sample.anomaly_count}</strong></span>
                        <span>Backup path utilization <strong>{sample.secondary_path_utilization_pct}%</strong></span>
                      </div>
                    ))}
                  </div>
                  <div className="verification-criteria">
                    <b>Recovery criteria · max backup utilization {report.verification.secondary_path_max_utilization_pct}%</b>
                    {report.verification.acceptance_criteria.map((criterion) => <small key={criterion}>• {criterion}</small>)}
                  </div>
                </div>}
                {approvalPending && (!report.counterfactual_assessment || report.counterfactual_assessment.feasible) && (
                  <div className="flex gap-2">
                    <button onClick={() => runInvestigation(true)} disabled={loading} className="flex-1 py-2 text-xs font-semibold bg-emerald-600 text-white rounded hover:bg-emerald-700 flex items-center justify-center gap-1.5"><CheckCircle2 className="w-3.5 h-3.5" /> {requestPhase === "approval" ? "Verifying recovery..." : "Approve exact action"}</button>
                    <button onClick={() => storeReport(null)} disabled={loading} className="px-2 py-2 text-xs border border-slate-300 text-slate-700">Return</button>
                  </div>
                )}
              </div>
            )}

            <div>
              <div className="flex items-center gap-1 text-[10px] font-bold uppercase tracking-wider text-slate-500 mb-1">
                <Terminal className="w-3 h-3" /> Tool Trace ({report.tool_calls.length})
              </div>
              <div className="border border-slate-200 rounded divide-y divide-slate-100 text-[11px] font-mono">
                {report.tool_calls.map((tc) => (
                  <div key={tc.step} className="p-2 bg-white">
                    <div className="flex justify-between text-slate-800">
                      <span>{tc.step}. <strong>{tc.tool_name}</strong></span>
                      <span className="text-slate-400">{tc.duration_ms}ms</span>
                    </div>
                    <div className="text-slate-500 whitespace-normal break-words">{tc.result_summary}</div>
                  </div>
                ))}
              </div>
            </div>
          </div>
        )}
      </aside>
    </div>
  );
}
