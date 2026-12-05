import Link from "next/link";
import { Activity, ArrowDown, ArrowRight, GitBranch, Radio, ShieldCheck, Waves } from "lucide-react";
import NetworkHeroScene from "../components/NetworkHeroScene";

const workflow = [
  ["01", "Detect", "Correlate telemetry with topology to find the initiating fault."],
  ["02", "Investigate", "Inspect live evidence and trace dependencies across the network."],
  ["03", "Simulate", "Evaluate a candidate intervention against an isolated twin."],
  ["04", "Verify", "Require fresh observations before marking recovery complete."],
];

function TopologyIllustration() {
  const nodes = [[72, 200], [170, 140], [220, 245], [320, 96], [360, 190], [450, 130], [500, 240], [600, 82], [650, 180], [725, 120], [790, 220]];
  const edges = [[0,1],[0,2],[1,2],[1,3],[1,4],[2,4],[3,4],[3,5],[4,5],[4,6],[5,6],[5,7],[5,8],[6,8],[7,8],[7,9],[8,9],[8,10],[9,10]];
  return <svg className="topology-svg" viewBox="0 0 860 330" role="img" aria-label="Illustrative telecom topology showing an upstream fault and downstream affected nodes">
    <defs><radialGradient id="faultGlow"><stop stopColor="#bd5b35" stopOpacity=".38"/><stop offset="1" stopColor="#bd5b35" stopOpacity="0"/></radialGradient></defs>
    <ellipse cx="360" cy="190" rx="100" ry="100" fill="url(#faultGlow)" />
    {edges.map(([a,b], i) => <line key={`e${i}`} x1={nodes[a][0]} y1={nodes[a][1]} x2={nodes[b][0]} y2={nodes[b][1]} className={i === 6 || i === 8 ? "topology-edge edge-fault" : i > 7 && i < 14 ? "topology-edge edge-affected" : "topology-edge"} />)}
    {nodes.map(([x,y],i) => <g key={`n${i}`} className={`topology-node ${i === 4 ? "node-fault" : i > 4 && i < 9 ? "node-affected" : ""}`}>
      {i === 4 && <circle cx={x} cy={y} r="26" className="fault-ring"/>}
      <circle cx={x} cy={y} r={i === 4 ? 7 : i === 3 || i === 7 ? 6 : 4.5} />
      {(i === 3 || i === 4 || i === 7) && <text x={x+11} y={y-11}>{i === 4 ? "FAULT · LNK-CORE-01" : i === 3 ? "CORE-01" : "AGG-04"}</text>}
    </g>)}
    <path d="M360 190 C400 160 420 142 450 130 S510 145 550 130" className="signal-flow" />
  </svg>;
}

export default function LandingPage() {
  return <main className="landing-page">
    <nav className="landing-nav" aria-label="Main navigation">
      <Link className="brand" href="/"><span className="brand-mark"><Activity size={17}/></span><span>NetTwin <b>AI</b></span></Link>
      <div className="nav-links"><a href="#method">Method</a><a href="#architecture">Architecture</a><a href="#evaluation">Evaluation</a></div>
      <Link className="nav-cta" href="/dashboard">Open workspace <ArrowRight size={15}/></Link>
    </nav>

    <section className="hero" id="overview">
      <div className="hero-copy">
        <p className="eyebrow"><span/> ZYRELYX GLOBAL AI HACKATHON</p>
        <h1>See the fault<br/>behind the <em>alerts.</em></h1>
        <p className="hero-deck">An AI agent for network operations. Investigate incidents, test remediation in a digital twin, and verify recovery from fresh observations.</p>
        <div className="hero-actions"><Link className="button-primary" href="/dashboard">Explore the workspace <ArrowRight size={16}/></Link><a className="text-link" href="#method">How it works <ArrowDown size={14}/></a></div>
        <p className="hero-note">Human approval stays in the loop. Recovery is earned by evidence.</p>
      </div>
      <div className="hero-visual">
        <div className="visual-topline"><span>NETWORK PROPAGATION MODEL</span><span>ILLUSTRATIVE</span></div>
        <NetworkHeroScene fallback={<TopologyIllustration />} />
        <div className="visual-caption"><span><i className="legend-dot fault"/> Initiating fault</span><span><i className="legend-dot affected"/> Downstream impact</span><span><i className="legend-line"/> Dependency link</span></div>
      </div>
      <div className="hero-index"><span>01 / 04</span><span>Fault → evidence → verified recovery</span></div>
    </section>

    <section className="signal-strip" aria-label="Platform workflow capabilities">
      <div><Radio/><span>Contextual detection</span></div><div><GitBranch/><span>Topology-aware RCA</span></div><div><Waves/><span>Counterfactual simulation</span></div><div><ShieldCheck/><span>Independent verification</span></div>
    </section>

    <section className="editorial-section method-section" id="method">
      <div className="section-heading"><p className="eyebrow">FROM ALARM TO UNDERSTANDING</p><h2>One failure can look<br/>like a hundred symptoms.</h2><p>NetTwin follows dependencies upstream, tests its explanation against telemetry, then asks an operator before any intervention is committed.</p></div>
      <div className="workflow-list">{workflow.map(([n,title,body]) => <article className="workflow-step" key={n}><span className="step-number">{n}</span><div><h3>{title}</h3><p>{body}</p></div><ArrowRight size={17}/></article>)}</div>
    </section>

    <section className="workspace-band">
      <div className="workspace-copy"><p className="eyebrow">THE OPERATIONS WORKSPACE</p><h2>The map is where<br/>the investigation starts.</h2><p>Explore actual network nodes and links, select a node to inspect its KPIs, then run the investigator against the current simulator state.</p><Link className="text-link" href="/dashboard">Open NetTwin workspace <ArrowRight size={15}/></Link></div>
      <div className="map-preview" aria-label="Stylized preview of the network operations map">
        <div className="map-grid"/><div className="map-contours"/>
        <svg viewBox="0 0 640 300" aria-hidden="true"><g className="preview-links"><path d="M90 180 190 115 280 150 355 70 440 120 535 80"/><path d="M190 115 205 230 280 150 390 220 440 120 520 215 535 80"/><path d="M280 150 355 70 440 120 520 215"/></g>{[[90,180],[190,115],[280,150],[355,70],[440,120],[535,80],[205,230],[390,220],[520,215]].map(([x,y],i)=><circle key={i} cx={x} cy={y} r={i===2?7:5} className={i===2?"preview-fault":"preview-node"}/>)}</svg>
        <div className="map-preview-label"><span className="legend-dot fault"/> Topology preview · illustrative</div>
      </div>
    </section>

    <section className="editorial-section split-section"><div><p className="eyebrow">COUNTERFACTUAL REMEDIATION</p><h2>Test the intervention<br/>before committing it.</h2><p>Candidate changes are evaluated in an isolated simulator state. Operators see the exact proposed action, target, expected impact and secondary checks before approval.</p></div><div className="path-diagram"><div className="path-row"><span>Current path</span><i/><b>DEGRADED</b></div><div className="path-row proposed"><span>Proposed backup</span><i/><b>SIMULATED</b></div><div className="path-footer"><span>Counterfactual only</span><span>Operator approval required</span></div></div></section>

    <section className="verification-section"><div><p className="eyebrow">INDEPENDENT RECOVERY VERIFICATION</p><h2>A proposed fix is not<br/>proof of recovery.</h2><p>After approval, the backend gathers five fresh observations across its verification window. If acceptance criteria fail, the incident remains open for escalation.</p></div><div className="verification-timeline" aria-label="Five fresh observations are required for recovery verification">{[1,2,3,4,5].map(n=><div key={n}><span className="tick-dot"/><small>OBS {String(n).padStart(2,"0")}</small></div>)}<p>Fresh observations · values shown in the workspace come from the simulator</p></div></section>

    <section className="architecture-section" id="architecture"><div className="section-heading compact"><p className="eyebrow">SYSTEM ARCHITECTURE</p><h2>Reasoning with a deterministic ground truth.</h2><p>The model proposes and explains. Topology, simulation and recovery checks remain inspectable application logic.</p></div><div className="architecture-flow"><div><b>Next.js</b><small>Operations UI</small></div><span>↔</span><div><b>FastAPI</b><small>Agent orchestration</small></div><span>↔</span><div><b>Groq LLM</b><small>Structured tool calls</small></div><i/><div className="architecture-backends"><div><b>NetworkX</b><small>Topology & RCA</small></div><div><b>Deterministic simulator</b><small>Counterfactual & verification</small></div></div></div></section>

    <section className="evaluation-section" id="evaluation"><div><p className="eyebrow">EVALUATION</p><h2>Measured within a synthetic scope.</h2></div><div><p>The repository includes a regression benchmark for synthetic fault scenarios. These results describe that benchmark only; they do not establish production accuracy or network-scale performance. Use the workspace to inspect a fresh demonstration and its actual outputs.</p><Link className="text-link" href="/dashboard">Inspect a demonstration <ArrowRight size={15}/></Link></div></section>

    <footer className="landing-footer"><Link className="brand" href="/"><span className="brand-mark"><Activity size={17}/></span><span>NetTwin <b>AI</b></span></Link><span>Investigate the network. Test the fix. Verify the outcome.</span><div><a href="https://github.com/MANASMATHUR/NetTwin" target="_blank" rel="noreferrer">Source code <ArrowRight size={13}/></a><a href="https://github.com/MANASMATHUR/NetTwin#readme" target="_blank" rel="noreferrer">Documentation</a><Link href="/dashboard">Workspace</Link></div></footer>
  </main>;
}
