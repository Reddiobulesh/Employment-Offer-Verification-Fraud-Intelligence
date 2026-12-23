import React from 'react';
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

export default function ScoreBreakdownChart({ breakdown = [], formulaDoc = '' }) {
  const chartData = breakdown.map((item) => ({
    name: item.category.split(' ')[0] + (item.category.split(' ')[1] ? ` ${item.category.split(' ')[1]}` : ''),
    fullName: item.category,
    Earned: item.earned_points,
    Available: item.available_points,
    Max: item.max_points,
  }));

  return (
    <div className="space-y-5">
      <div className="h-72 w-full bg-navy-950/60 border border-slateborder rounded-lg p-4">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={chartData} margin={{ top: 10, right: 16, left: -12, bottom: 16 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#1E2E52" />
            <XAxis
              dataKey="name"
              tick={{ fill: '#94A3B8', fontSize: 11 }}
              angle={-15}
              textAnchor="end"
              height={48}
            />
            <YAxis tick={{ fill: '#94A3B8', fontSize: 11 }} />
            <Tooltip
              contentStyle={{
                backgroundColor: '#0B1324',
                border: '1px solid #22314F',
                borderRadius: '6px',
                fontSize: '12px',
                color: '#F1F5F9',
              }}
            />
            <Legend wrapperStyle={{ fontSize: '12px' }} />
            <Bar dataKey="Earned" fill="#10B981" radius={[3, 3, 0, 0]} />
            <Bar dataKey="Available" fill="#3B82F6" radius={[3, 3, 0, 0]} />
            <Bar dataKey="Max" fill="#334155" radius={[3, 3, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
        {breakdown.map((item) => (
          <div key={item.key} className="cyber-card p-3.5 text-xs space-y-1.5">
            <div className="flex items-center justify-between gap-2">
              <span className="font-semibold text-white">{item.category}</span>
              <span className="font-mono text-cyanaccent-400">
                {item.earned_points} / {item.available_points} pts (Max {item.max_points})
              </span>
            </div>
            <p className="text-slate-400 leading-relaxed">{item.explanation}</p>
          </div>
        ))}
      </div>

      {formulaDoc && (
        <div className="p-3.5 rounded-md bg-navy-950 border border-slateborder text-xs text-slate-300">
          <span className="font-semibold text-cyanaccent-400">Scoring Methodology: </span>
          {formulaDoc}
        </div>
      )}
    </div>
  );
}
