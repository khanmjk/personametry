import { act, renderHook } from '@testing-library/react';
import { useYear, YearProvider } from '@/contexts/YearContext';
import type { TimeEntry } from '@/models/personametry';
import {
  calculateWorkPatterns,
  calculateYoYComparison,
  filterIndividualEntries,
  getComparablePreviousYearEntries,
  getLastNDays,
  sumHours,
} from './personametryService';

function entry(date: string, persona = 'P2 Individual'): TimeEntry {
  return {
    date,
    year: Number(date.slice(0, 4)),
    prioritisedPersona: persona,
    hours: 8,
  } as TimeEntry;
}

describe('calendar rollover', () => {
  beforeEach(() => {
    jest.useFakeTimers({ now: new Date(2027, 0, 1, 12) });
    localStorage.clear();
  });

  afterEach(() => {
    jest.useRealTimers();
    localStorage.clear();
  });

  it('falls back until January data arrives without pinning the old year', () => {
    const { result } = renderHook(useYear, { wrapper: YearProvider });
    const key = 'personametry_selected_year';
    const saved = localStorage.getItem(key);
    act(() => result.current.setAvailableYears([2026, 2025]));
    expect(result.current.selectedYear).toBe(2026);
    expect(localStorage.getItem(key)).toBe(saved);
    act(() => result.current.setAvailableYears([2027, 2026, 2025]));
    expect(result.current.selectedYear).toBe(2027);
    act(() => result.current.setSelectedYear(2025));
    act(() => result.current.setAvailableYears([2027, 2026, 2025]));
    expect(result.current.selectedYear).toBe(2025);
    act(() => result.current.setSelectedYear('ALL'));
    expect(result.current.isAllTime).toBe(true);
  });

  it('compares January 1 with January 1 even if the prior December is present', () => {
    const entries = [entry('2026-12-31'), entry('2027-01-01'), entry('2026-01-01')];
    expect(calculateYoYComparison(entries, 2027, 2026)).toEqual([
      expect.objectContaining({ previousYearHours: 8, deltaHours: 0, percentageChange: 0 }),
    ]);
    expect(getComparablePreviousYearEntries([entries[0]], 2027, 2026)).toEqual([]);
  });

  it('applies the last sync cutoff before filtering by persona', () => {
    jest.setSystemTime(new Date(2027, 0, 10));
    const entries = [
      entry('2027-01-02', 'P3 Professional'), entry('2027-01-01'),
      entry('2026-01-01', 'P1 Muslim'), entry('2026-01-02', 'P6 Friend Social'),
      entry('2026-01-02', 'P3 Professional'), entry('2026-01-03'),
    ];
    const previous = getComparablePreviousYearEntries(entries, 2027, 2026);
    expect(sumHours(filterIndividualEntries(previous))).toBe(16);
  });

  it('keeps full previous calendar years for historical comparisons', () => {
    const entries = [entry('2026-01-01'), entry('2025-01-01'), entry('2025-12-31')];
    expect(calculateYoYComparison(entries, 2026, 2025)[0].previousYearHours).toBe(16);
  });

  it('counts exactly 30 days including today, excluding future dates', () => {
    const entries = ['2026-12-02', '2026-12-03', '2027-01-01', '2027-01-02'].map(d => entry(d));
    expect(getLastNDays(entries, 30)).toEqual(entries.slice(1, 3));
    expect(getLastNDays(entries, 1)).toEqual([entries[2]]);
  });

  it('counts a work week straddling New Year just once for all-time metrics', () => {
    const entries = ['2026-12-31', '2027-01-01'].map(date => ({
      ...entry(date, 'P3 Professional'), weekNum: 53, endedAt: '20:00',
    }));
    const work = calculateWorkPatterns(entries);
    expect(work.stats.avgWeeklyHours).toBe(16);
    expect(work.lateDayFrequency.byWeek).toEqual([{ week: 53, count: 2 }]);
    expect(calculateWorkPatterns(entries, 2027).stats.avgWeeklyHours).toBe(8);
  });
});
