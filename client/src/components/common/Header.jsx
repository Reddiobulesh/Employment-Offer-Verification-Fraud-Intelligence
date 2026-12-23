import React from 'react';
import { Link, useLocation } from 'react-router-dom';
import { ShieldCheck, Upload } from 'lucide-react';

export default function Header() {
  const location = useLocation();
  const isHome = location.pathname === '/';

  return (
    <header className="border-b border-slateborder bg-navy-950/95 sticky top-0 z-30">
      <div className="app-container h-16 flex items-center justify-between">
        <Link to="/" className="flex items-center gap-3 group">
          <div className="w-9 h-9 rounded-md bg-electric-600/15 border border-electric-500/40 flex items-center justify-center">
            <ShieldCheck className="w-5 h-5 text-cyanaccent-400" />
          </div>
          <div>
            <div className="flex items-center gap-2">
              <span className="text-base font-semibold tracking-tight text-white">
                VeritasOffer
              </span>
              <span className="hidden sm:inline-block text-[10px] font-mono uppercase tracking-wider px-1.5 py-0.5 rounded bg-navy-800 text-cyanaccent-400 border border-slateborder">
                Forensic Engine
              </span>
            </div>
            <p className="text-[11px] text-slate-400 hidden sm:block">
              Employment Offer Verification &amp; Fraud Intelligence
            </p>
          </div>
        </Link>

        <div className="flex items-center gap-3">
          {!isHome && (
            <Link
              to="/"
              className="inline-flex items-center gap-2 px-3.5 py-2 rounded-md text-xs font-medium bg-electric-600 hover:bg-electric-500 text-white transition-colors"
            >
              <Upload className="w-3.5 h-3.5" />
              Verify Another Offer
            </Link>
          )}
        </div>
      </div>
    </header>
  );
}
