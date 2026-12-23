import React, { useState } from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  ExternalLink,
  HelpCircle,
} from 'lucide-react';
import { formatTimestamp } from '../../utils/formatters';

const SEVERITY_BADGE = {
  Critical: 'bg-red-500/15 text-red-300 border-red-500/40',
  High: 'bg-orange-500/15 text-orange-300 border-orange-500/40',
  Medium: 'bg-amber-500/15 text-amber-300 border-amber-500/40',
  Low: 'bg-yellow-500/10 text-yellow-300 border-yellow-500/30',
};

function toReadableTitle(rawTitle = '') {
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

function firstSentence(text = '', fallback = '') {
  const clean = String(text || '').replace(/\s+/g, ' ').trim();
  if (!clean) return fallback;
  const parts = clean.split(/(?<=[.!?])\s+/).filter(Boolean);
  return parts[0] || clean;
}

function buildTrustedSummary(item) {
  const name = toReadableTitle(item.title);
  const evidence = item.verified_external_information || item.extracted_information;
  const detected = evidence
    ? `Verified ${name.toLowerCase()}: ${evidence}.`
    : `Confirmed ${name.toLowerCase()} passed our verification check.`;
  const whyMatters = firstSentence(
    item.explanation,
    'This matches expected signals from legitimate employer records.'
  );
  const nextStep =
    'No action is needed for this check, though you can keep a copy of the offer for your records.';
  return { name, detected, whyMatters, nextStep };
}

function buildSuspiciousSummary(item) {
  const name = toReadableTitle(item.title);
  const foundVal = item.actual_extracted_value;
  const detected = foundVal
    ? `Flagged "${foundVal}" during the ${name.toLowerCase()} check.`
    : `Detected an unusual signal during the ${name.toLowerCase()} check.`;
  const whyMatters = firstSentence(
    item.why_suspicious || item.potential_danger,
    'This pattern is commonly associated with unverified or fraudulent job offers.'
  );
  const nextStep = firstSentence(
    item.recommended_action,
    'Confirm this directly with the company through their official website before sharing details or making payments.'
  );
  return { name, detected, whyMatters, nextStep };
}

function buildUnverifiedSummary(item) {
  const name = toReadableTitle(item.title);
  const source = item.source_attempted ? ` via ${item.source_attempted}` : '';
  const detected = `Could not automatically verify ${name.toLowerCase()}${source}.`;
  const whyMatters =
    'External records were unavailable or not included in the document, and this is not treated as fraud.';
  const nextStep =
    'If you want extra peace of mind, verify this detail directly on the company’s official website or with HR.';
  return { name, detected, whyMatters, nextStep };
}

export function TrustedFindingsSection({ items = [] }) {
  const [expanded, setExpanded] = useState({});
  const toggle = (id) => setExpanded((p) => ({ ...p, [id]: !p[id] }));

  return (
    <section className="cyber-panel p-6">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
        <div className="flex items-center gap-2.5">
          <CheckCircle2 className="w-5 h-5 text-emerald-400 shrink-0" />
          <h2 className="text-base font-semibold text-white">Trusted Findings</h2>
        </div>
        <span className="cyber-badge-trusted">{items.length} Verified</span>
      </div>

      {items.length === 0 ? (
        <p className="text-sm text-slate-400">
          No external checks returned confirmed supporting evidence for this document.
        </p>
      ) : (
        <div className="space-y-3">
          {items.map((item) => {
            const isOpen = expanded[item.id] ?? true;
            const copy = buildTrustedSummary(item);
            return (
              <div key={item.id} className="cyber-card border-emerald-500/20 overflow-hidden">
                <button
                  type="button"
                  onClick={() => toggle(item.id)}
                  className="w-full px-4 py-3 flex items-center justify-between gap-3 text-left hover:bg-navy-800/40 transition-colors"
                >
                  <div className="flex items-center gap-2.5 min-w-0">
                    <span className="cyber-badge-trusted shrink-0">Verified</span>
                    <span className="text-sm font-semibold text-white truncate">
                      {copy.name}
                    </span>
                  </div>
                  <div className="flex items-center gap-2 shrink-0">
                    {item.evidence_reliability && (
                      <span className="text-xs text-slate-400 hidden sm:inline">
                        Confidence: {item.evidence_reliability}
                      </span>
                    )}
                    {isOpen ? (
                      <ChevronUp className="w-4 h-4 text-slate-400" />
                    ) : (
                      <ChevronDown className="w-4 h-4 text-slate-400" />
                    )}
                  </div>
                </button>

                {isOpen && (
                  <div className="px-4 pb-4 pt-2 border-t border-slateborder/50 text-sm text-slate-300 space-y-2">
                    <p className="leading-relaxed">
                      <span className="font-medium text-white">What was detected: </span>
                      {copy.detected}
                    </p>
                    <p className="leading-relaxed">
                      <span className="font-medium text-white">Why it matters: </span>
                      {copy.whyMatters}
                    </p>
                    <p className="leading-relaxed">
                      <span className="font-medium text-white">What you should do: </span>
                      {copy.nextStep}
                    </p>
                    <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-xs text-slate-400">
                      <span>
                        Source: <strong className="text-slate-300 font-medium">{item.source_name || 'Verification Engine'}</strong>
                        {item.source_link && (
                          <a
                            href={item.source_link}
                            target="_blank"
                            rel="noreferrer"
                            className="inline-flex items-center gap-1 ml-2 text-electric-400 hover:underline"
                          >
                            View Source <ExternalLink className="w-3 h-3" />
                          </a>
                        )}
                      </span>
                      {item.verification_time && (
                        <span className="font-mono">{formatTimestamp(item.verification_time)}</span>
                      )}
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}

export function SuspiciousFindingsSection({ items = [] }) {
  const [expanded, setExpanded] = useState({});
  const toggle = (id) => setExpanded((p) => ({ ...p, [id]: !p[id] }));

  return (
    <section className="cyber-panel p-6">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
        <div className="flex items-center gap-2.5">
          <AlertTriangle className="w-5 h-5 text-red-400 shrink-0" />
          <h2 className="text-base font-semibold text-white">Suspicious Findings</h2>
        </div>
        <span className="cyber-badge-suspicious">{items.length} Flagged</span>
      </div>

      {items.length === 0 ? (
        <p className="text-sm text-slate-400">
          No suspicious language, payment requests, or domain mismatches were detected.
        </p>
      ) : (
        <div className="space-y-3">
          {items.map((item) => {
            const isOpen = expanded[item.id] ?? true;
            const severity = item.severity || 'Medium';
            const sevClass = SEVERITY_BADGE[severity] || SEVERITY_BADGE.Medium;
            const copy = buildSuspiciousSummary(item);

            return (
              <div key={item.id} className="cyber-card border-red-500/25 overflow-hidden">
                <button
                  type="button"
                  onClick={() => toggle(item.id)}
                  className="w-full px-4 py-3 flex items-center justify-between gap-3 text-left hover:bg-navy-800/40 transition-colors"
                >
                  <div className="flex items-center gap-2.5 min-w-0">
                    <span className={`px-2 py-0.5 rounded text-xs font-medium border shrink-0 ${sevClass}`}>
                      {severity} Severity
                    </span>
                    <span className="text-sm font-semibold text-white truncate">
                      {copy.name}
                    </span>
                  </div>
                  {isOpen ? (
                    <ChevronUp className="w-4 h-4 text-slate-400 shrink-0" />
                  ) : (
                    <ChevronDown className="w-4 h-4 text-slate-400 shrink-0" />
                  )}
                </button>

                {isOpen && (
                  <div className="px-4 pb-4 pt-2 border-t border-slateborder/50 text-sm text-slate-300 space-y-2">
                    <p className="leading-relaxed">
                      <span className="font-medium text-white">What was detected: </span>
                      {copy.detected}
                    </p>
                    <p className="leading-relaxed">
                      <span className="font-medium text-white">Why it matters: </span>
                      {copy.whyMatters}
                    </p>
                    <p className="leading-relaxed">
                      <span className="font-medium text-white">What you should do: </span>
                      {copy.nextStep}
                    </p>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}

export function UnverifiedFindingsSection({ items = [] }) {
  return (
    <section className="cyber-panel p-6">
      <div className="flex flex-wrap items-center justify-between gap-2 mb-4">
        <div className="flex items-center gap-2.5">
          <HelpCircle className="w-5 h-5 text-slate-400 shrink-0" />
          <div>
            <h2 className="text-base font-semibold text-white">Unverified Findings</h2>
            <p className="text-xs text-slate-400 mt-0.5">
              Unavailable checks are excluded from fraud penalties and do not indicate a scam.
            </p>
          </div>
        </div>
        <span className="cyber-badge-unverified">{items.length} Unavailable (Not Fraud)</span>
      </div>

      {items.length === 0 ? (
        <p className="text-sm text-slate-400">
          All verification checks completed with direct evidence.
        </p>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5">
          {items.map((item) => {
            const copy = buildUnverifiedSummary(item);
            return (
              <div key={item.id} className="cyber-card p-4 space-y-2">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-sm font-semibold text-slate-100">{copy.name}</span>
                  <span className="text-[11px] px-2 py-0.5 rounded bg-navy-950 text-slate-300 border border-slateborder shrink-0">
                    Not Fraud
                  </span>
                </div>
                <p className="text-xs sm:text-sm text-slate-300 leading-relaxed">
                  <span className="font-medium text-white">What was detected: </span>
                  {copy.detected}
                </p>
                <p className="text-xs sm:text-sm text-slate-400 leading-relaxed">
                  <span className="font-medium text-slate-200">Why it matters: </span>
                  {copy.whyMatters}
                </p>
                <p className="text-xs sm:text-sm text-slate-400 leading-relaxed">
                  <span className="font-medium text-slate-200">What you should do: </span>
                  {copy.nextStep}
                </p>
              </div>
            );
          })}
        </div>
      )}
    </section>
  );
}
