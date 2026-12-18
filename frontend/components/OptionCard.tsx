import type { TripOption } from '@/lib/types';

export const money = (n: number, currency: string) =>
  `${Math.round(n).toLocaleString()} ${currency}`;

export default function OptionCard({
  option,
  selected,
  onSelect,
}: {
  option: TripOption;
  selected: boolean;
  onSelect: () => void;
}) {
  const b = option.budget;
  const title = option.style ? `${option.destination} · ${option.style}` : option.destination;
  return (
    <button
      onClick={onSelect}
      aria-pressed={selected}
      className={`text-left rounded-2xl border p-4 transition w-full ${
        selected
          ? 'border-teal-400 bg-teal-400/10'
          : 'border-white/10 bg-white/5 hover:border-white/30'
      }`}
    >
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="text-xs text-teal-300 font-mono">#{option.rank} · match {option.score}</div>
          <h3 className="font-semibold text-lg leading-tight">{title}</h3>
          <p className="text-sm text-gray-300 mt-1">{option.draft.tagline}</p>
        </div>
        <div className="text-right shrink-0">
          <div className="font-bold">{money(b.total, b.currency)}</div>
          <div
            className={`text-xs ${
              b.within_budget === false ? 'text-amber-400' : 'text-emerald-400'
            }`}
          >
            {b.within_budget === null
              ? 'estimate'
              : b.within_budget
                ? 'within budget'
                : `over by ${money(b.over_by ?? 0, b.currency)}`}
          </div>
        </div>
      </div>
      <div className="flex flex-wrap gap-2 mt-3 text-xs text-gray-300">
        {option.travel_hours != null && (
          <span className="rounded-full bg-white/10 px-2 py-0.5">
            {option.travel_hours.toFixed(1)} h by {option.travel_mode}
            {option.distance_km != null && ` · ${Math.round(option.distance_km)} km`}
          </span>
        )}
        {option.weather?.avg_high_c != null && (
          <span className="rounded-full bg-white/10 px-2 py-0.5">
            {Math.round(option.weather.avg_high_c)}° / {Math.round(option.weather.avg_low_c ?? 0)}°C
          </span>
        )}
        <span className="rounded-full bg-white/10 px-2 py-0.5">{option.draft.days.length} days</span>
      </div>
    </button>
  );
}
