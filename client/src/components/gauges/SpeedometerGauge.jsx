import React, { useEffect, useState } from 'react';
import { motion } from 'framer-motion';
import { ShieldAlert, ShieldCheck } from 'lucide-react';

function polarToCartesian(cx, cy, r, angleDeg) {
  const rad = ((angleDeg - 180) * Math.PI) / 180;
  return {
    x: cx + r * Math.cos(rad),
    y: cy + r * Math.sin(rad),
  };
}

function describeArc(cx, cy, r, startVal, endVal) {
  const startAngle = (startVal / 100) * 180;
  const endAngle = (endVal / 100) * 180;
  const start = polarToCartesian(cx, cy, r, startAngle);
  const end = polarToCartesian(cx, cy, r, endAngle);
  const largeArc = endAngle - startAngle <= 180 ? '0' : '1';
  return `M ${start.x} ${start.y} A ${r} ${r} 0 ${largeArc} 1 ${end.x} ${end.y}`;
}

export default function SpeedometerGauge({
  title = 'Authenticity Score',
  subtitle = '',
  verdictLabel = '',
  isGenuine = null,
  score = 0,
  classification = '',
  zones = [],
}) {
  const clamped = Math.max(0, Math.min(100, Number(score) || 0));
  const [displayScore, setDisplayScore] = useState(0);

  useEffect(() => {
    let rafId;
    const duration = 600;
    const startTime = performance.now();
    const tick = (now) => {
      const progress = Math.min((now - startTime) / duration, 1);
      const eased = 1 - Math.pow(1 - progress, 3);
      setDisplayScore(Math.round(clamped * eased * 10) / 10);
      if (progress < 1) {
        rafId = requestAnimationFrame(tick);
      }
    };
    rafId = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(rafId);
  }, [clamped]);

  const activeZone =
    zones.find((z) => clamped >= z.from && clamped <= z.to) || zones[0] || { color: '#3B82F6' };

  const needleAngle = -90 + (clamped / 100) * 180;
  const cx = 140;
  const cy = 124;
  const radius = 92;

  return (
    <section className="cyber-panel p-6 sm:p-8">
      <div className="grid grid-cols-1 md:grid-cols-12 items-center gap-8">
        {/* LEFT: Fake or Genuine + Percentage Number + Status Badge */}
        <div className="md:col-span-6 flex flex-col items-start">
          {verdictLabel ? (
            <div className="flex items-center gap-2.5">
              {isGenuine ? (
                <ShieldCheck className="w-6 h-6 text-emerald-400 shrink-0" />
              ) : (
                <ShieldAlert className="w-6 h-6 text-red-400 shrink-0" />
              )}
              <h2
                className={`text-2xl sm:text-3xl font-semibold tracking-tight ${
                  isGenuine ? 'text-emerald-400' : 'text-red-400'
                }`}
              >
                {verdictLabel}
              </h2>
            </div>
          ) : (
            <h2 className="text-xl font-semibold text-white">{title}</h2>
          )}

          <p className="text-xs text-slate-400 mt-1">{title}</p>
          {subtitle && (
            <p className="score-value text-xs text-slate-300 mt-1.5">{subtitle}</p>
          )}

          <div className="score-value text-4xl sm:text-5xl font-semibold text-white mt-4">
            {displayScore.toFixed(1)}%
          </div>

          <span
            className="mt-3 inline-flex items-center px-3 py-1 rounded text-xs font-medium border"
            style={{
              color: activeZone.color,
              borderColor: `${activeZone.color}40`,
              backgroundColor: `${activeZone.color}12`,
            }}
          >
            {classification || activeZone.label}
          </span>
        </div>

        {/* RIGHT: One Speedometer with Percentage */}
        <div className="md:col-span-6 flex justify-center md:justify-end">
          <svg
            viewBox="0 0 280 165"
            className="w-full max-w-[270px] overflow-visible"
            aria-label={`${title}: ${clamped}%`}
          >
            <path
              d={describeArc(cx, cy, radius, 0, 100)}
              fill="none"
              stroke="#16223D"
              strokeWidth="16"
              strokeLinecap="butt"
            />

            {zones.map((zone) => (
              <path
                key={`${zone.from}-${zone.to}`}
                d={describeArc(cx, cy, radius, zone.from, zone.to)}
                fill="none"
                stroke={zone.color}
                strokeWidth="14"
                strokeOpacity="0.88"
              />
            ))}

            {[0, 25, 50, 75, 100].map((val) => {
              const deg = (val / 100) * 180;
              const inner = polarToCartesian(cx, cy, radius - 12, deg);
              const outer = polarToCartesian(cx, cy, radius + 11, deg);
              const labelPt = polarToCartesian(cx, cy, radius + 22, deg);
              return (
                <g key={val}>
                  <line
                    x1={inner.x}
                    y1={inner.y}
                    x2={outer.x}
                    y2={outer.y}
                    stroke="#0B1324"
                    strokeWidth="2"
                  />
                  <text
                    x={labelPt.x}
                    y={labelPt.y + 3}
                    textAnchor="middle"
                    className="fill-slate-400 text-[10px] font-mono"
                  >
                    {val}
                  </text>
                </g>
              );
            })}

            <motion.g
              initial={{ rotate: -90 }}
              animate={{ rotate: needleAngle }}
              transition={{ duration: 0.6, ease: [0.22, 1, 0.36, 1] }}
              style={{ originX: `${cx}px`, originY: `${cy}px` }}
            >
              <polygon
                points={`${cx - 3.5},${cy} ${cx + 3.5},${cy} ${cx},${cy - 80}`}
                fill="#F8FAFC"
              />
              <circle cx={cx} cy={cy} r="6.5" fill="#0B1324" stroke="#E2E8F0" strokeWidth="2" />
            </motion.g>

            <text
              x={cx}
              y={cy + 30}
              textAnchor="middle"
              className="fill-white text-2xl font-semibold font-mono"
            >
              {displayScore.toFixed(1)}%
            </text>
          </svg>
        </div>
      </div>
    </section>
  );
}
