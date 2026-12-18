'use client';

import dynamic from 'next/dynamic';
import { useCallback, useEffect, useRef, useState } from 'react';
import { deleteSession, getSession, listSessions, sendMessage } from '@/lib/api';
import type { SessionSummary, TripIntent, TripOption, Turn } from '@/lib/types';
import OptionCard from './OptionCard';
import OptionDetail from './OptionDetail';
import OverBudgetDialog from './OverBudgetDialog';

const Scene3D = dynamic(() => import('./Scene3D'), { ssr: false });

const EXAMPLES = [
  'I have 3 days and about $800 for two people. We love beaches and good food, and can drive up to 4 hours from San Jose.',
  '5 days in Japan in April, $3000 total, mostly temples, hiking and street food. I start from Los Angeles.',
  'One-day trip within 2 hours of Seattle, under $150, outdoorsy, we have a car.',
  '2 days in Santa Cruz, relaxed pace, vegetarian.',
];

const FOLLOW_UPS = ['Make it cheaper', 'Add more food', 'Make it more relaxed', 'Add one more day'];

export default function Chat() {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [options, setOptions] = useState<TripOption[]>([]);
  const [intent, setIntent] = useState<TripIntent | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [sessionId, setSessionId] = useState<string | null>(null);
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [input, setInput] = useState('');
  const [progress, setProgress] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [overBudget, setOverBudget] = useState<TripOption[]>([]);
  const endRef = useRef<HTMLDivElement>(null);
  // Bumped whenever the user switches trip, so a slow answer can't overwrite the one now open.
  const epoch = useRef(0);
  const busy = progress !== null;

  const refreshSessions = useCallback(() => {
    listSessions().then(setSessions).catch(() => setSessions([]));
  }, []);

  useEffect(() => {
    refreshSessions();
  }, [refreshSessions]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [turns, progress, options]);

  async function submit(text: string) {
    const message = text.trim();
    if (!message || busy) return;
    setError(null);
    setInput('');
    setTurns((t) => [...t, { role: 'user', content: message }]);
    setProgress('Starting…');
    const started = epoch.current;
    try {
      const res = await sendMessage(message, sessionId, (p) => {
        if (epoch.current === started) setProgress(p);
      });
      if (epoch.current !== started) {
        refreshSessions();
        return;
      }
      setSessionId(res.session_id);
      setTurns((t) => [...t, { role: 'assistant', content: res.assistant_message }]);
      if (!res.needs_clarification) {
        setOptions(res.options);
        setIntent(res.intent);
        setSelectedId(res.options[0]?.id ?? null);
        setOverBudget(res.options.filter((o) => o.budget.within_budget === false));
      }
      refreshSessions();
    } catch (e) {
      if (epoch.current === started) setError(e instanceof Error ? e.message : 'Something went wrong.');
    } finally {
      if (epoch.current === started) setProgress(null);
    }
  }

  async function openSession(id: string) {
    epoch.current += 1;
    setOverBudget([]);
    setProgress(null);
    try {
      const s = await getSession(id);
      setSessionId(s.id);
      setTurns(s.turns as Turn[]);
      setOptions(s.options);
      setIntent(s.intent);
      setSelectedId(s.options[0]?.id ?? null);
      setError(null);
    } catch {
      setError('Could not load that trip.');
    }
  }

  function reset() {
    epoch.current += 1;
    setOverBudget([]);
    setProgress(null);
    setSessionId(null);
    setTurns([]);
    setOptions([]);
    setIntent(null);
    setSelectedId(null);
    setError(null);
  }

  async function remove(id: string) {
    try {
      await deleteSession(id);
      if (id === sessionId) reset();
    } catch (e) {
      setError(e instanceof Error ? e.message : 'Could not delete that trip.');
    }
    refreshSessions();
  }

  const selected = options.find((o) => o.id === selectedId) ?? null;
  const empty = turns.length === 0;

  return (
    <div className="min-h-screen bg-[#0b1121] text-white flex">
      {overBudget.length > 0 && (
        <OverBudgetDialog
          options={overBudget}
          onClose={() => setOverBudget([])}
          onCheaper={() => {
            setOverBudget([]);
            submit('Make it cheaper');
          }}
        />
      )}
      <aside className="no-print hidden md:flex w-64 shrink-0 flex-col border-r border-white/10 p-4 gap-3">
        <div className="flex items-center gap-2 font-bold">
          <span className="w-6 h-6 rounded-full bg-gradient-to-tr from-amber-400 to-orange-600" />
          AI Travel Planner
        </div>
        <button onClick={reset} className="rounded-lg bg-teal-500 text-black font-semibold py-2 hover:bg-teal-400">
          + New trip
        </button>
        <div className="text-xs uppercase tracking-wider text-gray-400 mt-2">Saved trips</div>
        <ul className="space-y-1 overflow-y-auto">
          {sessions.length === 0 && <li className="text-sm text-gray-500">Nothing yet</li>}
          {sessions.map((s) => (
            <li key={s.id} className="group flex items-center gap-1">
              <button
                onClick={() => openSession(s.id)}
                className={`flex-1 text-left truncate rounded px-2 py-1.5 text-sm hover:bg-white/10 ${
                  s.id === sessionId ? 'bg-white/10' : ''
                }`}
                title={s.title}
              >
                {s.title}
              </button>
              <button
                onClick={() => remove(s.id)}
                aria-label={`Delete ${s.title}`}
                className="opacity-0 group-hover:opacity-100 text-gray-400 hover:text-red-400 px-1"
              >
                ✕
              </button>
            </li>
          ))}
        </ul>
      </aside>

      <main className="flex-1 min-w-0 relative">
        {empty && (
          <div className="absolute inset-0 opacity-40 pointer-events-none no-print">
            <Scene3D />
          </div>
        )}
        <div className="relative max-w-5xl mx-auto px-4 py-8 flex flex-col min-h-screen">
          {empty && (
            <section className="mt-10 mb-8 text-center">
              <h1 className="text-4xl md:text-5xl font-bold tracking-tight">Where to, and for how long?</h1>
              <p className="text-gray-300 mt-3 max-w-2xl mx-auto">
                Tell me your days, budget, how far you&apos;ll go and what you enjoy. Or just name a
                place. I&apos;ll give you ranked options with day-by-day plans.
              </p>
              <div className="grid sm:grid-cols-2 gap-3 mt-8 text-left">
                {EXAMPLES.map((ex) => (
                  <button
                    key={ex}
                    onClick={() => submit(ex)}
                    className="rounded-xl border border-white/10 bg-white/5 hover:border-teal-400/60 p-3 text-sm text-gray-200"
                  >
                    {ex}
                  </button>
                ))}
              </div>
            </section>
          )}

          <div className="flex-1 space-y-4">
            {turns.map((t, i) => (
              <div key={i} className={`flex ${t.role === 'user' ? 'justify-end' : 'justify-start'}`}>
                <div
                  className={`max-w-[85%] whitespace-pre-line rounded-2xl px-4 py-2.5 text-sm ${
                    t.role === 'user' ? 'bg-teal-500 text-black' : 'bg-white/10'
                  }`}
                >
                  {t.content}
                </div>
              </div>
            ))}

            {intent && options.length > 0 && (
              <div className="text-xs text-gray-400">
                {[
                  intent.days && `${intent.days} days`,
                  intent.travelers > 1 && `${intent.travelers} travelers`,
                  intent.origin && `from ${intent.origin}`,
                  intent.budget_total && `budget ${intent.budget_total} ${intent.budget_currency}`,
                  intent.max_travel_hours && `≤ ${intent.max_travel_hours} h away`,
                  intent.interests.length > 0 && intent.interests.join(', '),
                ]
                  .filter(Boolean)
                  .join(' · ')}
              </div>
            )}

            {options.length > 0 && (
              <>
                <div className="grid md:grid-cols-2 gap-3">
                  {options.map((o) => (
                    <OptionCard
                      key={o.id}
                      option={o}
                      selected={o.id === selectedId}
                      onSelect={() => setSelectedId(o.id)}
                    />
                  ))}
                </div>
                {selected && (
                  <>
                    <div className="no-print flex justify-end">
                      <button
                        onClick={() => window.print()}
                        className="text-sm rounded-lg border border-white/20 px-3 py-1.5 hover:bg-white/10"
                      >
                        Print / save as PDF
                      </button>
                    </div>
                    <OptionDetail option={selected} />
                  </>
                )}
              </>
            )}

            {busy && (
              <div role="status" className="flex items-center gap-2 text-sm text-teal-300">
                <span className="inline-block w-2 h-2 rounded-full bg-teal-400 animate-pulse" />
                {progress}
              </div>
            )}
            {error && (
              <div role="alert" className="rounded-lg border border-red-500/40 bg-red-500/10 p-3 text-sm text-red-200">
                {error}
              </div>
            )}
            <div ref={endRef} />
          </div>

          <div className="no-print sticky bottom-0 pt-4 pb-2 bg-gradient-to-t from-[#0b1121] via-[#0b1121] to-transparent">
            {options.length > 0 && (
              <div className="flex flex-wrap gap-2 mb-2">
                {FOLLOW_UPS.map((f) => (
                  <button
                    key={f}
                    disabled={busy}
                    onClick={() => submit(f)}
                    className="rounded-full border border-white/20 px-3 py-1 text-xs hover:bg-white/10 disabled:opacity-40"
                  >
                    {f}
                  </button>
                ))}
              </div>
            )}
            <form
              onSubmit={(e) => {
                e.preventDefault();
                submit(input);
              }}
              className="flex gap-2"
            >
              <textarea
                value={input}
                onChange={(e) => setInput(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && !e.shiftKey) {
                    e.preventDefault();
                    submit(input);
                  }
                }}
                rows={2}
                maxLength={4000}
                aria-label="Describe your trip"
                placeholder={
                  options.length > 0
                    ? 'Refine: "cheaper", "more hiking on day 2", "swap Monterey for something quieter"…'
                    : 'e.g. 4 days, $1200 for two, we like hiking and food, within 5 hours of Denver'
                }
                className="flex-1 rounded-xl bg-white/10 border border-white/10 focus:border-teal-400 outline-none p-3 text-sm resize-none"
              />
              <button
                type="submit"
                disabled={busy || !input.trim()}
                className="rounded-xl bg-teal-500 text-black font-semibold px-5 disabled:opacity-40"
              >
                {busy ? '…' : 'Plan'}
              </button>
            </form>
          </div>
        </div>
      </main>
    </div>
  );
}
