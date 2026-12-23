import React from 'react';
import { Lock } from 'lucide-react';

export default function Footer() {
  return (
    <footer className="border-t border-slateborder bg-navy-950 mt-16">
      <div className="app-container py-6 flex flex-col sm:flex-row items-start sm:items-center justify-between gap-4 text-xs text-slate-400">
        <div className="flex items-center gap-2">
          <Lock className="w-3.5 h-3.5 text-cyanaccent-400 shrink-0" />
          <span>
            Uploaded documents are processed ephemerally and deleted automatically after analysis.
          </span>
        </div>
        <p className="text-slate-500">
          Evidence-based verification only. Unavailable external registries are never treated as fraud.
        </p>
      </div>
    </footer>
  );
}
