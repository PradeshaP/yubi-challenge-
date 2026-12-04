import React, { useEffect, useMemo, useState } from 'react';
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
  return <div className="page-grid"><section className="page-heading"><div><p className="eyebrow">MEASURED ARTIFACTS</p><h1>Performance and testing</h1><p>Only checked-in measured records appear here; unavailable values are not estimated.</p></div></section><div className="metric-grid"><MetricCard label="Benchmark calls" value={benchmark?.dataset_size} /><MetricCard label="Calls / second" value={benchmark?.throughput_calls_per_second?.toFixed(2)} /><MetricCard label="Peak traced bytes" value={benchmark?.peak_tracemalloc_bytes} /><MetricCard label="Tests passed" value={tests?.passed} /></div><section className="panel"><h2>Benchmark record</h2>{benchmark ? <pre className="json-block">{JSON.stringify(benchmark, null, 2)}</pre> : <p className="empty">No measured benchmark artifact is available.</p>}<h2>Test record</h2>{tests ? <pre className="json-block">{JSON.stringify(tests, null, 2)}</pre> : <p className="empty">No measured test artifact is available.</p>}</section></div>;
}

function App() {
  const [page, setPage] = useState('overview'); const [overview, setOverview] = useState(); const [results, setResults] = useState(); const [policies, setPolicies] = useState(); const [performance, setPerformance] = useState(); const [selected, setSelected] = useState(); const [error, setError] = useState(''); const [running, setRunning] = useState(false);
  const [filters, setFilters] = useState({ page: 1, page_size: 20, status: '', policy_id: '', agent_version: '', call_date: '', call_id: '' });
  const query = useMemo(() => new URLSearchParams(Object.entries(filters).filter(([, value]) => value !== '')).toString(), [filters]);
  const refresh = async () => { try { const [nextOverview, nextPolicies, nextPerformance] = await Promise.all([api('/api/overview'), api('/api/policies'), api('/api/performance')]); setOverview(nextOverview); setPolicies(nextPolicies); setPerformance(nextPerformance); setError(''); } catch (err) { setError(err.message); } };
  useEffect(() => { refresh(); }, []);
  useEffect(() => { api(`/api/results?${query}`).then(setResults).catch((err) => setError(err.message)); }, [query]);
  const inspect = async (callId) => { try { setSelected(await api(`/api/results/${encodeURIComponent(callId)}`)); } catch (err) { setError(err.message); } };
  const runSample = async () => { setRunning(true); try { await api('/api/audits/sample', { method: 'POST' }); await refresh(); setFilters({ ...filters }); } catch (err) { setError(err.message); } finally { setRunning(false); } };
  const movePage = (delta) => setFilters({ ...filters, page: Math.max(1, filters.page + delta) });
  const pages = { overview: <Overview overview={overview} onInspect={inspect} onRun={runSample} running={running} />, results: <Results results={results} filters={filters} setFilters={setFilters} onInspect={inspect} onPage={movePage} />, policies: <Policies policies={policies} />, performance: <Performance performance={performance} /> };
  return <main className="app-shell"><nav><div className="brand"><span className="brand-mark">VG</span><div><b>VoiceGuard</b><small>Safety intelligence</small></div></div>{[['overview', 'Overview'], ['results', 'Audit results'], ['policies', 'Policies'], ['performance', 'Performance']].map(([key, label]) => <button key={key} className={page === key ? 'active' : ''} onClick={() => setPage(key)}>{label}</button>)}<div className="nav-foot"><span className="online-dot" /> Local audit ledger</div></nav><section className="content">{error && <div className="error-banner">{error}</div>}{pages[page]}</section><Investigation selected={selected} close={() => setSelected()} /></main>;
}

createRoot(document.getElementById('root')).render(<React.StrictMode><App /></React.StrictMode>);
