import React, { useState } from 'react';
import { CheckCircle2, Shield, XCircle } from 'lucide-react';
import { api } from '../lib/api';
import type { ApprovalRecord } from '../types/api';

interface ApprovalQueueProps {
  approvals: ApprovalRecord[];
  onRefresh: () => void;
}

interface AuditEntry {
  id: string;
  decision: 'approved' | 'rejected';
  ticker: string;
  at: string;
  message: string;
}

export const ApprovalQueue: React.FC<ApprovalQueueProps> = ({ approvals, onRefresh }) => {
  const [manualId, setManualId] = useState('');
  const [note, setNote] = useState('Reviewed via Quant Terminal');
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [auditLog, setAuditLog] = useState<AuditEntry[]>([]);

  const decide = async (id: string, decision: 'approved' | 'rejected') => {
    const trimmed = id.trim();
    if (!trimmed) return;
    setBusyId(trimmed);
    setError(null);
    try {
      const { data } = await api.decideApproval(trimmed, {
        decision,
        reviewer_note: note.trim() || `${decision} via Quant Terminal`,
      });
      setAuditLog((prev) => [
        {
          id: data.approval.approval_id,
          decision,
          ticker: data.approval.ticker,
          at: new Date().toLocaleTimeString(),
          message: data.message,
        },
        ...prev,
      ]);
      if (trimmed === manualId.trim()) setManualId('');
      onRefresh();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Approval call failed');
    } finally {
      setBusyId(null);
    }
  };

  const pending = approvals.filter((a) => a.status === 'pending');

  return (
    <section className="panel-card flex h-full flex-col gap-3 p-3.5">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#1e293b] pb-2">
        <div className="flex items-center gap-2">
          <Shield className="h-4 w-4 text-amber-400" />
          <h2 className="text-xs font-bold uppercase tracking-wider text-slate-100">
            Human-in-the-Loop Governance Gate
          </h2>
          <span className="font-mono text-[10px] text-slate-500">POST /approve/{'{id}'}</span>
        </div>
        <span className="rounded border border-amber-500/40 bg-amber-500/10 px-1.5 py-0.5 font-mono text-[10px] font-bold text-amber-300 tabular-nums">
          {pending.length} PENDING
        </span>
      </div>

      {/* Manual approval_id governance control */}
      <div className="space-y-1.5 rounded border border-[#1e293b] bg-[#060911] p-2.5">
        <div className="flex flex-wrap gap-1.5">
          <input
            value={manualId}
            onChange={(e) => setManualId(e.target.value)}
            placeholder="approval_id (e.g., apr_xxxxxxxxxxxx)"
            className="terminal-input flex-1 font-mono"
          />
          <button
            type="button"
            disabled={!manualId.trim() || busyId !== null}
            onClick={() => decide(manualId, 'approved')}
            className="inline-flex items-center gap-1 rounded bg-emerald-600 px-2.5 py-1.5 text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-40"
          >
            <CheckCircle2 className="h-3.5 w-3.5" /> Approve
          </button>
          <button
            type="button"
            disabled={!manualId.trim() || busyId !== null}
            onClick={() => decide(manualId, 'rejected')}
            className="inline-flex items-center gap-1 rounded border border-rose-500/50 bg-rose-500/10 px-2.5 py-1.5 text-xs font-semibold text-rose-300 hover:bg-rose-500/20 disabled:opacity-40"
          >
            <XCircle className="h-3.5 w-3.5" /> Reject
          </button>
        </div>
        <input
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder="Reviewer note"
          className="terminal-input w-full text-[11px]"
        />
      </div>

      {error && (
        <div className="rounded border border-rose-500/40 bg-rose-500/10 p-2 font-mono text-[11px] text-rose-300">
          {error}
        </div>
      )}

      {/* Pending queue */}
      <div className="max-h-48 space-y-2 overflow-auto pr-1">
        {approvals.length === 0 ? (
          <div className="py-4 text-center font-mono text-xs text-slate-500">
            Queue empty. Analyzing NVDA or INTC auto-queues unpriced anomalies.
          </div>
        ) : (
          approvals.slice(0, 6).map((a) => (
            <div
              key={a.approval_id}
              className="rounded border border-[#1e293b] bg-[#060911] p-2 text-[11px]"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-1.5 font-mono">
                  <strong className="text-slate-100">{a.ticker}</strong>
                  <span
                    className={`rounded px-1.5 py-0.5 text-[9px] font-bold uppercase ${
                      a.status === 'pending'
                        ? 'bg-amber-500/15 text-amber-300'
                        : a.status === 'approved'
                          ? 'bg-emerald-500/15 text-emerald-300'
                          : 'bg-rose-500/15 text-rose-300'
                    }`}
                  >
                    {a.status}
                  </span>
                  <span className="text-[9px] text-slate-500 tabular-nums">
                    sev {a.severity.toFixed(2)}
                  </span>
                </div>
                <span className="font-mono text-[9px] text-slate-500">{a.approval_id}</span>
              </div>
              <p className="mt-1 text-slate-300">{a.rationale}</p>
              {a.status === 'pending' && (
                <div className="mt-1.5 flex justify-end gap-1.5">
                  <button
                    type="button"
                    disabled={busyId === a.approval_id}
                    onClick={() => decide(a.approval_id, 'rejected')}
                    className="rounded border border-rose-500/40 px-2 py-0.5 font-mono text-[10px] text-rose-300 hover:bg-rose-500/15"
                  >
                    Reject
                  </button>
                  <button
                    type="button"
                    disabled={busyId === a.approval_id}
                    onClick={() => decide(a.approval_id, 'approved')}
                    className="rounded bg-emerald-600 px-2 py-0.5 font-mono text-[10px] font-semibold text-white hover:bg-emerald-500"
                  >
                    Approve
                  </button>
                </div>
              )}
            </div>
          ))
        )}
      </div>

      {/* Session Audit Log */}
      {auditLog.length > 0 && (
        <div className="mt-auto border-t border-[#1e293b] pt-2">
          <div className="mb-1 font-mono text-[9px] uppercase tracking-wider text-slate-500">
            Session Audit Trail
          </div>
          <div className="max-h-24 space-y-1 overflow-auto font-mono text-[10px]">
            {auditLog.map((e, idx) => (
              <div key={idx} className="flex items-center justify-between gap-2 text-slate-400">
                <span>
                  <span
                    className={e.decision === 'approved' ? 'text-emerald-400' : 'text-rose-400'}
                  >
                    {e.decision.toUpperCase()}
                  </span>{' '}
                  {e.id} ({e.ticker})
                </span>
                <span className="text-slate-600 tabular-nums">{e.at}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </section>
  );
};
