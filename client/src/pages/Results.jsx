import React, { useEffect, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  ExternalLink,
  Eye,
  FileText,
  Trash2,
  Upload,
  X,
  XCircle,
} from 'lucide-react';
import SpeedometerGauge from '../components/gauges/SpeedometerGauge';
import { deleteScan, getPdfReportUrl, getScanResults } from '../services/api';
import { AUTHENTICITY_ZONES } from '../utils/formatters';

const CATEGORY_WEIGHTS = {
  company_registration: 15,
  website_domain: 20,
  company_background: 10,
  job_verification: 10,
  salary_consistency: 10,
  document_forensics: 10,
  fraud_indicators: 10,
  email_authenticity: 15,
};

const RELIABILITY_MULTIPLIER = {
  High: 1.0,
  Medium: 0.95,
  Low: 0.8,
};

const SEVERITY_WEIGHT_MULTIPLIER = {
  Critical: 2.0,
  High: 1.5,
  Medium: 1.0,
  Low: 0.6,
};

const SEVERITY_DEDUCTION_PERCENT = {
  Critical: 15.0,
  High: 12.0,
  Medium: 10.0,
  Low: 5.0,
};

function toShortTitle(rawTitle = '') {
  const cleaned = String(rawTitle)
    .replace(/\s*—\s*ANOMALY DETECTED/i, '')
    .replace(/^CHECKING\s+/i, '')
    .replace(/^INSPECTING\s+/i, '')
    .replace(/^SCANNING\s+/i, '')
    .replace(/^IDENTIFYING\s+/i, '')
    .trim();
  if (!cleaned) return 'Verification Check';
  return cleaned
    .toLowerCase()
    .replace(/\b\w/g, (ch) => ch.toUpperCase())
    .replace(/\b(Pdf|Url|Urls|Dns|Gst|Cin|Hr|Mca|Otp|Upi)\b/gi, (m) => m.toUpperCase());
}

function shortSentence(text = '', fallback = '') {
  const clean = String(text || '').replace(/\s+/g, ' ').trim();
  if (!clean) return fallback;
  const parts = clean.split(/(?<=[.!?])\s+/).filter(Boolean);
  return parts[0] || clean;
}

function distributePercentages(weights, totalTarget) {
  if (!weights.length) return [];
  const totalWeight = weights.reduce((acc, w) => acc + w, 0);
  if (totalWeight <= 0 || totalTarget <= 0) {
    return weights.map(() => 0);
  }
  const rounded = weights.map((w) => Math.round(((w / totalWeight) * totalTarget) * 10) / 10);
  const sum = Math.round(rounded.reduce((acc, v) => acc + v, 0) * 10) / 10;
  const diff = Math.round((totalTarget - sum) * 10) / 10;
  if (diff !== 0) {
    let maxIdx = 0;
    for (let i = 1; i < weights.length; i += 1) {
      if (weights[i] > weights[maxIdx]) maxIdx = i;
    }
    rounded[maxIdx] = Math.max(0, Math.round((rounded[maxIdx] + diff) * 10) / 10);
  }
  return rounded;
}

export default function Results() {
  const { scanId } = useParams();
  const navigate = useNavigate();

  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [deleting, setDeleting] = useState(false);
  const [showReportModal, setShowReportModal] = useState(false);

  useEffect(() => {
    if (!showReportModal) return undefined;
    const onKeyDown = (e) => {
      if (e.key === 'Escape') setShowReportModal(false);
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [showReportModal]);

  useEffect(() => {
    let mounted = true;
    setLoading(true);
    getScanResults(scanId)
      .then((res) => {
        if (mounted) {
          setData(res);
          setLoading(false);
        }
      })
      .catch((err) => {
        if (mounted) {
          setError(err.response?.data?.detail || 'Could not load verification results.');
          setLoading(false);
        }
      });
    return () => {
      mounted = false;
    };
  }, [scanId]);

  if (loading) {
    return (
      <div className="app-container py-16 text-center">
        <p className="text-sm font-mono text-slate-300">Loading verification result...</p>
      </div>
    );
  }

  if (error || !data) {
    return (
      <div className="app-container py-16">
        <div className="max-w-xl mx-auto cyber-panel p-6 text-center space-y-4">
          <AlertTriangle className="w-8 h-8 text-amber-400 mx-auto" />
          <p className="text-sm text-slate-200">{error || 'Report unavailable.'}</p>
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

  const { summary, findings, verification_steps: verificationSteps = [], extracted_details: extractedDetails = {} } = data;
  const authenticityScore = Math.max(0, Math.min(100, Number(summary?.authenticity_score ?? 0)));
  const trustedItems = findings?.trusted || [];
  const suspiciousItems = findings?.suspicious || [];
  const unverifiedItems = findings?.unverified || [];

  // Compute Verified Points total directly from verified checks (never artificially inflated by suspicious points)
  const trustedWeights = trustedItems.map((item) => {
    const catWeight = CATEGORY_WEIGHTS[item.category] ?? 10;
    const mult = RELIABILITY_MULTIPLIER[item.evidence_reliability] ?? 0.95;
    return catWeight * mult;
  });
  const trustedWeightSum = trustedWeights.reduce((acc, w) => acc + w, 0);
  const suspiciousWeightSum = suspiciousItems.reduce(
    (acc, item) =>
      acc + (CATEGORY_WEIGHTS[item.category] ?? 10) * (SEVERITY_WEIGHT_MULTIPLIER[item.severity] ?? 1.0),
    0
  );
  const evaluatedWeight = trustedWeightSum + suspiciousWeightSum;

  const isNotOfferLetter =
    summary?.is_offer_letter === false ||
    summary?.authenticity_classification === 'Not an Offer Letter';

  const hasBackendTrustedPct =
    trustedItems.length > 0 && trustedItems.every((i) => typeof i.score_percentage === 'number');
  const hasBackendSuspiciousPct =
    suspiciousItems.length > 0 && suspiciousItems.every((i) => typeof i.score_percentage === 'number');
  const hasBackendBreakdown =
    Array.isArray(summary?.category_breakdown) && summary.category_breakdown.length > 0;

  const totalVerifiedPoints =
    isNotOfferLetter || trustedItems.length === 0
      ? 0
      : hasBackendTrustedPct || hasBackendBreakdown || suspiciousItems.length === 0
      ? authenticityScore
      : Math.min(
          100,
          Math.round(
            (trustedWeightSum / Math.max(evaluatedWeight, 1)) *
              100 *
              (0.75 + 0.25 * Math.min(evaluatedWeight / 100, 1)) *
              10
          ) / 10
        );

  const overallScore = isNotOfferLetter ? 0 : totalVerifiedPoints;
  const isGenuineOffer = !isNotOfferLetter && overallScore > 65;

  // Distribute Verified total across Verified Points (prefer backend per-point percentages when present)
  const fallbackTrustedContribs = distributePercentages(trustedWeights, totalVerifiedPoints);
  const trustedContributions = hasBackendTrustedPct
    ? trustedItems.map((item) => Number(item.score_percentage))
    : fallbackTrustedContribs;

  // Build displayed Suspicious Points list (include failed/unverified checks when verdict is Fake so reasons & percentages always show)
  const failedStepItems = verificationSteps
    .filter((s) => s.status === 'Failed')
    .map((s, idx) => ({
      id: `failed-${s.check_id || idx}`,
      title: s.check_name || 'Verification Failed',
      category: s.category,
      severity: 'Medium',
      why_suspicious: s.explanation || s.error_message || 'Check could not be verified.',
    }));

  const unverifiedFallbackItems = unverifiedItems.slice(0, 4).map((u, idx) => ({
    id: u.id || `unv-${idx}`,
    title: u.title || 'Unverified Check',
    category: u.category,
    severity: 'Low',
    why_suspicious: u.explanation || 'Could not be verified against external sources.',
  }));

  const displaySuspiciousItems =
    suspiciousItems.length > 0
      ? suspiciousItems
      : !isGenuineOffer
      ? failedStepItems.length > 0
        ? failedStepItems
        : unverifiedFallbackItems.length > 0
        ? unverifiedFallbackItems
        : [
            {
              id: 'below-threshold',
              title: 'Insufficient Verification Evidence',
              severity: 'Medium',
              why_suspicious: `Only ${overallScore.toFixed(1)}% could be verified, which is below the 65% genuine threshold.`,
            },
          ]
      : [];

  // Combined Verified% + Suspicious% = 100% whenever suspicious points are displayed
  const totalSuspiciousShare =
    displaySuspiciousItems.length > 0
      ? Math.max(0, Math.round((100 - totalVerifiedPoints) * 10) / 10)
      : 0;
  const suspiciousWeights = displaySuspiciousItems.map(
    (item) => SEVERITY_DEDUCTION_PERCENT[item.severity] ?? 10.0
  );
  const fallbackSuspiciousDeductions = distributePercentages(suspiciousWeights, totalSuspiciousShare);
  const suspiciousDeductions =
    hasBackendSuspiciousPct && displaySuspiciousItems === suspiciousItems
      ? displaySuspiciousItems.map((item) => Number(item.score_percentage))
      : fallbackSuspiciousDeductions;

  const handleDelete = async () => {
    setDeleting(true);
    try {
      await deleteScan(scanId);
      navigate('/');
    } catch {
      setDeleting(false);
    }
  };

  return (
    <div className="app-container py-8 space-y-6">
      {/* Top Bar */}
      <div className="cyber-panel px-6 py-4 flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div className="flex items-center gap-2.5 min-w-0">
          <FileText className="w-5 h-5 text-cyanaccent-400 shrink-0" />
          <h1 className="text-lg sm:text-xl font-semibold text-white truncate">
            {summary.document_name}
          </h1>
        </div>

        <div className="flex flex-wrap items-center gap-2 shrink-0">
          <button
            type="button"
            onClick={() => setShowReportModal(true)}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md text-xs font-semibold bg-cyanaccent-500/15 hover:bg-cyanaccent-500/25 text-cyanaccent-300 border border-cyanaccent-500/40 transition-colors"
          >
            <Eye className="w-3.5 h-3.5" />
            View Report
          </button>
          <a
            href={getPdfReportUrl(scanId)}
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md text-xs font-semibold bg-electric-600 hover:bg-electric-500 text-white transition-colors"
          >
            <Download className="w-3.5 h-3.5" />
            Download PDF Report
          </a>
          <Link
            to="/"
            className="inline-flex items-center gap-1.5 px-3.5 py-2 rounded-md text-xs font-semibold bg-navy-800 hover:bg-navy-700 text-slate-100 border border-slateborder transition-colors"
          >
            <Upload className="w-3.5 h-3.5" />
            Upload Another
          </Link>
          <button
            type="button"
            onClick={handleDelete}
            disabled={deleting}
            className="inline-flex items-center gap-1.5 px-3 py-2 rounded-md text-xs font-medium bg-navy-950 hover:bg-red-500/10 text-slate-300 hover:text-red-400 border border-slateborder transition-colors"
          >
            <Trash2 className="w-3.5 h-3.5" />
            {deleting ? 'Deleting...' : 'Delete'}
          </button>
        </div>
      </div>

      {/* Single Speedometer Section (Left: Fake/Genuine/Not Offer + Percentage, Right: Speedometer with Percentage) */}
      <SpeedometerGauge
        title="Overall Score (Out of 100%)"
        subtitle={
          isNotOfferLetter
            ? summary?.document_type_note || 'This document is not an employment offer letter.'
            : `Verified Points Total: ${totalVerifiedPoints.toFixed(1)}% / 100%`
        }
        verdictLabel={
          isNotOfferLetter
            ? 'This Is Not an Offer Letter'
            : isGenuineOffer
            ? 'Genuine Offer Letter'
            : 'Fake Offer Letter'
        }
        isGenuine={isGenuineOffer}
        score={overallScore}
        classification={isNotOfferLetter ? 'Not an Offer Letter' : undefined}
        zones={AUTHENTICITY_ZONES}
      />

      {/* Below: Simple Verified Points & Suspicious Points showing contribution out of 100% */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {/* Verified Points */}
        <section className="cyber-panel p-6 space-y-3">
          <div className="flex items-center justify-between border-b border-slateborder/70 pb-3">
            <div className="flex items-center gap-2 text-emerald-400">
              <CheckCircle2 className="w-5 h-5 shrink-0" />
              <h3 className="text-base font-semibold text-white">Verified Points</h3>
            </div>
            <span className="cyber-badge-trusted score-value">
              {trustedItems.length} · +{totalVerifiedPoints.toFixed(1)}% / 100%
            </span>
          </div>

          {trustedItems.length === 0 ? (
            <p className="text-sm text-slate-400">
              No verified external signals were confirmed for this document.
            </p>
          ) : (
            <ul className="space-y-2.5">
              {trustedItems.map((item, idx) => {
                const contrib = trustedContributions[idx] ?? 0;
                return (
                  <li
                    key={item.id || idx}
                    className="cyber-card p-3.5 border-emerald-500/20 flex items-start gap-2.5"
                  >
                    <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 mt-2 shrink-0" />
                    <div className="text-sm w-full">
                      <div className="flex items-center justify-between gap-2">
                        <p className="font-semibold text-white">{toShortTitle(item.title)}</p>
                        <span className="score-value text-xs font-medium px-2 py-0.5 rounded bg-emerald-500/10 text-emerald-300 border border-emerald-500/30 shrink-0">
                          +{contrib.toFixed(1)}%
                        </span>
                      </div>
                      <p className="text-slate-300 mt-0.5 leading-snug">
                        {item.verified_external_information || shortSentence(item.explanation)}
                      </p>
                    </div>
                  </li>
                );
              })}
            </ul>
          )}
        </section>

        {/* Suspicious Points */}
        <section className="cyber-panel p-6 space-y-3">
          <div className="flex items-center justify-between border-b border-slateborder/70 pb-3">
            <div className="flex items-center gap-2 text-red-400">
              <XCircle className="w-5 h-5 shrink-0" />
              <h3 className="text-base font-semibold text-white">Suspicious Points</h3>
            </div>
            <span className="cyber-badge-suspicious score-value">
              {displaySuspiciousItems.length > 0
                ? `${displaySuspiciousItems.length} · -${totalSuspiciousShare.toFixed(1)}% / 100%`
                : '0 · 0.0%'}
            </span>
          </div>

          {displaySuspiciousItems.length > 0 ? (
            <ul className="space-y-2.5">
              {displaySuspiciousItems.map((item, idx) => {
                const deduction = suspiciousDeductions[idx] ?? 0;
                return (
                  <li
                    key={item.id || idx}
                    className="cyber-card p-3.5 border-red-500/25 flex items-start gap-2.5"
                  >
                    <span className="w-1.5 h-1.5 rounded-full bg-red-400 mt-2 shrink-0" />
                    <div className="text-sm w-full">
                      <div className="flex items-center justify-between gap-2">
                        <p className="font-semibold text-white">{toShortTitle(item.title)}</p>
                        <span className="score-value text-xs font-medium px-2 py-0.5 rounded bg-red-500/10 text-red-300 border border-red-500/30 shrink-0">
                          {item.severity ? `${item.severity} · -${deduction.toFixed(1)}%` : `-${deduction.toFixed(1)}%`}
                        </span>
                      </div>
                      <p className="text-slate-300 mt-0.5 leading-snug">
                        {shortSentence(item.why_suspicious, item.actual_extracted_value)}
                      </p>
                    </div>
                  </li>
                );
              })}
            </ul>
          ) : (
            <p className="text-sm text-slate-400">
              No suspicious indicators or fraud patterns were detected.
            </p>
          )}
        </section>
      </div>

      {/* Extracted Details & Converted Document Text */}
      {(extractedDetails?.raw_text_excerpt ||
        extractedDetails?.company_legal_name ||
        extractedDetails?.job_designation) && (
        <section className="cyber-panel p-6 space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2 border-b border-slateborder/70 pb-3">
            <h3 className="text-base font-semibold text-white">
              Extracted Details &amp; Converted Text
            </h3>
            <span className="text-xs font-mono text-slate-400">
              Method: {extractedDetails.extraction_method || 'extracted'} ·{' '}
              {extractedDetails.raw_text_length || extractedDetails.raw_text_excerpt?.length || 0} chars
            </span>
          </div>

          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 text-xs">
            <div className="cyber-card p-3">
              <p className="text-slate-400">Company</p>
              <p className="text-slate-100 font-medium mt-0.5 truncate">
                {extractedDetails.company_legal_name || extractedDetails.company_trade_name || 'Not found'}
              </p>
            </div>
            <div className="cyber-card p-3">
              <p className="text-slate-400">Role / Designation</p>
              <p className="text-slate-100 font-medium mt-0.5 truncate">
                {extractedDetails.job_designation || 'Not found'}
              </p>
            </div>
            <div className="cyber-card p-3">
              <p className="text-slate-400">Package / Salary</p>
              <p className="text-slate-100 font-medium mt-0.5 truncate">
                {extractedDetails.annual_package ||
                  extractedDetails.monthly_salary ||
                  extractedDetails.stipend ||
                  'Not found'}
              </p>
            </div>
            <div className="cyber-card p-3">
              <p className="text-slate-400">HR Mail / Website</p>
              <p className="text-slate-100 font-medium mt-0.5 truncate">
                {extractedDetails.hr_email || extractedDetails.official_website || 'Not found'}
              </p>
            </div>
          </div>

          {extractedDetails.raw_text_excerpt && (
            <div>
              <p className="text-xs font-semibold uppercase tracking-wider text-cyanaccent-400 mb-2">
                Converted Offer Letter Text
              </p>
              <pre className="rounded-md border border-slateborder bg-navy-950 p-3.5 text-xs font-mono text-slate-200 whitespace-pre-wrap break-words max-h-72 overflow-y-auto leading-relaxed">
                {extractedDetails.raw_text_excerpt}
              </pre>
            </div>
          )}
        </section>
      )}

      {/* Inline PDF Report Preview Modal */}
      {showReportModal && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center bg-black/75 backdrop-blur-sm p-4"
          role="dialog"
          aria-modal="true"
          aria-label="Verification Report Preview"
          onClick={() => setShowReportModal(false)}
        >
          <div
            className="w-full max-w-5xl cyber-panel p-4 sm:p-5 space-y-3 shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slateborder/70 pb-3">
              <div className="flex items-center gap-2 min-w-0">
                <FileText className="w-4 h-4 text-cyanaccent-400 shrink-0" />
                <h2 className="text-sm sm:text-base font-semibold text-white truncate">
                  Verification Report Preview — {summary.document_name}
                </h2>
              </div>
              <div className="flex items-center gap-2 shrink-0">
                <a
                  href={getPdfReportUrl(scanId, { inline: true })}
                  target="_blank"
                  rel="noreferrer"
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded text-xs font-semibold bg-navy-800 hover:bg-navy-700 text-slate-100 border border-slateborder transition-colors"
                >
                  <ExternalLink className="w-3.5 h-3.5" />
                  Open in New Tab
                </a>
                <a
                  href={getPdfReportUrl(scanId)}
                  download
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded text-xs font-semibold bg-electric-600 hover:bg-electric-500 text-white transition-colors"
                >
                  <Download className="w-3.5 h-3.5" />
                  Download PDF
                </a>
                <button
                  type="button"
                  onClick={() => setShowReportModal(false)}
                  aria-label="Close report preview"
                  className="inline-flex items-center gap-1 px-2.5 py-1.5 rounded text-xs font-medium bg-navy-950 hover:bg-navy-800 text-slate-300 hover:text-white border border-slateborder transition-colors"
                >
                  <X className="w-3.5 h-3.5" />
                  Close
                </button>
              </div>
            </div>

            <iframe
              title="Verification Report Preview"
              src={getPdfReportUrl(scanId, { inline: true })}
              className="w-full h-[76vh] rounded border border-slateborder bg-white"
            />
          </div>
        </div>
      )}
    </div>
  );
}
