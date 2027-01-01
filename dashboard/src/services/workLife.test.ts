import { MetaWorkLife, type TimeEntry } from '@/models/personametry';
import { getWorkLifeBreakdown } from './personametryService';

const entry = (metaWorkLife: MetaWorkLife, hours: number) => ({ metaWorkLife, hours } as TimeEntry);

describe('Work-Life Balance', () => {
  it('never divides rounded hours by a fractional total on a short day', () => {
    const entries = [entry(MetaWorkLife.LIFE, 1.1), entry(MetaWorkLife.SLEEP_LIFE, 7.5)];
    const slices = getWorkLifeBreakdown(entries, false);
    expect(slices.map(s => s.value)).toEqual([0, 1.1]);
    expect(slices.map(s => s.percentage)).toEqual([0, 100]);
  });

  it('keeps sub-hour slices visible with and without sleep', () => {
    const entries = [
      entry(MetaWorkLife.WORK, 0.25),
      entry(MetaWorkLife.LIFE, 0.75),
      entry(MetaWorkLife.SLEEP_LIFE, 1),
    ];
    const awake = getWorkLifeBreakdown(entries, false);
    expect(awake.map(s => s.value)).toEqual([0.25, 0.75]);
    expect(awake.map(s => s.percentage)).toEqual([25, 75]);
    const all = getWorkLifeBreakdown(entries, true);
    expect(all.map(s => s.percentage)).toEqual([13, 37, 50]);
  });

  it('keeps whole percentage labels at 100% for thirds and 0% for no observations', () => {
    const thirds = Object.values(MetaWorkLife).map(group => entry(group, 1));
    expect(getWorkLifeBreakdown(thirds, true).map(s => s.percentage)).toEqual([34, 33, 33]);
    expect(getWorkLifeBreakdown([], false).map(s => s.percentage)).toEqual([0, 0]);
  });
});
