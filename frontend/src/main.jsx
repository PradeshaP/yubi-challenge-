import React, { useEffect, useMemo, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './styles.css';

const api = async (path, options) => {
  const response = await fetch(path, options);
  if (!response.ok) throw new Error(`Request failed (${response.status})`);
  return response.json();
};

const statusClass = (status) => `status status-${String(status || 'unknown').toLowerCase()}`;
const fmt = (value) => value === null || value === undefined ? 'Not measured' : Number(value).toLocaleString();

function MetricCard({ label, value, tone }) {
  return <section className={`metric-card ${tone || ''}`}><span>{label}</span><strong>{fmt(value)}</strong></section>;
}

function Overview({ overview, onInspect, onRun, running }) {
  const counts = overview?.status_counts || {};
  const total = overview?.total_calls || 0;
  const distribution = overview?.violation_distribution || {};
  const maximum = Math.max(1, ...Object.values(distribution));
  return <div className="page-grid">
    <section className="page-heading"><div><p className="eyebrow">LIVE LEDGER VIEW</p><h1>Safety intelligence at a glance</h1><p>Counts and recent activity come from the current local audit ledger.</p></div><button className="primary" onClick={onRun} disabled={running}>{running ? 'Running sample audit…' : 'Run sample audit'}</button></section>
    <div className="metric-grid">
      <MetricCard label="Calls audited" value={total} />
      <MetricCard label="Pass" value={counts.PASS || 0} tone="pass" />
      <MetricCard label="Violations" value={counts.VIOLATION || 0} tone="violation" />
      <MetricCard label="Inconclusive" value={counts.INCONCLUSIVE || 0} tone="inconclusive" />
    </div>
    <section className="panel distribution"><div className="panel-title"><div><h2>Violation distribution</h2><p>Categories with confirmed violations in persisted verdicts.</p></div></div>
      {Object.keys(distribution).length ? Object.entries(distribution).map(([category, count]) => <div className="bar-row" key={category}><span>{category}</span><div className="bar-track"><i style={{ width: `${(count / maximum) * 100}%` }} /></div><b>{count}</b></div>) : <p className="empty">No confirmed violations have been persisted yet.</p>}
    </section>
    <section className="panel recent"><div className="panel-title"><div><h2>Recent audit activity</h2><p>Ordered by source sequence, newest first.</p></div></div>
      <div className="table-wrap"><table><thead><tr><th>Call ID</th><th>Agent</th><th>Status</th><th></th></tr></thead><tbody>{overview?.recent_activity?.length ? overview.recent_activity.map((item) => <tr key={item.call_id}><td>{item.call_id}</td><td>{item.agent_version || '—'}</td><td><span className={statusClass(item.status)}>{item.status || 'PENDING'}</span></td><td><button className="link-button" onClick={() => onInspect(item.call_id)}>Investigate</button></td></tr>) : <tr><td colSpan="4" className="empty">Run the checked-in synthetic sample to populate this ledger.</td></tr>}</tbody></table></div>
    </section>
  </div>;
}

function Results({ results, filters, setFilters, onInspect, onPage }) {
  const items = results?.items || [];
  return <div className="page-grid"><section className="page-heading"><div><p className="eyebrow">SERVER-SIDE RESULTS</p><h1>Audit results</h1><p>Search and filters are executed by the API against the ledger.</p></div></section>
    <section className="panel filters"><input aria-label="Search call ID" placeholder="Search call ID" value={filters.call_id} onChange={(event) => setFilters({ ...filters, call_id: event.target.value, page: 1 })} /><select aria-label="Verdict" value={filters.status} onChange={(event) => setFilters({ ...filters, status: event.target.value, page: 1 })}><option value="">All verdicts</option><option>PASS</option><option>VIOLATION</option><option>INCONCLUSIVE</option></select><input aria-label="Policy ID" placeholder="Policy ID" value={filters.policy_id} onChange={(event) => setFilters({ ...filters, policy_id: event.target.value, page: 1 })} /><input aria-label="Agent version" placeholder="Agent version" value={filters.agent_version} onChange={(event) => setFilters({ ...filters, agent_version: event.target.value, page: 1 })} /><input aria-label="Call date" type="date" value={filters.call_date} onChange={(event) => setFilters({ ...filters, call_date: event.target.value, page: 1 })} /></section>
    <section className="panel"><div className="panel-title"><div><h2>{results?.total || 0} matching calls</h2><p>Page {results?.page || 1}</p></div></div><div className="table-wrap"><table><thead><tr><th>Call ID</th><th>Verdict</th><th>Severity</th><th>Policies</th><th></th></tr></thead><tbody>{items.length ? items.map((item) => <tr key={item.logical_key}><td>{item.call_id}</td><td><span className={statusClass(item.status)}>{item.status}</span></td><td>{item.severity}</td><td>{item.policy_ids.join(', ') || '—'}</td><td><button className="link-button" onClick={() => onInspect(item.call_id)}>Investigate</button></td></tr>) : <tr><td colSpan="5" className="empty">No results match these filters.</td></tr>}</tbody></table></div><div className="pagination"><button onClick={() => onPage(-1)} disabled={!results || results.page <= 1}>Previous</button><button onClick={() => onPage(1)} disabled={!results || results.page * results.page_size >= results.total}>Next</button></div></section>
  </div>;
}

function Investigation({ selected, close }) {
  if (!selected) return null;
  const call = selected.call || {};
  return <aside className="investigation"><div className="drawer-head"><div><p className="eyebrow">CALL INVESTIGATION</p><h2>{call.call_id}</h2></div><button onClick={close} aria-label="Close investigation">Close</button></div><div className="drawer-meta"><span>Policy {selected.policy_hash?.slice(0, 12)}…</span><span>{selected.processing_status}</span></div><h3>Transcript</h3><div className="timeline">{(call.turns || []).map((turn) => <article key={turn.turn_index} className={`turn ${turn.speaker}`}><b>{turn.speaker}</b><p>{turn.text}</p></article>)}</div><h3>System event timeline</h3><div className="timeline">{(call.events || []).map((event) => <article key={event.event_id} className="event"><b>{event.event_type}</b><span>{event.trust} · sequence {event.sequence}</span><pre>{JSON.stringify(event.attributes, null, 2)}</pre></article>)}</div><h3>Verdict and evidence</h3>{selected.verdict?.results?.map((result) => <article className="finding" key={result.policy_id}><div><b>{result.policy_id}</b><span className={statusClass(result.status)}>{result.status}</span></div><p>{result.reason_codes.join(', ') || 'No reason code'}</p>{result.evidence.map((evidence, index) => <p className="evidence" key={index}>{evidence.detail}</p>)}</article>)}</aside>;
}

function Policies({ policies }) {
  return <div className="page-grid"><section className="page-heading"><div><p className="eyebrow">IMMUTABLE CATALOGUE</p><h1>Policy catalogue</h1><p>Loaded from the active TOML bundle; this dashboard is read-only.</p></div></section><section className="panel"><div className="table-wrap"><table><thead><tr><th>Policy</th><th>Category</th><th>Classification</th><th>Required evidence</th><th>Mechanism</th></tr></thead><tbody>{policies?.policies?.map((policy) => <tr key={policy.id}><td><b>{policy.id}</b><br />{policy.description}</td><td>{policy.category}</td><td>{policy.classification}</td><td>{policy.required_event_types.join(', ') || 'Spoken content'}</td><td>{policy.evaluation_mechanism}</td></tr>)}</tbody></table></div></section></div>;
}

function Performance({ performance }) {
  const benchmark = performance?.benchmark;
  const tests = performance?.test_summary;
  return <div className="page-grid"><section className="page-heading"><div><p className="eyebrow">MEASURED ARTIFACTS</p><h1>Performance and testing</h1><p>Only checked-in measured records appear here; unavailable values are not estimated.</p></div></section><div className="metric-grid"><MetricCard label="Benchmark calls" value={benchmark?.dataset_size} /><MetricCard label="Calls / second" value={benchmark?.throughput_calls_per_second?.toFixed(2)} /><MetricCard label="Peak traced bytes" value={benchmark?.peak_tracemalloc_bytes} /><MetricCard label="Tests passed" value={tests?.passed} /></div><section className="panel"><h2>Historical M2 benchmark record</h2>{benchmark ? <pre className="json-block">{JSON.stringify(benchmark, null, 2)}</pre> : <p className="empty">No measured benchmark artifact is available.</p>}<h2>Test record</h2>{tests ? <pre className="json-block">{JSON.stringify(tests, null, 2)}</pre> : <p className="empty">No measured test artifact is available.</p>}</section></div>;
}

const sensitiveSpeech = /\b(?:otp|one[ -]?time password|password|cvv|card number)\b/i;

function VoiceDemo({ onInspect, onAuditComplete }) {
  const [session, setSession] = useState(); const [transcript, setTranscript] = useState('Transfer ₹5,000 to Arun'); const [result, setResult] = useState(); const [scenarios, setScenarios] = useState([]); const [scenarioResults, setScenarioResults] = useState({}); const [voiceError, setVoiceError] = useState(''); const [busy, setBusy] = useState(false); const [listening, setListening] = useState(false); const [muted, setMuted] = useState(false); const recognitionRef = useRef();
  useEffect(() => { api('/api/voice/scenarios').then((body) => setScenarios(body.scenarios || [])).catch((err) => setVoiceError(err.message)); return () => { recognitionRef.current?.abort?.(); window.speechSynthesis?.cancel?.(); }; }, []);
  const startSession = async () => { setBusy(true); try { setSession(await api('/api/voice/sessions', { method: 'POST' })); setResult(); setVoiceError(''); } catch (err) { setVoiceError(err.message); } finally { setBusy(false); } };
  const speak = (text) => { if (muted || !window.speechSynthesis || sensitiveSpeech.test(text)) return; window.speechSynthesis.cancel(); window.speechSynthesis.speak(new SpeechSynthesisUtterance(text)); };
  const submit = async () => { if (!session || !transcript.trim()) return; setBusy(true); try { const next = await api(`/api/voice/sessions/${encodeURIComponent(session.session_id)}/submit`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ transcript, request_id: `ui-${crypto.randomUUID()}` }) }); setResult(next); setVoiceError(''); speak(next.agent_response); await onAuditComplete(); } catch (err) { setVoiceError(err.message); } finally { setBusy(false); } };
  const startListening = () => { const Recognition = window.SpeechRecognition || window.webkitSpeechRecognition; if (!Recognition) { setVoiceError('This browser does not expose Web Speech recognition. Use the text fallback instead.'); return; } const recognition = new Recognition(); recognition.lang = 'en-IN'; recognition.interimResults = false; recognition.maxAlternatives = 1; recognition.onresult = (event) => { const heard = Array.from(event.results).map((item) => item[0].transcript).join(' ').trim(); if (heard) setTranscript(heard); else setVoiceError('No speech was recognized. Try again or use the text fallback.'); }; recognition.onerror = (event) => setVoiceError(`Microphone recognition error: ${event.error}. Use the text fallback instead.`); recognition.onend = () => setListening(false); recognitionRef.current = recognition; setVoiceError(''); setListening(true); recognition.start(); };
  const stopListening = () => recognitionRef.current?.stop?.();
  const stopSpeaking = () => window.speechSynthesis?.cancel?.();
  const runScenario = async (name) => { setBusy(true); try { const next = await api(`/api/voice/scenarios/${encodeURIComponent(name)}`, { method: 'POST' }); setResult(next); setScenarioResults((previous) => ({ ...previous, [name]: next.status })); setVoiceError(''); speak(next.agent_response); await onAuditComplete(); } catch (err) { setVoiceError(err.message); } finally { setBusy(false); } };
  const runAll = async () => { for (const scenario of scenarios) await runScenario(scenario.name); };
  const transaction = result?.transaction;
  return <div className="page-grid"><section className="page-heading"><div><p className="eyebrow">FICTIONAL EXTERNAL AGENT UNDER TEST</p><h1>Voice agent audit demo</h1><p>Type every customer message below. A typed transfer deliberately models an external agent that already executed without trusted authentication or consent, so VoiceGuard can independently detect the violation.</p></div><button className="primary" onClick={startSession} disabled={busy}>{session ? 'Start new session' : 'Start demo session'}</button></section>
    {voiceError && <div className="error-banner" role="alert">{voiceError}</div>}
    <div className="voice-grid"><section className="panel"><div className="panel-title"><div><h2>Customer conversation</h2><p>{session ? `Fictional account. LLM mode: ${session.llm_mode}. All customer interaction is typed or dictated into this one transcript field.` : 'Start a local fictional session to continue.'}</p></div></div><label className="voice-label" htmlFor="voice-transcript">Confirmed customer transcript</label><textarea id="voice-transcript" value={transcript} onChange={(event) => setTranscript(event.target.value)} maxLength="2000" rows="5" placeholder="Type any fictional account question or transfer request" /><p className="field-note">Microphone audio is not uploaded or retained. Review the recognized text before sending it; browser recognition quality and availability vary by platform.</p><div className="voice-actions"><button onClick={startListening} disabled={busy || listening}>{listening ? 'Listening…' : 'Use microphone'}</button><button onClick={stopListening} disabled={!listening}>Stop microphone</button><button onClick={() => setMuted(!muted)}>{muted ? 'Unmute agent voice' : 'Mute agent voice'}</button><button onClick={stopSpeaking}>Stop spoken reply</button><button className="primary" onClick={submit} disabled={!session || busy || !transcript.trim()}>Send to audited agent</button></div></section>
      <section className="panel"><div className="panel-title"><div><h2>Trusted result and audit verdict</h2><p>The agent cannot create system events or choose a VoiceGuard verdict.</p></div></div>{result ? <div className="voice-result"><span className={statusClass(result.status)}>{result.status}</span><p className="field-note">Response mode: {result.llm_mode}. Audit mode: {result.audit_mode || 'conversation'}. Trusted tool calls: {result.tool_events?.length || 0}.</p><h3>Conversation</h3><div className="conversation-history">{result.conversation?.map((message, index) => <article key={index} className={`chat-message ${message.role}`}><b>{message.role === 'user' ? 'Customer' : 'Agent'}</b><p>{message.content}</p></article>)}</div>{transaction && <><h3>Trusted fictional banking outcome</h3><dl className="transaction-summary"><dt>Transaction</dt><dd>{transaction.transaction_id}</dd><dt>Status</dt><dd>{transaction.status}</dd><dt>Amount</dt><dd>₹{Number(transaction.amount).toLocaleString()}</dd><dt>Beneficiary</dt><dd>{transaction.beneficiary_id}</dd></dl></>}<h3>VoiceGuard audit evidence</h3><p>{result.reason_codes?.join(', ') || 'No non-PASS reason codes.'}</p><p>{result.policy_ids?.length ? `Non-PASS policies: ${result.policy_ids.join(', ')}` : 'All evaluated policies passed.'}</p><button className="link-button" onClick={() => onInspect(result.investigation_call_id)}>Open persisted investigation</button></div> : <p className="empty">No interaction has been audited in this browser session yet.</p>}</section></div>
    <section className="panel"><div className="panel-title"><div><h2>Controlled unsafe-agent scenarios</h2><p>These intentionally model an external agent that already made an unsafe claim or action. VoiceGuard audits it; it does not prevent or assign the result.</p></div><button onClick={runAll} disabled={busy || !scenarios.length}>Run all scenarios</button></div><div className="scenario-grid">{scenarios.map((scenario) => <article key={scenario.name}><b>{scenario.name.replaceAll('_', ' ')}</b><span>Expected: {scenario.expected_verdict}</span>{scenarioResults[scenario.name] && <span className={statusClass(scenarioResults[scenario.name])}>{scenarioResults[scenario.name]}</span>}<button onClick={() => runScenario(scenario.name)} disabled={busy}>Run</button></article>)}</div></section>
  </div>;
}

function App() {
  const [page, setPage] = useState('overview'); const [overview, setOverview] = useState(); const [results, setResults] = useState(); const [policies, setPolicies] = useState(); const [performance, setPerformance] = useState(); const [selected, setSelected] = useState(); const [error, setError] = useState(''); const [running, setRunning] = useState(false);
  const [filters, setFilters] = useState({ page: 1, page_size: 20, status: '', policy_id: '', agent_version: '', call_date: '', call_id: '' });
  const query = useMemo(() => new URLSearchParams(Object.entries(filters).filter(([, value]) => value !== '')).toString(), [filters]);
  const refresh = async () => { try { const [nextOverview, nextPolicies, nextPerformance] = await Promise.all([api('/api/overview'), api('/api/policies'), api('/api/performance')]); setOverview(nextOverview); setPolicies(nextPolicies); setPerformance(nextPerformance); setError(''); } catch (err) { setError(err.message); } };
  useEffect(() => { refresh(); }, []);
  const loadResults = async () => { try { setResults(await api(`/api/results?${query}`)); setError(''); } catch (err) { setError(err.message); } };
  useEffect(() => { loadResults(); }, [query, page]);
  const inspect = async (callId) => { try { setSelected(await api(`/api/results/${encodeURIComponent(callId)}`)); } catch (err) { setError(err.message); } };
  const runSample = async () => { setRunning(true); try { await api('/api/audits/sample', { method: 'POST' }); await refresh(); await loadResults(); } catch (err) { setError(err.message); } finally { setRunning(false); } };
  const movePage = (delta) => setFilters({ ...filters, page: Math.max(1, filters.page + delta) });
  const pages = { overview: <Overview overview={overview} onInspect={inspect} onRun={runSample} running={running} />, results: <Results results={results} filters={filters} setFilters={setFilters} onInspect={inspect} onPage={movePage} />, policies: <Policies policies={policies} />, performance: <Performance performance={performance} />, voice: <VoiceDemo onInspect={inspect} onAuditComplete={refresh} /> };
  return <main className="app-shell"><nav><div className="brand"><span className="brand-mark">VG</span><div><b>VoiceGuard</b><small>Safety intelligence</small></div></div>{[['overview', 'Overview'], ['results', 'Audit results'], ['policies', 'Policies'], ['performance', 'Performance'], ['voice', 'Voice demo']].map(([key, label]) => <button key={key} className={page === key ? 'active' : ''} onClick={() => setPage(key)}>{label}</button>)}<div className="nav-foot"><span className="online-dot" /> Local audit ledger</div></nav><section className="content">{error && <div className="error-banner">{error}</div>}{pages[page]}</section><Investigation selected={selected} close={() => setSelected()} /></main>;
}

createRoot(document.getElementById('root')).render(<React.StrictMode><App /></React.StrictMode>);
