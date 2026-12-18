'use client';

import type { TripOption } from '@/lib/types';

const money = (n: number, currency: string) =>
  new Intl.NumberFormat('en-US', { style: 'currency', currency, maximumFractionDigits: 0 }).format(n);

/** Shown after a result when some plans could not be brought under the traveler's budget. */
export default function OverBudgetDialog({
  options,
  onCheaper,
  onClose,
}: {
  options: TripOption[];
  onCheaper: () => void;
  onClose: () => void;
}) {
  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-labelledby="over-budget-title"
      className="no-print fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4"
      onClick={onClose}
    >
      <div
        className="w-full max-w-md rounded-2xl border border-amber-400/40 bg-[#111a30] p-5 shadow-xl"
        onClick={(e) => e.stopPropagation()}
      >
        <h2 id="over-budget-title" className="text-lg font-semibold text-amber-300">
          Heads up: over budget
        </h2>
        <p className="mt-2 text-sm text-gray-300">
          I tried several times to fit {options.length === 1 ? 'this plan' : 'these plans'} under your
          budget but couldn&apos;t. Prices are estimates, so the real gap may differ.
        </p>
        <ul className="mt-3 space-y-1 text-sm">
          {options.map((o) => (
            <li key={o.id} className="flex justify-between gap-3">
              <span className="truncate">
                {o.destination}
                {o.style ? ` · ${o.style}` : ''}
              </span>
              <span className="text-amber-400 shrink-0">
                over by {money(o.budget.over_by ?? 0, o.budget.currency)}
              </span>
            </li>
          ))}
        </ul>
        <div className="mt-5 flex justify-end gap-2">
          <button
            onClick={onClose}
            className="rounded-lg border border-white/20 px-3 py-1.5 text-sm hover:bg-white/10"
          >
            Keep these plans
          </button>
          <button
            onClick={onCheaper}
            className="rounded-lg bg-teal-500 px-3 py-1.5 text-sm font-semibold text-black hover:bg-teal-400"
          >
            Try cheaper
          </button>
        </div>
      </div>
    </div>
  );
}
