export interface TripIntent {
  origin: string | null;
  destinations: string[];
  days: number | null;
  start_date: string | null;
  travel_month: string | null;
  travelers: number;
  budget_total: number | null;
  budget_currency: string;
  max_distance_km: number | null;
  max_travel_hours: number | null;
  transport_modes: string[];
  interests: string[];
  pace: string;
  constraints: string[];
}

export interface Activity {
  name: string;
  description: string;
  area: string;
  est_cost_per_person: number;
  kind: string;
}

export interface DayPlan {
  day: number;
  theme: string;
  morning: Activity[];
  afternoon: Activity[];
  evening: Activity[];
  meals: string[];
  local_transport_note: string;
}

export interface Stay {
  name: string;
  area: string;
  price_per_night: number;
  why: string;
}

export interface BudgetLine {
  label: string;
  amount: number;
  note: string;
}

export interface Budget {
  currency: string;
  lines: BudgetLine[];
  total: number;
  budget_limit: number | null;
  within_budget: boolean | null;
  over_by: number | null;
}

export interface WeatherSummary {
  basis: 'forecast' | 'last_year_same_dates' | 'unknown';
  avg_high_c: number | null;
  avg_low_c: number | null;
  rainy_days: number | null;
  note: string;
}

export interface OptionDraft {
  title: string;
  tagline: string;
  summary: string;
  interest_match: number;
  days: DayPlan[];
  stays: Stay[];
  getting_there: string;
  tips: string[];
  packing: string[];
}

export interface TripOption {
  id: string;
  rank: number;
  score: number;
  destination: string;
  country: string;
  style: string;
  why_it_fits: string;
  distance_km: number | null;
  travel_hours: number | null;
  travel_mode: string | null;
  weather: WeatherSummary | null;
  draft: OptionDraft;
  budget: Budget;
  sources: string[];
  warnings: string[];
}

export interface ChatResponse {
  session_id: string;
  assistant_message: string;
  needs_clarification: boolean;
  intent: TripIntent | null;
  options: TripOption[];
  warnings: string[];
}

export interface SessionSummary {
  id: string;
  title: string;
  updated_at: string;
  options: number;
}

export interface Turn {
  role: 'user' | 'assistant';
  content: string;
}

export interface SessionDetail {
  id: string;
  title: string;
  turns: Turn[];
  intent: TripIntent | null;
  options: TripOption[];
}
