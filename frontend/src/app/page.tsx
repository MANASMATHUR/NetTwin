"use client";

import { useCallback, useEffect, useState } from "react";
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
import NetworkMap, { NetLink, NetNode } from "../components/NetworkMap";

const API_BASE = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

interface KPIRecord {
  tick: number;
  timestamp: string;
  latency_ms: number;
  packet_loss_pct: number;
  prb_utilization: number;
  throughput_mbps: number;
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
  verification: {
    verified: boolean;
    before_avg_latency_ms: number;
    after_avg_latency_ms: number;
    before_avg_loss_pct: number;
    after_avg_loss_pct: number;
    before_anomaly_count: number;
    after_anomaly_count: number;
    recovery_pct: number;
    summary: string;
    verification_steps: number;
    secondary_path_max_utilization_pct: number;
    sampled_metrics: Array<Record<string, number>>;
  } | null;
  tool_calls: AgentToolCall[];
  errors?: string[];
}

export default function Home() {
  const [nodes, setNodes] = useState<NetNode[]>([]);
  const [links, setLinks] = useState<NetLink[]>([]);
  const [selectedNodeId, setSelectedNodeId] = useState<string>("TOWER-01");
  const [kpiSeries, setKpiSeries] = useState<KPIRecord[]>([]);
  const [baselineLat, setBaselineLat] = useState<{ mean: number; std: number } | null>(null);
  const [report, setReport] = useState<InvestigationReport | null>(null);
  const [loading, setLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedFault, setSelectedFault] = useState<string>("fiber");

  const fetchTopology = useCallback(async () => {
    try {
      const res = await fetch(`${API_BASE}/api/topology`);
      if (!res.ok) throw new Error("Failed to fetch topology");
      const data = await res.json();
      setNodes(data.nodes);
      setLinks(data.links);
      setError(null);
    } catch (cause) {
      setError(cause instanceof Error ? `${cause.message} (${API_BASE})` : `Backend API unreachable (${API_BASE})`);
    }
  }, []);

  const fetchNodeKpis = useCallback(async (nodeId: string) => {
    try {
      const res = await fetch(`${API_BASE}/api/kpis/${nodeId}?window=36`);
      if (!res.ok) return;
      const data = await res.json();
      setKpiSeries(data.records);
      setBaselineLat(data.baselines?.latency_ms ?? null);
    } catch {
      // ignore
    }
  }, []);

  useEffect(() => {
    const task = window.setTimeout(() => { void fetchTopology(); }, 0);
    return () => window.clearTimeout(task);
  }, [fetchTopology]);

  useEffect(() => {
    if (!selectedNodeId) return;
    const task = window.setTimeout(() => { void fetchNodeKpis(selectedNodeId); }, 0);
    return () => window.clearTimeout(task);
  }, [selectedNodeId, fetchNodeKpis]);

  const injectSelectedFault = async () => {
    setLoading(true);
    setReport(null);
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
      await fetchTopology();
      await fetchNodeKpis(selectedNodeId);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Fault injection failed");
    } finally {
      setLoading(false);
    }
  };

  const resetNetwork = async () => {
    setLoading(true);
    setReport(null);
    try {
      const res = await fetch(`${API_BASE}/api/faults/reset`, { method: "POST" });
      if (!res.ok) throw new Error(`Network reset failed (${res.status})`);
      await fetchTopology();
      await fetchNodeKpis(selectedNodeId);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Network reset failed");
    } finally {
      setLoading(false);
    }
  };

  const runInvestigation = async (commitFix: boolean) => {
    setLoading(true);
    try {
      const approval = commitFix ? report?.selected_action : null;
      if (commitFix && !approval) throw new Error("There is no pending action to approve");
      const endpoint = approval ? "approve" : "investigate";
      const body = approval && report
        ? { investigation_id: report.investigation_id, action_id: approval.action_id }
        : { commit_fix: false };
      const res = await fetch(`${API_BASE}/api/agent/${endpoint}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      if (!res.ok) throw new Error(`Investigation failed (${res.status})`);
      const data: InvestigationReport = await res.json();
      setReport(data);
      if (commitFix) {
        await fetchTopology();
        await fetchNodeKpis(selectedNodeId);
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : "Investigation failed");
    } finally {
      setLoading(false);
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
    <div className="net-shell relative h-screen w-screen overflow-hidden bg-[#f3f1eb] text-[#252923] font-sans">
      {/* Full-bleed Interactive GIS Map */}
      <div className="net-map absolute inset-0 z-0">
        <NetworkMap
          nodes={nodes}
          links={links}
          selectedNodeId={selectedNodeId}
          onSelectNode={setSelectedNodeId}
        />
      </div>

      {/* Top-Center Floating Command Pill */}
      <header className="command-bar absolute top-0 left-0 right-0 z-20 flex items-center gap-3 bg-[#fbfaf7]/95 backdrop-blur border-b border-stone-300/80 shadow-sm px-5 py-3">
        <div className="flex items-center gap-2 pr-4 border-r border-stone-300 mr-auto">
          <Activity className="w-4 h-4 text-teal-700" />
          <span className="text-sm font-semibold tracking-tight text-stone-900">NetTwin AI</span>
        </div>

        <select
          value={selectedFault}
          onChange={(e) => setSelectedFault(e.target.value)}
          className="text-xs bg-white border border-stone-300 rounded-md px-3 py-2 font-medium text-stone-800 focus-visible:outline focus-visible:outline-2 focus-visible:outline-teal-700"
        >
          <option value="fiber">Scenario: Fiber Degradation (LNK-CORE-01-AGG-01)</option>
          <option value="congestion">Scenario: Backhaul Congestion (AGG-03)</option>
          <option value="equipment">Scenario: Tower Radio Fault (TOWER-05)</option>
        </select>

        <button
          onClick={injectSelectedFault}
          disabled={loading}
          className="px-3 py-2 text-xs font-semibold bg-amber-500 text-stone-950 rounded-md hover:bg-amber-400 flex items-center gap-1 disabled:opacity-50 transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-amber-700"
        >
          <Zap className="w-3 h-3" /> Inject
        </button>

        <button
          onClick={() => runInvestigation(false)}
          disabled={loading}
          className="px-3.5 py-2 text-xs font-semibold bg-stone-800 text-white rounded-md hover:bg-stone-700 flex items-center gap-1.5 disabled:opacity-50 transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-stone-700"
        >
          <Play className="w-3 h-3" /> {loading ? "Running..." : "Investigate"}
        </button>

        <button
          onClick={resetNetwork}
          disabled={loading}
          title="Reset Network"
          className="p-2 text-stone-600 hover:text-stone-950 hover:bg-stone-200 rounded-md focus-visible:outline focus-visible:outline-2 focus-visible:outline-teal-700"
        >
          <RotateCcw className="w-3.5 h-3.5" />
        </button>
      </header>

      {error && (
        <div role="alert" className="absolute top-16 left-1/2 -translate-x-1/2 z-30 bg-red-50 border border-red-300 text-red-900 text-xs px-4 py-2 rounded-md shadow-sm">
          {error}
        </div>
      )}

      {/* Left Floating Inspector Panel */}
      <aside className="left-panel absolute top-16 left-4 z-10 w-64 bg-[#fbfaf7]/95 backdrop-blur border border-stone-300 shadow-md rounded-md p-3.5 flex flex-col gap-3">
        <div className="flex items-center justify-between border-b border-stone-300 pb-2">
          <span className="text-[11px] font-semibold uppercase tracking-wider text-stone-500">
            Node Inspector
          </span>
          <span className="text-xs font-mono font-semibold text-teal-800">{selectedNodeId}</span>
        </div>

        {selectedNode && (
          <div className="space-y-2 text-xs">
            <div className="flex items-center justify-between">
              <span className="text-stone-500">Status</span>
              <span
                className={`font-mono font-semibold uppercase px-2 py-0.5 rounded-full text-[10px] ${
                  selectedNode.status === "normal"
                    ? "bg-teal-50 text-teal-800"
                    : "bg-amber-50 text-amber-900"
                }`}
              >
                {selectedNode.status}
              </span>
            </div>
            <div className="flex items-center justify-between">
              <span className="text-stone-500">Region</span>
              <span className="font-medium text-stone-800">{selectedNode.region}</span>
            </div>
            <div className="grid grid-cols-2 gap-2 pt-1">
              <div className="bg-white/80 p-2 border-b border-stone-200">
                <div className="text-[10px] text-stone-500">Latency</div>
                <div className="font-mono font-semibold text-stone-900">
                  {selectedNode.current_kpi.latency_ms} ms
                </div>
              </div>
              <div className="bg-white/80 p-2 border-b border-stone-200">
                <div className="text-[10px] text-stone-500">Packet Loss</div>
                <div className="font-mono font-semibold text-stone-900">
                  {selectedNode.current_kpi.packet_loss_pct}%
                </div>
              </div>
              <div className="bg-white/80 p-2 border-b border-stone-200">
                <div className="text-[10px] text-stone-500">PRB Util</div>
                <div className="font-mono font-semibold text-stone-900">
                  {selectedNode.current_kpi.prb_utilization}%
                </div>
              </div>
              <div className="bg-white/80 p-2 border-b border-stone-200">
                <div className="text-[10px] text-stone-500">SINR</div>
                <div className="font-mono font-semibold text-stone-900">
                  {selectedNode.current_kpi.sinr_db} dB
                </div>
              </div>
            </div>
          </div>
        )}

        <div>
          <div className="flex items-center justify-between text-[10px] text-stone-500 mb-1">
            <span>Latency vs. Contextual Baseline</span>
            {baselineLat && <span className="font-mono">{baselineLat.mean}ms</span>}
          </div>
          <svg viewBox="0 0 260 70" className="w-full h-16 bg-white border border-stone-200">
            {baselineLat && (
              <line
                x1="0"
                y1={65 - (baselineLat.mean / maxLat) * 55}
                x2="260"
                y2={65 - (baselineLat.mean / maxLat) * 55}
                stroke="#a8aaa4"
                strokeDasharray="3 3"
                strokeWidth="1"
              />
            )}
            {points && <polyline fill="none" stroke="#0f766e" strokeWidth="1.8" points={points} />}
          </svg>
        </div>
      </aside>

      {/* Bottom-Left Floating Telemetry Bar */}
      <div className="telemetry-bar absolute bottom-4 left-4 z-10 flex items-center gap-4 bg-[#fbfaf7]/95 backdrop-blur border border-stone-300 shadow-md rounded-md px-4 py-2.5 text-xs">
        <div>
          <div className="text-[10px] uppercase tracking-wider text-stone-500">Active Nodes</div>
          <div className="font-mono font-bold text-sm text-stone-900">{nodes.length}</div>
        </div>
        <div data-divider className="h-6 w-px bg-stone-300" />
        <div>
          <div className="text-[10px] uppercase tracking-wider text-stone-500">Avg Latency</div>
          <div className="font-mono font-bold text-sm text-stone-900">{avgLat} ms</div>
        </div>
        <div data-divider className="h-6 w-px bg-stone-300" />
        <div>
          <div className="text-[10px] uppercase tracking-wider text-stone-500">Anomalies</div>
          <div className={`font-mono font-bold text-sm ${anomalousCount > 0 ? "text-amber-800" : "text-teal-800"}`}>
            {anomalousCount}
          </div>
        </div>
      </div>

      {/* Right Floating Agent & Counterfactual Panel */}
      <aside className="right-panel absolute top-16 right-4 bottom-4 z-10 w-80 bg-[#fbfaf7]/95 backdrop-blur border border-stone-300 shadow-md rounded-md p-4 flex flex-col gap-3 overflow-hidden">
        <div className="flex items-center justify-between border-b border-stone-300 pb-2">
          <div className="flex items-center gap-2">
            <Cpu className="w-4 h-4 text-teal-800" />
            <span className="text-xs font-semibold uppercase tracking-wider text-stone-900">
              Agent Investigation
            </span>
          </div>
          {report && (
              <span className="text-[10px] font-mono text-stone-600">
              {report.disposition || report.state}
            </span>
          )}
        </div>

        {!report ? (
          <div className="flex-1 flex flex-col items-center justify-center text-center px-4 text-xs leading-relaxed text-stone-600">
            <p>Select a fault scenario above, click <strong>Inject</strong>, then click <strong>Investigate</strong> to run the Groq function-calling agent.</p>
          </div>
        ) : (
          <div className="flex-1 overflow-y-auto space-y-3 pr-1">
              <div className="flex items-center justify-between text-[11px] font-mono bg-stone-100 px-2.5 py-1.5 border-y border-stone-200 text-stone-600">
              <span>{report.mode} ({report.model_name})</span>
              {report.token_usage?.total_tokens ? (
                <span>{report.token_usage.total_tokens} tok</span>
              ) : null}
            </div>

            {report.hypothesis && (
              <div className="border-l-2 border-amber-600 bg-amber-50/60 p-2.5 space-y-1">
                <div className="flex items-center justify-between text-xs font-semibold text-stone-900">
                  <span className="flex items-center gap-1">
                    <AlertTriangle className="w-3.5 h-3.5 text-amber-700" />
                    {report.hypothesis.root_cause_id}
                  </span>
                  <span className="font-mono text-[11px]">
                    {(report.hypothesis.confidence * 100).toFixed(0)}% • {report.active_anomaly_count} anomalies
                  </span>
                </div>
                <ul className="text-[11px] text-stone-600 list-disc pl-4 space-y-0.5">
                  {report.hypothesis.evidence.map((e, i) => (
                    <li key={i}>{e}</li>
                  ))}
                </ul>
              </div>
            )}

            {report.selected_action && report.verification && (
              <div className={`border-l-2 ${report.verification.verified ? "border-teal-700 bg-teal-50/70" : "border-amber-600 bg-amber-50/70"} p-2.5 space-y-2`}>
                <div className={`flex items-center justify-between text-xs font-semibold ${report.verification.verified ? "text-teal-900" : "text-amber-950"}`}>
                  <span className="flex items-center gap-1">
                    <ShieldCheck className={`w-3.5 h-3.5 ${report.verification.verified ? "text-teal-700" : "text-amber-700"}`} />
                    {report.verification.verified ? "Sustained recovery verified" : report.verification.verification_steps > 0 ? "Recovery not verified" : "Counterfactual estimate"}
                  </span>
                  <span className="font-mono text-[11px] text-stone-700">
                    {report.verification.recovery_pct}% latency recovery
                  </span>
                </div>
                <div className="text-[11px] text-stone-700">Proposed: {report.selected_action.action_type} · {report.selected_action.target_id}</div>
                <div className="grid grid-cols-2 gap-2 text-[11px] font-mono">
                  <div className="bg-white p-1.5 border border-stone-200">
                    Lat: {report.verification.before_avg_latency_ms} →{" "}
                    <span className="text-teal-800 font-bold">{report.verification.after_avg_latency_ms}ms</span>
                  </div>
                  <div className="bg-white p-1.5 border border-stone-200">
                    Loss: {report.verification.before_avg_loss_pct} →{" "}
                    <span className="text-teal-800 font-bold">{report.verification.after_avg_loss_pct}%</span>
                  </div>
                </div>
                <p className="text-[11px] leading-relaxed text-stone-700">{report.verification.summary}</p>
                {report.verification.verification_steps > 0 && (
                  <p className="text-[10px] text-stone-500">{report.verification.verification_steps} new observations · peak backup path {report.verification.secondary_path_max_utilization_pct}%</p>
                )}
                {!report.verification.verified && report.verification.verification_steps === 0 && anomalousCount > 0 && (
                  <button
                    onClick={() => runInvestigation(true)}
                    disabled={loading}
                    className="w-full py-2 text-xs font-semibold bg-teal-800 text-white hover:bg-teal-700 flex items-center justify-center gap-1.5 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-teal-800"
                  >
                    <CheckCircle2 className="w-3.5 h-3.5" /> Approve & Commit Fix
                  </button>
                )}
              </div>
            )}

            <div>
              <div className="flex items-center gap-1 text-[10px] font-semibold uppercase tracking-wider text-stone-500 mb-1">
                <Terminal className="w-3 h-3" /> Tool Trace ({report.tool_calls.length})
              </div>
              <div className="border-y border-stone-300 divide-y divide-stone-200 text-[11px] font-mono overflow-hidden">
                {report.tool_calls.map((tc) => (
                  <div key={tc.step} className="p-2 bg-white/70">
                    <div className="flex justify-between text-stone-800">
                      <span>{tc.step}. <strong>{tc.tool_name}</strong></span>
                      <span className="text-stone-500">{tc.duration_ms}ms</span>
                    </div>
                    <div className="text-stone-600 truncate">{tc.result_summary}</div>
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
