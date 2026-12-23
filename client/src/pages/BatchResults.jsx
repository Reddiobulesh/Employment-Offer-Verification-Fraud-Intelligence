import React, { useEffect, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  AlertTriangle,
  Award,
  CheckCircle2,
  ExternalLink,
  Eye,
  FileWarning,
  Layers,
  Loader2,
  ShieldAlert,
  ShieldCheck,
  Upload,
  XCircle,
} from 'lucide-react';
import { getBatchComparison, getPdfReportUrl } from '../services/api';

function VerdictBadge({ verdict, status }) {
  if (status === 'failed') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-medium bg-red-500/10 text-red-300 border border-red-500/30">
        <XCircle className="w-3.5 h-3.5" /> Failed
      </span>
    );
  }
  if (status === 'queued' || status === 'running' || status === 'uploaded') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-medium bg-electric-500/10 text-electric-300 border border-electric-500/30">
        <Loader2 className="w-3.5 h-3.5 animate-spin" /> Processing
      </span>
    );
  }
  if (verdict === 'Genuine Offer Letter') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-medium bg-emerald-500/10 text-emerald-300 border border-emerald-500/30">
        <ShieldCheck className="w-3.5 h-3.5" /> Genuine
      </span>
    );
  }
  if (verdict === 'Not an Offer Letter') {
    return (
      <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-medium bg-amber-500/10 text-amber-300 border border-amber-500/30">
        <FileWarning className="w-3.5 h-3.5" /> Not an Offer
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded text-xs font-medium bg-red-500/10 text-red-300 border border-red-500/30">
      <ShieldAlert className="w-3.5 h-3.5" /> Fake / Risky
    </span>
  );
}

export default function BatchResults() {
  const { batchId } = useParams();
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let active = true;
    let pollTimer = null;

    const loadStatus = async () => {
      try {
        const res = await getBatchComparison(batchId);
        if (!active) return;
        setData(res);
        setLoading(false);
        if (res.status === 'completed' && pollTimer) {
          window.clearInterval(pollTimer);
          pollTimer = null;
        }
      } catch (err) {
        if (!active) return;
        setError(err.response?.data?.detail || 'Could not load batch comparison report.');
        setLoading(false);
      }
    };

    loadStatus();
    pollTimer = window.setInterval(loadStatus, 3000);

    return () => {
      active = false;
      if (pollTimer) window.clearInterval(pollTimer);
    };
  }, [batchId]);

  if (loading) {
    return (
      <div className="app-container py-16 text-center space-y-3">
        <Loader2 className="w-8 h-8 text-electric-400 animate-spin mx-auto" />
        <p className="text-sm font-mono text-slate-300">Loading batch verification status...</p>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="app-container py-16">
        <div className="max-w-xl mx-auto cyber-panel p-6 text-center space-y-4">
          <AlertTriangle className="w-8 h-8 text-amber-400 mx-auto" />
          <p className="text-sm text-slate-200">{error || 'Batch comparison unavailable.'}</p>
          <Link
            to="/"
            className="inline-flex items-center gap-2 px-4 py-2 rounded bg-electric-600 text-white text-xs font-semibold"
          >
            Return to Upload
          </Link>
        </div>
      </div>
    );
  }

  const docs = data.documents || [];
  const rec = data.recommendation || {};
  const isRunning = data.status !== 'completed';

  return (
    <div className="app-container py-8 space-y-6">
      {/* Top Bar */}
      <div className="cyber-panel px-6 py-4 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="flex items-center gap-3 min-w-0">
          <Layers className="w-5 h-5 text-cyanaccent-400 shrink-0" />
          <div className="min-w-0">
            <h1 className="text-lg sm:text-xl font-semibold text-white truncate">
              Multi-Offer Verification &amp; Comparison Report
            </h1>
            <p className="text-xs font-mono text-slate-400">Batch ID: {data.batch_id}</p>
          </div>
        </div>

        <Link
          to="/"
          className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md text-xs font-semibold bg-electric-600 hover:bg-electric-500 text-white transition-colors shrink-0"
        >
          <Upload className="w-3.5 h-3.5" />
          Upload Another Batch
        </Link>
      </div>

      {/* Live Batch Progress Bar while processing */}
      {isRunning && (
        <section className="cyber-panel p-6 space-y-4">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <Loader2 className="w-5 h-5 text-electric-400 animate-spin" />
              <h2 className="text-base font-semibold text-white">
                Analyzing {data.total_documents} Uploaded Offer Letters...
              </h2>
            </div>
            <span className="score-value text-sm font-semibold text-cyanaccent-400">
              {Number(data.overall_progress || 0).toFixed(1)}%
            </span>
          </div>
          <div className="h-2.5 bg-navy-950 rounded-full overflow-hidden border border-slateborder">
            <div
              className="h-full bg-electric-500 transition-all duration-300"
              style={{ width: `${Math.min(100, Number(data.overall_progress || 0))}%` }}
            />
          </div>
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
            {docs.map((d, i) => (
              <div key={d.scan_id || i} className="cyber-card p-3 flex items-center justify-between gap-2">
                <div className="min-w-0">
                  <p className="text-xs font-medium text-white truncate">{d.filename}</p>
                  <p className="text-[11px] font-mono text-slate-400 truncate">
                    {d.current_activity || d.error || d.verdict || d.status}
                  </p>
                </div>
                <VerdictBadge verdict={d.verdict} status={d.status} />
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Batch Summary KPI Cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <div className="cyber-panel p-4">
          <p className="text-xs text-slate-400">Total Uploaded</p>
          <p className="score-value text-2xl font-semibold text-white mt-1">
            {data.total_documents}
          </p>
        </div>
        <div className="cyber-panel p-4">
          <p className="text-xs text-slate-400">Successfully Analysed</p>
          <p className="score-value text-2xl font-semibold text-emerald-400 mt-1">
            {data.successfully_analysed}
          </p>
        </div>
        <div className="cyber-panel p-4">
          <p className="text-xs text-slate-400">Failed Documents</p>
          <p className="score-value text-2xl font-semibold text-red-400 mt-1">
            {data.failed_documents}
          </p>
        </div>
        <div className="cyber-panel p-4">
          <p className="text-xs text-slate-400">Genuine Offers (&gt;65%)</p>
          <p className="score-value text-2xl font-semibold text-cyanaccent-400 mt-1">
            {data.genuine_offers_count}
          </p>
        </div>
      </div>

      {/* Best Offer Recommendation Section */}
      {!isRunning && (
        <section
          className={`cyber-panel p-6 space-y-4 ${
            rec.has_recommendation
              ? 'border-emerald-500/40 bg-emerald-500/5'
              : 'border-amber-500/40 bg-amber-500/5'
          }`}
        >
          <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 border-b border-slateborder/70 pb-3">
            <div className="flex items-center gap-2.5">
              {rec.has_recommendation ? (
                <Award className="w-6 h-6 text-emerald-400 shrink-0" />
              ) : (
                <AlertTriangle className="w-6 h-6 text-amber-400 shrink-0" />
              )}
              <div>
                <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Best Offer Recommendation
                </p>
                <h2 className="text-lg font-semibold text-white">{rec.headline}</h2>
              </div>
            </div>

            {rec.has_recommendation && rec.recommended_scan_id && (
              <Link
                to={`/results/${rec.recommended_scan_id}`}
                className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md text-xs font-semibold bg-emerald-600 hover:bg-emerald-500 text-white transition-colors shrink-0"
              >
                View Recommended Report
                <ExternalLink className="w-3.5 h-3.5" />
              </Link>
            )}
          </div>

          {rec.reasons?.length > 0 && (
            <div className="space-y-1.5">
              <p className="text-xs font-semibold uppercase tracking-wider text-slate-300">
                Why
              </p>
              <ul className="space-y-1 text-sm text-slate-200 list-disc list-inside">
                {rec.reasons.map((r, idx) => (
                  <li key={idx}>{r}</li>
                ))}
              </ul>
            </div>
          )}

          {(rec.strengths?.length > 0 || rec.remaining_concerns?.length > 0) && (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-1">
              {rec.strengths?.length > 0 && (
                <div className="cyber-card p-4 space-y-2 border-emerald-500/20">
                  <p className="text-xs font-semibold uppercase tracking-wider text-emerald-400">
                    Key Strengths
                  </p>
                  <ul className="space-y-1.5 text-xs text-slate-200">
                    {rec.strengths.map((s, idx) => (
                      <li key={idx} className="flex items-start gap-2">
                        <CheckCircle2 className="w-3.5 h-3.5 text-emerald-400 shrink-0 mt-0.5" />
                        <span>{s}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}

              {rec.remaining_concerns?.length > 0 && (
                <div className="cyber-card p-4 space-y-2 border-amber-500/20">
                  <p className="text-xs font-semibold uppercase tracking-wider text-amber-400">
                    Remaining Concerns &amp; Checks
                  </p>
                  <ul className="space-y-1.5 text-xs text-slate-200">
                    {rec.remaining_concerns.map((c, idx) => (
                      <li key={idx} className="flex items-start gap-2">
                        <AlertTriangle className="w-3.5 h-3.5 text-amber-400 shrink-0 mt-0.5" />
                        <span>{c}</span>
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          )}
        </section>
      )}

      {/* Individual Percentage Score & Factor Cards */}
      {!isRunning && (
        <section className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-base font-semibold text-white">
              Individual Authenticity Scores &amp; Verification Factors
            </h2>
            <p className="text-xs text-slate-400">
              Scores reflect verification evidence confidence (0–100%), distinct from salary/offer quality.
            </p>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
            {docs.map((doc, idx) => {
              const isRecommended = rec.has_recommendation && rec.recommended_scan_id === doc.scan_id;
              return (
                <div
                  key={doc.scan_id || idx}
                  className={`cyber-panel p-5 flex flex-col justify-between space-y-4 ${
                    isRecommended ? 'border-emerald-500/50' : ''
                  }`}
                >
                  <div className="space-y-3">
                    <div className="flex items-start justify-between gap-2">
                      <div className="min-w-0">
                        <p className="text-sm font-semibold text-white truncate" title={doc.filename}>
                          {doc.filename}
                        </p>
                        <p className="text-xs text-slate-400 truncate mt-0.5">
                          {doc.company_name || (doc.status === 'failed' ? 'Processing failed' : 'Company not extracted')}
                        </p>
                      </div>
                      <VerdictBadge verdict={doc.verdict} status={doc.status} />
                    </div>

                    {doc.status === 'completed' ? (
                      <>
                        <div className="grid grid-cols-2 gap-2">
                          <div className="cyber-card p-2.5">
                            <p className="text-[11px] text-slate-400">Authenticity Score</p>
                            <p
                              className={`score-value text-xl font-semibold ${
                                doc.authenticity_score > 65 ? 'text-emerald-400' : 'text-red-400'
                              }`}
                            >
                              {Number(doc.authenticity_score || 0).toFixed(1)}%
                            </p>
                          </div>
                          <div className="cyber-card p-2.5">
                            <p className="text-[11px] text-slate-400">Offer Quality</p>
                            <p className="score-value text-xl font-semibold text-cyanaccent-400">
                              {Number(doc.offer_quality_score || 0).toFixed(0)}/100
                            </p>
                          </div>
                        </div>

                        <div className="text-xs space-y-1 text-slate-300">
                          <p>
                            <span className="text-slate-400">Role:</span>{' '}
                            {doc.job_role || 'Not found'}
                          </p>
                          <p>
                            <span className="text-slate-400">Package:</span>{' '}
                            {doc.salary_package || 'Not found'}
                          </p>
                          <p>
                            <span className="text-slate-400">Risk:</span>{' '}
                            {doc.fraud_risk_classification} ({Number(doc.fraud_risk_score || 0).toFixed(0)}%)
                          </p>
                        </div>

                        {doc.score_factors?.length > 0 && (
                          <ul className="space-y-1 text-xs text-slate-300 border-t border-slateborder/60 pt-2.5">
                            {doc.score_factors.map((f, fIdx) => (
                              <li key={fIdx} className="leading-snug">
                                • {f}
                              </li>
                            ))}
                          </ul>
                        )}
                      </>
                    ) : (
                      <div className="p-3 rounded bg-red-500/10 border border-red-500/30 text-xs text-red-300">
                        {doc.error || 'Document analysis failed.'}
                      </div>
                    )}
                  </div>

                  {doc.scan_id && doc.status === 'completed' && (
                    <div className="flex flex-wrap gap-2">
                      <Link
                        to={`/results/${doc.scan_id}`}
                        className="flex-1 py-2 px-3 rounded text-xs font-semibold text-center bg-navy-800 hover:bg-navy-700 text-slate-100 border border-slateborder transition-colors inline-flex items-center justify-center gap-1.5"
                      >
                        View Detailed Analysis
                        <ExternalLink className="w-3.5 h-3.5" />
                      </Link>
                      <a
                        href={getPdfReportUrl(doc.scan_id, { inline: true })}
                        target="_blank"
                        rel="noreferrer"
                        className="py-2 px-3 rounded text-xs font-semibold text-center bg-cyanaccent-500/15 hover:bg-cyanaccent-500/25 text-cyanaccent-300 border border-cyanaccent-500/40 transition-colors inline-flex items-center justify-center gap-1.5"
                      >
                        <Eye className="w-3.5 h-3.5" />
                        View Report
                      </a>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* Side-by-Side Comparison Table */}
      {!isRunning && docs.length > 0 && (
        <section className="cyber-panel p-6 space-y-4">
          <h2 className="text-base font-semibold text-white">
            Side-by-Side Offer Comparison Table
          </h2>
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs border-collapse min-w-[920px]">
              <thead>
                <tr className="border-b border-slateborder text-slate-400 uppercase tracking-wider">
                  <th className="py-2.5 pr-3">Document</th>
                  <th className="py-2.5 px-3">Authenticity</th>
                  <th className="py-2.5 px-3">Offer Quality</th>
                  <th className="py-2.5 px-3">Risk Level</th>
                  <th className="py-2.5 px-3">Company</th>
                  <th className="py-2.5 px-3">Job Role</th>
                  <th className="py-2.5 px-3">Salary / Package</th>
                  <th className="py-2.5 px-3">Joining Date</th>
                  <th className="py-2.5 px-3">Missing / Suspicious</th>
                  <th className="py-2.5 pl-3 text-right">Details</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slateborder/60 text-slate-200">
                {docs.map((doc, idx) => (
                  <tr key={doc.scan_id || idx} className="hover:bg-navy-900/40">
                    <td className="py-3 pr-3 font-medium text-white max-w-[180px] truncate" title={doc.filename}>
                      {doc.filename}
                    </td>
                    <td className="py-3 px-3 score-value whitespace-nowrap">
                      {doc.status === 'completed' ? (
                        <span className={doc.authenticity_score > 65 ? 'text-emerald-400 font-semibold' : 'text-red-400 font-semibold'}>
                          {Number(doc.authenticity_score).toFixed(1)}%
                        </span>
                      ) : (
                        '—'
                      )}
                    </td>
                    <td className="py-3 px-3 score-value whitespace-nowrap text-cyanaccent-400">
                      {doc.status === 'completed' ? `${Number(doc.offer_quality_score || 0).toFixed(0)}/100` : '—'}
                    </td>
                    <td className="py-3 px-3 whitespace-nowrap">
                      {doc.status === 'completed' ? doc.fraud_risk_classification : 'Failed'}
                    </td>
                    <td className="py-3 px-3 max-w-[150px] truncate">{doc.company_name || '—'}</td>
                    <td className="py-3 px-3 max-w-[130px] truncate">{doc.job_role || '—'}</td>
                    <td className="py-3 px-3 whitespace-nowrap">{doc.salary_package || '—'}</td>
                    <td className="py-3 px-3 whitespace-nowrap">{doc.joining_date || '—'}</td>
                    <td className="py-3 px-3 max-w-[220px]">
                      {doc.status === 'failed' ? (
                        <span className="text-red-300">{doc.error}</span>
                      ) : (
                        <span className="text-slate-300">
                          +{doc.positive_indicators?.length || 0} verified / -{doc.suspicious_indicators?.length || 0} suspicious
                          {doc.missing_details?.length ? ` (Missing: ${doc.missing_details.slice(0, 3).join(', ')})` : ''}
                        </span>
                      )}
                    </td>
                    <td className="py-3 pl-3 text-right whitespace-nowrap">
                      {doc.scan_id && doc.status === 'completed' ? (
                        <Link
                          to={`/results/${doc.scan_id}`}
                          className="text-electric-400 hover:text-electric-300 font-semibold inline-flex items-center gap-1"
                        >
                          Open <ExternalLink className="w-3 h-3" />
                        </Link>
                      ) : (
                        '—'
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      )}
    </div>
  );
}
