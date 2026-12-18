import type { Activity, TripOption } from '@/lib/types';
import { money } from './OptionCard';

function hostOf(url: string): string {
  try {
    return new URL(url).hostname;
  } catch {
    return url;
  }
}

function Slot({ label, items, currency }: { label: string; items: Activity[]; currency: string }) {
  if (!items.length) return null;
  return (
    <div className="mt-2">
      <div className="text-xs uppercase tracking-wider text-gray-400">{label}</div>
      <ul className="space-y-1.5 mt-1">
        {items.map((a, i) => (
          <li key={i} className="text-sm">
            <span className="font-medium">{a.name}</span>
            {a.area && <span className="text-gray-400"> · {a.area}</span>}
            <span className="text-gray-400">
              {' '}
              · {a.est_cost_per_person > 0 ? `~${money(a.est_cost_per_person, currency)} pp` : 'free'}
            </span>
            <div className="text-gray-300">{a.description}</div>
          </li>
        ))}
      </ul>
    </div>
  );
}

export default function OptionDetail({ option }: { option: TripOption }) {
  const { draft, budget } = option;
  return (
    <article className="rounded-2xl border border-white/10 bg-white/5 p-5 print:border-0">
      <header>
        <h2 className="text-2xl font-bold">{draft.title}</h2>
        <p className="text-gray-300 mt-1">{draft.summary}</p>
        {option.why_it_fits && <p className="text-teal-300 text-sm mt-2">Why it fits: {option.why_it_fits}</p>}
      </header>

      {option.warnings.length > 0 && (
        <ul className="mt-3 rounded-lg bg-amber-500/10 border border-amber-500/30 p-3 text-sm text-amber-200 list-disc list-inside">
          {option.warnings.map((w, i) => (
            <li key={i}>{w}</li>
          ))}
        </ul>
      )}

      <section className="mt-5">
        <h3 className="font-semibold mb-2">
          Budget <span className="text-xs font-normal text-gray-400">(estimates, not live prices)</span>
        </h3>
        <table className="w-full text-sm">
          <tbody>
            {budget.lines.map((l) => (
              <tr key={l.label} className="border-b border-white/5">
                <td className="py-1">
                  {l.label}
                  {l.note && <span className="text-gray-400"> — {l.note}</span>}
                </td>
                <td className="py-1 text-right">{money(l.amount, budget.currency)}</td>
              </tr>
            ))}
            <tr className="font-bold">
              <td className="pt-2">Total</td>
              <td className="pt-2 text-right">
                {money(budget.total, budget.currency)}
                {budget.budget_limit != null && (
                  <span className="text-xs text-gray-400 font-normal">
                    {' '}
                    / {money(budget.budget_limit, budget.currency)}
                  </span>
                )}
              </td>
            </tr>
          </tbody>
        </table>
      </section>

      {option.weather && option.weather.note && (
        <p className="mt-4 text-sm text-gray-300">🌤 {option.weather.note}</p>
      )}
      {draft.getting_there && <p className="mt-2 text-sm text-gray-300">🚗 {draft.getting_there}</p>}

      <section className="mt-5">
        <h3 className="font-semibold mb-2">Day by day</h3>
        <div className="space-y-4">
          {draft.days.map((d) => (
            <div key={d.day} className="rounded-xl bg-black/20 p-3">
              <div className="font-medium">
                Day {d.day} — {d.theme}
              </div>
              <Slot label="Morning" items={d.morning} currency={budget.currency} />
              <Slot label="Afternoon" items={d.afternoon} currency={budget.currency} />
              <Slot label="Evening" items={d.evening} currency={budget.currency} />
              {d.meals.length > 0 && (
                <div className="mt-2 text-sm text-gray-300">🍽 {d.meals.join(' · ')}</div>
              )}
              {d.local_transport_note && (
                <div className="mt-1 text-xs text-gray-400">{d.local_transport_note}</div>
              )}
            </div>
          ))}
        </div>
      </section>

      <section className="mt-5">
        <h3 className="font-semibold mb-2">Where to stay</h3>
        <ul className="space-y-1 text-sm">
          {draft.stays.map((s) => (
            <li key={s.name}>
              <span className="font-medium">{s.name}</span> · {s.area} · ~{money(s.price_per_night, budget.currency)}
              /night {s.why && <span className="text-gray-400">— {s.why}</span>}
            </li>
          ))}
        </ul>
      </section>

      {(draft.tips.length > 0 || draft.packing.length > 0) && (
        <section className="mt-5 grid md:grid-cols-2 gap-4 text-sm">
          {draft.tips.length > 0 && (
            <div>
              <h3 className="font-semibold mb-1">Tips</h3>
              <ul className="list-disc list-inside text-gray-300">
                {draft.tips.map((t, i) => (
                  <li key={i}>{t}</li>
                ))}
              </ul>
            </div>
          )}
          {draft.packing.length > 0 && (
            <div>
              <h3 className="font-semibold mb-1">Pack</h3>
              <p className="text-gray-300">{draft.packing.join(', ')}</p>
            </div>
          )}
        </section>
      )}

      {option.sources.length > 0 && (
        <footer className="mt-5 text-xs text-gray-400">
          Sources:{' '}
          {option.sources.map((s, i) => (
            <a key={i} href={s} target="_blank" rel="noopener noreferrer nofollow" className="underline mr-2">
              {hostOf(s)}
            </a>
          ))}
        </footer>
      )}
    </article>
  );
}
