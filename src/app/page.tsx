"use client";

import Link from "next/link";
import {
  Activity,
  ArrowRight,
  BarChart3,
  CheckCircle2,
  Cpu,
  GitBranch,
  Search,
  ShieldCheck,
} from "lucide-react";

export default function LandingPage() {
  return (
    <div className="min-h-screen bg-[#060913] text-slate-100 font-sans selection:bg-blue-500/30">
      {/* Subtle Top Radial Glow */}
      <div className="pointer-events-none fixed inset-0 overflow-hidden">
        <div className="absolute -top-40 left-1/2 -translate-x-1/2 w-[900px] h-[500px] rounded-full bg-blue-600/15 blur-[140px]" />
      </div>

      {/* Navbar */}
      <nav className="relative z-10 max-w-6xl mx-auto px-6 py-5 flex items-center justify-between">
        <div className="flex items-center gap-2.5">
          <div className="w-8 h-8 rounded-lg bg-gradient-to-br from-blue-500 to-indigo-600 flex items-center justify-center shadow-lg shadow-blue-500/20">
            <Activity className="w-4 h-4 text-white" />
          </div>
          <span className="text-base font-bold tracking-tight text-white">NetTwin AI</span>
        </div>

        <div className="hidden md:flex items-center gap-8 text-sm text-slate-400">
          <a href="#overview" className="hover:text-white transition-colors">Overview</a>
          <a href="#architecture" className="hover:text-white transition-colors">Architecture</a>
          <a href="#evaluation" className="hover:text-white transition-colors">Evaluation</a>
        </div>

        <Link
          href="/dashboard"
          className="px-4 py-2 text-xs font-semibold rounded-full border border-slate-700 bg-slate-900/80 text-white hover:border-blue-500 hover:bg-slate-800 transition-all flex items-center gap-1.5"
        >
          Launch Dashboard <ArrowRight className="w-3.5 h-3.5" />
        </Link>
      </nav>

      {/* Hero Section */}
      <section id="overview" className="relative z-10 max-w-6xl mx-auto px-6 pt-12 pb-20 grid grid-cols-1 lg:grid-cols-12 gap-12 items-center">
        <div className="lg:col-span-6 space-y-6">
          <div className="inline-flex items-center gap-2 px-3 py-1 rounded-full border border-blue-500/30 bg-blue-500/10 text-blue-300 text-[11px] font-semibold tracking-wider uppercase">
            Zyrelyx Global AI Hackathon
          </div>

          <h1 className="text-4xl sm:text-5xl font-bold tracking-tight text-white leading-[1.1]">
            NetTwin AI
            <span className="block mt-2 bg-gradient-to-r from-blue-400 via-indigo-400 to-cyan-300 bg-clip-text text-transparent">
              Investigate. Simulate. Recover.
            </span>
          </h1>

          <p className="text-base sm:text-lg text-slate-300 leading-relaxed max-w-xl">
            An AI agent that investigates network incidents, tests remediation in a digital twin,
            and independently verifies recovery.
          </p>

          <div className="flex flex-wrap items-center gap-4 pt-2">
            <Link
              href="/dashboard"
              className="px-6 py-3 rounded-full bg-gradient-to-r from-blue-600 to-indigo-600 text-white text-sm font-semibold hover:from-blue-500 hover:to-indigo-500 shadow-lg shadow-blue-600/25 flex items-center gap-2 transition-all"
            >
              Launch Live NOC <ArrowRight className="w-4 h-4" />
            </Link>
            <a
              href="#evaluation"
              className="px-6 py-3 rounded-full border border-slate-700 bg-slate-900/60 text-slate-200 text-sm font-medium hover:border-slate-500 transition-all"
            >
              View Benchmark
            </a>
          </div>
        </div>

        {/* Hero Right: Live Digital Twin Preview Card */}
        <div className="lg:col-span-6">
          <div className="rounded-2xl border border-slate-800 bg-[#0B1120]/90 backdrop-blur-xl p-5 shadow-2xl shadow-blue-950/40 space-y-4">
            <div className="flex items-center justify-between border-b border-slate-800 pb-3">
              <div className="flex items-center gap-2">
                <span className="w-2 h-2 rounded-full bg-emerald-400" />
                <span className="text-xs font-mono text-slate-300">48-Node Telecom Digital Twin</span>
              </div>
              <span className="text-[11px] font-mono px-2 py-0.5 rounded bg-blue-500/15 text-blue-300 border border-blue-500/30">
                GROQ_LLM • openai/gpt-oss-20b
              </span>
            </div>

            {/* Simulated Topology & Incident Callout */}
            <div className="rounded-xl border border-slate-800/80 bg-[#060913] p-4 space-y-3">
              <div className="flex items-center justify-between">
                <span className="text-xs font-semibold text-amber-400 flex items-center gap-1.5">
                  <span className="w-2 h-2 rounded-full bg-amber-400" />
                  Root Cause Isolated: LNK-CORE-01-AGG-01
                </span>
                <span className="text-[11px] font-mono text-slate-400">5 tool calls • 4,730 tok</span>
              </div>

              <div className="space-y-1.5 text-xs font-mono text-slate-300">
                <div className="flex items-center justify-between bg-slate-900/80 px-3 py-1.5 rounded">
                  <span className="flex items-center gap-2">
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
                    get_active_anomalies
                  </span>
                  <span className="text-slate-500">8 anomalies</span>
                </div>
                <div className="flex items-center justify-between bg-slate-900/80 px-3 py-1.5 rounded">
                  <span className="flex items-center gap-2">
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
                    test_root_cause_hypothesis
                  </span>
                  <span className="text-slate-500">fiber_degradation</span>
                </div>
                <div className="flex items-center justify-between bg-slate-900/80 px-3 py-1.5 rounded">
                  <span className="flex items-center gap-2">
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400" />
                    simulate_remediation → verify_recovery
                  </span>
                  <span className="text-emerald-400">90.0% recovery</span>
                </div>
              </div>
            </div>

            {/* Before / After KPI Strip */}
            <div className="grid grid-cols-3 gap-3 text-center">
              <div className="rounded-lg border border-slate-800 bg-slate-900/50 p-3">
                <div className="text-[11px] text-slate-400">Latency</div>
                <div className="text-sm font-mono font-bold text-emerald-400 mt-0.5">11.76 ms</div>
                <div className="text-[10px] text-slate-500">from 118.05 ms</div>
              </div>
              <div className="rounded-lg border border-slate-800 bg-slate-900/50 p-3">
                <div className="text-[11px] text-slate-400">Packet Loss</div>
                <div className="text-sm font-mono font-bold text-emerald-400 mt-0.5">0.053%</div>
                <div className="text-[10px] text-slate-500">from 10.715%</div>
              </div>
              <div className="rounded-lg border border-slate-800 bg-slate-900/50 p-3">
                <div className="text-[11px] text-slate-400">Anomalies</div>
                <div className="text-sm font-mono font-bold text-emerald-400 mt-0.5">0</div>
                <div className="text-[10px] text-slate-500">from 8 active</div>
              </div>
            </div>
          </div>
        </div>
      </section>

      {/* 4-Column Feature Strip */}
      <section id="architecture" className="relative z-10 border-y border-slate-800/80 bg-[#080D1A]">
        <div className="max-w-6xl mx-auto px-6 py-12 grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-8">
          <div className="space-y-2">
            <Search className="w-5 h-5 text-blue-400" />
            <h3 className="text-sm font-semibold text-white">Contextual Anomaly Detection</h3>
            <p className="text-xs text-slate-400 leading-relaxed">
              Per-node, hour-of-day, and weekday/weekend rolling baselines eliminate false alarms during normal traffic peaks.
            </p>
          </div>
          <div className="space-y-2">
            <GitBranch className="w-5 h-5 text-indigo-400" />
            <h3 className="text-sm font-semibold text-white">Topology-Aware RCA</h3>
            <p className="text-xs text-slate-400 leading-relaxed">
              Traverses the NetworkX dependency graph to isolate one upstream root cause from downstream alarm storms.
            </p>
          </div>
          <div className="space-y-2">
            <Cpu className="w-5 h-5 text-cyan-400" />
            <h3 className="text-sm font-semibold text-white">Counterfactual Remediation</h3>
            <p className="text-xs text-slate-400 leading-relaxed">
              Groq function-calling agent tests candidate fixes in the digital twin before requesting human approval.
            </p>
          </div>
          <div className="space-y-2">
            <ShieldCheck className="w-5 h-5 text-emerald-400" />
            <h3 className="text-sm font-semibold text-white">Independent Verification</h3>
            <p className="text-xs text-slate-400 leading-relaxed">
              Deterministic post-fix checks verify measurable KPI recovery before an incident can be marked RESOLVED.
            </p>
          </div>
        </div>
      </section>

      {/* Evaluation Section */}
      <section id="evaluation" className="relative z-10 max-w-6xl mx-auto px-6 py-16">
        <div className="flex flex-col md:flex-row md:items-end justify-between gap-4 mb-8">
          <div>
            <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wider text-blue-400 mb-2">
              <BarChart3 className="w-4 h-4" /> Held-Out Synthetic Benchmark
            </div>
            <h2 className="text-2xl font-bold text-white">12 Unseen Fault Scenarios</h2>
            <p className="text-xs text-slate-400 mt-1">
              Evaluated via <code className="text-slate-300">backend/evaluate.py</code> across fiber degradation, backhaul congestion, and equipment faults.
            </p>
          </div>
          <Link
            href="/dashboard"
            className="text-xs font-semibold text-blue-400 hover:text-blue-300 flex items-center gap-1"
          >
            Open Interactive NOC <ArrowRight className="w-3.5 h-3.5" />
          </Link>
        </div>

        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
          <div className="rounded-xl border border-slate-800 bg-[#0B1120] p-5">
            <div className="text-xs text-slate-400">Top-1 RCA Accuracy</div>
            <div className="text-2xl font-mono font-bold text-white mt-1">100.0%</div>
          </div>
          <div className="rounded-xl border border-slate-800 bg-[#0B1120] p-5">
            <div className="text-xs text-slate-400">Mean Active Anomalies</div>
            <div className="text-2xl font-mono font-bold text-white mt-1">5.58</div>
          </div>
          <div className="rounded-xl border border-slate-800 bg-[#0B1120] p-5">
            <div className="text-xs text-slate-400">Fix Verification Rate</div>
            <div className="text-2xl font-mono font-bold text-white mt-1">100.0%</div>
          </div>
          <div className="rounded-xl border border-slate-800 bg-[#0B1120] p-5">
            <div className="text-xs text-slate-400">Avg Latency Recovery</div>
            <div className="text-2xl font-mono font-bold text-emerald-400 mt-1">60.0%</div>
          </div>
        </div>
      </section>
    </div>
  );
}
