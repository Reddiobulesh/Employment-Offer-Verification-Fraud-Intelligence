import React, { useEffect, useState } from 'react';
import { useLocation, useNavigate, useParams } from 'react-router-dom';
import { Activity, AlertCircle, ArrowRight, CheckCircle2, Wifi, WifiOff } from 'lucide-react';
import LiveChecklist from '../components/verification/LiveChecklist';
import { getScanStatus } from '../services/api';
import { createScanWebSocket } from '../services/websocket';
import { formatTimestamp } from '../utils/formatters';

export default function LiveAnalysis() {
  const { scanId } = useParams();
  const navigate = useNavigate();
  const location = useLocation();

  const [filename, setFilename] = useState(location.state?.filename || scanId);
  const [scanStatus, setScanStatus] = useState('running');
  const [progress, setProgress] = useState(0);
  const [completedChecks, setCompletedChecks] = useState(0);
  const [remainingChecks, setRemainingChecks] = useState(17);
  const [currentActivity, setCurrentActivity] = useState('Connecting to verification engine...');
  const [updatedAt, setUpdatedAt] = useState(null);
  const [steps, setSteps] = useState([]);
  const [wsConnected, setWsConnected] = useState(false);
  const [errorMessage, setErrorMessage] = useState('');

  const applyProgress = (data) => {
    if (!data) return;
    if (data.status) setScanStatus(data.status);
    if (typeof data.overall_progress === 'number') setProgress(data.overall_progress);
    if (typeof data.completed_checks === 'number') setCompletedChecks(data.completed_checks);
    if (typeof data.remaining_checks === 'number') setRemainingChecks(data.remaining_checks);
    if (data.current_activity) setCurrentActivity(data.current_activity);
    if (data.updated_at) setUpdatedAt(data.updated_at);
    if (Array.isArray(data.steps)) setSteps(data.steps);
  };

  useEffect(() => {
    let active = true;
    let pollTimer = null;

    const fetchInitial = async () => {
      try {
        const res = await getScanStatus(scanId);
        if (!active) return;
        if (res.scan?.original_filename) setFilename(res.scan.original_filename);
        if (res.progress) {
          applyProgress(res.progress);
          if (res.progress.status === 'completed') {
            navigate(`/results/${scanId}`, { replace: true });
          }
        }
      } catch (err) {
        if (!active) return;
        setErrorMessage(err.response?.data?.detail || 'Unable to load verification session.');
      }
    };

    fetchInitial();

    const closeWs = createScanWebSocket(scanId, {
      onOpen: () => setWsConnected(true),
      onMessage: (payload) => {
        applyProgress(payload);
        if (payload.status === 'completed') {
          setTimeout(() => {
            if (active) navigate(`/results/${scanId}`, { replace: true });
          }, 700);
        }
      },
      onError: () => setWsConnected(false),
      onClose: () => setWsConnected(false),
    });

    // Polling fallback in case WebSocket disconnects or completes before WS attaches
    pollTimer = window.setInterval(async () => {
      try {
        const res = await getScanStatus(scanId);
        if (!active) return;
        if (res.progress) {
          applyProgress(res.progress);
          if (res.progress.status === 'completed') {
            navigate(`/results/${scanId}`, { replace: true });
          }
        }
      } catch {
        // ignore transient poll errors
      }
    }, 2500);

    return () => {
      active = false;
      closeWs();
      if (pollTimer) window.clearInterval(pollTimer);
    };
  }, [scanId, navigate]);

  return (
    <div className="app-container py-8 space-y-6">
      {/* Top Status Panel */}
      <div className="cyber-panel p-6">
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 mb-5">
          <div>
            <div className="flex items-center gap-2.5">
              <Activity className="w-5 h-5 text-electric-400" />
              <h1 className="text-lg sm:text-xl font-bold text-white">
                Live Verification Investigation
              </h1>
            </div>
            <p className="text-xs font-mono text-slate-400 mt-1">
              Document: {filename} · Scan ID: {scanId}
            </p>
          </div>

          <div className="flex items-center gap-3">
            <span
              className={`inline-flex items-center gap-1.5 px-2.5 py-1 rounded text-xs font-mono border ${
                wsConnected
                  ? 'bg-emerald-500/10 text-emerald-400 border-emerald-500/30'
                  : 'bg-amber-500/10 text-amber-400 border-amber-500/30'
              }`}
            >
              {wsConnected ? <Wifi className="w-3.5 h-3.5" /> : <WifiOff className="w-3.5 h-3.5" />}
              {wsConnected ? 'WebSocket Live' : 'HTTP Sync'}
            </span>

            {scanStatus === 'completed' && (
              <button
                type="button"
                onClick={() => navigate(`/results/${scanId}`)}
                className="inline-flex items-center gap-1.5 px-3.5 py-1.5 rounded text-xs font-semibold bg-emerald-600 hover:bg-emerald-500 text-white"
              >
                View Report <ArrowRight className="w-3.5 h-3.5" />
              </button>
            )}
          </div>
        </div>

        {/* Progress Bar */}
        <div className="space-y-2">
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
            <span className="text-slate-200 font-medium">{currentActivity}</span>
            <span className="font-mono text-cyanaccent-400 font-semibold">
              {progress.toFixed(0)}% ({completedChecks} / {completedChecks + remainingChecks} checks)
            </span>
          </div>
          <div className="h-2.5 bg-navy-950 rounded-full overflow-hidden border border-slateborder">
            <div
              className="h-full bg-electric-500 transition-all duration-300"
              style={{ width: `${progress}%` }}
            />
          </div>
        </div>

        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 mt-5 pt-4 border-t border-slateborder/60 text-xs">
          <div className="cyber-card p-3">
            <span className="text-slate-400 block">Overall Progress</span>
            <span className="text-base font-mono font-semibold text-white">{progress.toFixed(1)}%</span>
          </div>
          <div className="cyber-card p-3">
            <span className="text-slate-400 block">Completed Checks</span>
            <span className="text-base font-mono font-semibold text-emerald-400">{completedChecks}</span>
          </div>
          <div className="cyber-card p-3">
            <span className="text-slate-400 block">Remaining Checks</span>
            <span className="text-base font-mono font-semibold text-electric-400">{remainingChecks}</span>
          </div>
          <div className="cyber-card p-3">
            <span className="text-slate-400 block">Last Update</span>
            <span className="text-xs font-mono text-slate-200">
              {updatedAt ? formatTimestamp(updatedAt) : 'Initializing'}
            </span>
          </div>
        </div>
      </div>

      {errorMessage && (
        <div className="p-4 rounded-lg bg-red-500/10 border border-red-500/30 flex items-center gap-3 text-sm text-red-300">
          <AlertCircle className="w-5 h-5 text-red-400 shrink-0" />
          <span>{errorMessage}</span>
        </div>
      )}

      {scanStatus === 'completed' && (
        <div className="p-4 rounded-lg bg-emerald-500/10 border border-emerald-500/30 flex items-center justify-between text-sm text-emerald-300">
          <div className="flex items-center gap-2.5">
            <CheckCircle2 className="w-5 h-5 text-emerald-400" />
            <span>Verification completed. Redirecting to full results dashboard...</span>
          </div>
        </div>
      )}

      <LiveChecklist steps={steps} />
    </div>
  );
}
