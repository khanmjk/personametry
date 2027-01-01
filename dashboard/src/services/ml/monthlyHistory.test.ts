import type { TimeEntry } from '@/models/personametry';
import { MachineLearningService } from './MachineLearningService';

it('counts each first-of-month entry once and never leaks January into the training year', () => {
  jest.useFakeTimers({ now: new Date(2027, 0, 1, 12) });
  try {
    const persona = 'P3 Professional';
    const rows = ['2026-01-31', '2026-02-01', '2026-02-01', '2027-01-01']
      .map(date => ({ date, prioritisedPersona: persona, hours: 2 } as TimeEntry));
    const service = new MachineLearningService();
    const result = service.generateForecast(rows, persona);
    expect(result.historyPreviousYear).toEqual([2, 4, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]);
    expect(service.generateForecast(rows, 'P2 Individual').historyPreviousYear)
      .toEqual(Array(12).fill(0));
  } finally {
    jest.useRealTimers();
  }
});
