'use client';

import React, { useState } from 'react';
import {
  AreaChart,
  Area,
  XAxis,
  YAxis,
  Tooltip,
  ResponsiveContainer,
  ReferenceLine,
} from 'recharts';
import { TrendingUp, User, Activity, Dna } from 'lucide-react';

interface BellCurveChartProps {
  diseaseName: string;
  userPercentile: number;
  userZScore: number;
  fusedPercentile?: number;
  snpsFound?: number;
  snpsTotal?: number;
  confidenceScore?: number;
}

export const BellCurveChart: React.FC<BellCurveChartProps> = ({
  diseaseName,
  userPercentile,
  userZScore,
  fusedPercentile = 50.0,
  snpsFound = 0,
  snpsTotal = 0,
  confidenceScore = 0,
}) => {
  const [viewMode, setViewMode] = useState<'combined' | 'genetic'>('combined');
  const hasGenomicData = snpsFound > 0;
  const confidencePct = Math.round(confidenceScore * 100);

  // Generate Gaussian normal distribution points from -3.5 to +3.5 SD
  const data = React.useMemo(() => {
    const points = [];
    for (let z = -3.5; z <= 3.5; z += 0.1) {
      const density = (1 / Math.sqrt(2 * Math.PI)) * Math.exp(-0.5 * z * z);
      const p = 50 * (1 + Math.sign(z) * Math.sqrt(1 - Math.exp(-2 * z * z / Math.PI)));
      points.push({
        zScore: parseFloat(z.toFixed(1)),
        density: parseFloat(density.toFixed(4)),
        percentile: parseFloat(p.toFixed(1)),
      });
    }
    return points;
  }, []);

  // Convert percentile to approximate Z-score for plotting
  const pToZ = (pct: number) => {
    const p = Math.max(0.001, Math.min(0.999, pct / 100.0));
    const t = Math.sqrt(-2 * Math.log(p < 0.5 ? p : 1 - p));
    const c0 = 2.515517, c1 = 0.802853, c2 = 0.010328;
    const d1 = 1.432788, d2 = 0.189269, d3 = 0.001308;
    const z = t - (c0 + c1 * t + c2 * t * t) / (1 + d1 * t + d2 * t * t + d3 * t * t * t);
    return Math.max(-3.3, Math.min(3.3, parseFloat((p < 0.5 ? -z : z).toFixed(2))));
  };

  const fusedZ = pToZ(fusedPercentile);
  const geneticZ = Math.max(-3.3, Math.min(3.3, userZScore));

  const activeZ = viewMode === 'combined' ? fusedZ : geneticZ;
  const activePercentile = viewMode === 'combined' ? fusedPercentile : userPercentile;

  // Safe SVG ID without spaces or special characters to prevent black-fill fallback
  const gradientId = `bellGradient-${diseaseName.replace(/[^a-zA-Z0-9]/g, '-').toLowerCase()}`;

  // Check if both reference lines are close together to prevent text collision
  const areLinesClose = Math.abs(fusedZ - geneticZ) < 0.4;

  return (
    <div className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
      <div className="flex flex-col sm:flex-row sm:items-start justify-between mb-4 gap-3">
        <div>
          <div className="flex items-center space-x-2">
            <TrendingUp className="h-4 w-4 text-brand-600" />
            <h3 className="text-sm font-bold uppercase tracking-wider text-slate-800">
              Population Risk Distribution — {diseaseName}
            </h3>
          </div>
          <p className="text-xs text-slate-500 mt-0.5">
            {viewMode === 'combined'
              ? `Integrated clinical risk percentile combining lifestyle multipliers and genetic architecture.`
              : hasGenomicData
              ? `Analytic normal CDF from ${snpsFound}/${snpsTotal} panel SNPs (${confidencePct}% coverage).`
              : 'DNA variants at population average (50th percentile). Upload a VCF file to personalise genetic score.'}
          </p>
        </div>

        {/* View Mode Toggle: Combined vs Genetic */}
        <div className="flex items-center rounded-xl bg-slate-100 p-1 self-start">
          <button
            type="button"
            onClick={() => setViewMode('combined')}
            className={`flex items-center space-x-1.5 px-3 py-1 rounded-lg text-xs font-bold transition-all ${
              viewMode === 'combined'
                ? 'bg-white text-indigo-700 shadow-xs'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <Activity className="h-3.5 w-3.5" />
            <span>Combined ({fusedPercentile.toFixed(0)}th)</span>
          </button>
          <button
            type="button"
            onClick={() => setViewMode('genetic')}
            className={`flex items-center space-x-1.5 px-3 py-1 rounded-lg text-xs font-bold transition-all ${
              viewMode === 'genetic'
                ? 'bg-white text-brand-700 shadow-xs'
                : 'text-slate-600 hover:text-slate-900'
            }`}
          >
            <Dna className="h-3.5 w-3.5" />
            <span>Genetic PRS ({userPercentile.toFixed(0)}th)</span>
          </button>
        </div>
      </div>

      {/* Active Position Indicator Card */}
      <div className="mb-4 flex flex-wrap items-center justify-between rounded-xl bg-slate-50 border border-slate-200 px-3.5 py-2 text-xs">
        <div className="flex items-center space-x-2">
          <User className="h-4 w-4 text-brand-600" />
          <span className="font-semibold text-slate-700">
            {viewMode === 'combined' ? 'Combined Clinical Position:' : 'Genetic PRS Position:'}
          </span>
          <span className="font-black text-brand-700 text-sm">
            {activePercentile.toFixed(1)}th %ile
          </span>
          <span className="text-slate-400 font-medium text-[11px]">
            (Z = {activeZ > 0 ? `+${activeZ}` : activeZ} SD)
          </span>
        </div>

        <div className="flex items-center space-x-3 text-[11px] font-medium text-slate-500">
          <span className="flex items-center space-x-1">
            <span className="h-2 w-2 rounded-full bg-indigo-600 inline-block" />
            <span>Combined: {fusedPercentile.toFixed(0)}%</span>
          </span>
          <span className="flex items-center space-x-1">
            <span className="h-2 w-2 rounded-full bg-sky-500 inline-block" />
            <span>DNA PRS: {userPercentile.toFixed(0)}%</span>
          </span>
        </div>
      </div>

      <div className="h-56 w-full">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={data} margin={{ top: 28, right: 25, left: -20, bottom: 0 }}>
            <defs>
              <linearGradient id={gradientId} x1="0" y1="0" x2="0" y2="1">
                <stop
                  offset="5%"
                  stopColor={viewMode === 'combined' ? '#6366f1' : '#0284c7'}
                  stopOpacity={0.45}
                />
                <stop
                  offset="95%"
                  stopColor={viewMode === 'combined' ? '#6366f1' : '#0284c7'}
                  stopOpacity={0.03}
                />
              </linearGradient>
            </defs>
            <XAxis
              dataKey="zScore"
              tickLine={false}
              axisLine={{ stroke: '#cbd5e1' }}
              tick={{ fontSize: 11, fill: '#64748b' }}
              tickFormatter={(v) => (v === 0 ? 'Mean (50%)' : `${v > 0 ? '+' : ''}${v} SD`)}
            />
            <YAxis hide domain={[0, 0.45]} />
            <Tooltip
              content={({ active, payload }) => {
                if (active && payload && payload.length) {
                  const pt = payload[0].payload;
                  return (
                    <div className="rounded-lg border border-slate-200 bg-white p-2 text-xs shadow-md">
                      <p className="font-bold text-slate-800">Z-score: {pt.zScore} SD</p>
                      <p className="text-slate-600">Approx. {pt.percentile}th Percentile</p>
                    </div>
                  );
                }
                return null;
              }}
            />
            <Area
              type="monotone"
              dataKey="density"
              stroke={viewMode === 'combined' ? '#6366f1' : '#0284c7'}
              strokeWidth={2.5}
              fillOpacity={1}
              fill={`url(#${gradientId})`}
            />

            {/* If lines are very close (e.g. both around 50%), render ONLY ONE clear active label to avoid overlapping blur */}
            {areLinesClose ? (
              <ReferenceLine
                x={activeZ}
                stroke={viewMode === 'combined' ? '#4f46e5' : '#0284c7'}
                strokeWidth={2.5}
                label={{
                  value: `${viewMode === 'combined' ? 'Combined' : 'Genetic'}: ${activePercentile.toFixed(0)}%ile`,
                  position: 'top',
                  fill: viewMode === 'combined' ? '#4338ca' : '#0369a1',
                  fontSize: 11,
                  fontWeight: 'bold',
                }}
              />
            ) : (
              <>
                {/* Reference Line 1: Combined Clinical Risk */}
                <ReferenceLine
                  x={fusedZ}
                  stroke="#6366f1"
                  strokeWidth={viewMode === 'combined' ? 2.5 : 1.5}
                  strokeDasharray={viewMode === 'combined' ? 'none' : '3 3'}
                  label={
                    viewMode === 'combined'
                      ? {
                          value: `Combined: ${fusedPercentile.toFixed(0)}%ile`,
                          position: 'top',
                          fill: '#4338ca',
                          fontSize: 11,
                          fontWeight: 'bold',
                        }
                      : undefined
                  }
                />

                {/* Reference Line 2: Genetic PRS Score */}
                <ReferenceLine
                  x={geneticZ}
                  stroke="#0284c7"
                  strokeWidth={viewMode === 'genetic' ? 2.5 : 1.5}
                  strokeDasharray={viewMode === 'genetic' ? 'none' : '3 3'}
                  label={
                    viewMode === 'genetic'
                      ? {
                          value: `DNA PRS: ${userPercentile.toFixed(0)}%ile`,
                          position: 'top',
                          fill: '#0369a1',
                          fontSize: 11,
                          fontWeight: 'bold',
                        }
                      : undefined
                  }
                />
              </>
            )}
          </AreaChart>
        </ResponsiveContainer>
      </div>

      <div className="flex justify-between items-center text-[11px] font-semibold text-slate-500 px-2 mt-2">
        <span className="text-emerald-600">Lower Risk (&lt; 20%)</span>
        <span>Population Mean (50%)</span>
        <span className="text-rose-600">Elevated Risk (&gt; 80%)</span>
      </div>
    </div>
  );
};
