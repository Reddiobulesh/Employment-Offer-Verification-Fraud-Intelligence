import React from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  HelpCircle,
  Loader2,
  XCircle,
} from 'lucide-react';
import { formatTimestamp } from '../../utils/formatters';

const STATUS_META = {
  Pending: {
    icon: Clock,
    badge: 'bg-slate-800 text-slate-400 border-slate-700',
    iconClass: 'text-slate-500',
  },
  Running: {
    icon: Loader2,
    badge: 'bg-electric-500/15 text-electric-400 border-electric-500/35',
    iconClass: 'text-electric-400 animate-spin',
  },
  Completed: {
    icon: CheckCircle2,
    badge: 'bg-emerald-500/10 text-emerald-400 border-emerald-500/30',
    iconClass: 'text-emerald-400',
  },
  Suspicious: {
    icon: AlertTriangle,
    badge: 'bg-red-500/10 text-red-400 border-red-500/30',
    iconClass: 'text-red-400',
  },
  Failed: {
    icon: XCircle,
    badge: 'bg-amber-500/10 text-amber-400 border-amber-500/30',
    iconClass: 'text-amber-400',
  },
  Unavailable: {
    icon: HelpCircle,
    badge: 'bg-slate-700/40 text-slate-300 border-slate-600/60',
    iconClass: 'text-slate-400',
  },
};

export default function LiveChecklist({ steps = [] }) {
  return (
    <div className="cyber-panel overflow-hidden">
      <div className="px-5 py-3.5 border-b border-slateborder flex items-center justify-between bg-navy-950/60">
        <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-200">
          Verification Pipeline Activity Log
        </h3>
        <span className="text-xs font-mono text-slate-400">
          {steps.length} Checks
        </span>
      </div>

      <div className="divide-y divide-slateborder/60">
        {steps.map((step) => {
          const meta = STATUS_META[step.status] || STATUS_META.Pending;
          const Icon = meta.icon;

          return (
            <div
              key={step.check_id}
              className="px-5 py-3.5 flex flex-col sm:flex-row sm:items-center justify-between gap-2.5 hover:bg-navy-850/50 transition-colors"
            >
              <div className="flex items-start gap-3 min-w-0">
                <Icon className={`w-4 h-4 mt-0.5 shrink-0 ${meta.iconClass}`} />
                <div className="min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="text-xs font-mono text-slate-500">
                      {String(step.step_number).padStart(2, '0')}
                    </span>
                    <span className="text-sm font-medium text-slate-100">
                      {step.check_name}
                    </span>
                  </div>
                  {step.explanation && (
                    <p className="text-xs text-slate-400 mt-0.5 line-clamp-2">
                      {step.explanation}
                    </p>
                  )}
                  {step.error_message && (
                    <p className="text-[11px] font-mono text-amber-400/90 mt-1">
                      Note: {step.error_message}
                    </p>
                  )}
                </div>
              </div>

              <div className="flex items-center gap-3 sm:shrink-0 pl-7 sm:pl-0">
                {step.source && (
                  <span className="text-[11px] text-slate-400 hidden md:inline max-w-[190px] truncate">
                    {step.source}
                  </span>
                )}
                {step.timestamp && (
                  <span className="text-[11px] font-mono text-slate-500 hidden lg:inline">
                    {formatTimestamp(step.timestamp)}
                  </span>
                )}
                <span
                  className={`inline-flex items-center px-2.5 py-0.5 rounded text-[11px] font-medium border ${meta.badge}`}
                >
                  {step.status}
                </span>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}
