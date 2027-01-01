/**
 * Year Context - Global Year Selection State
 * -------------------------------------------
 * Provides application-wide year selection with localStorage persistence.
 * Supports both specific years and "ALL" for all-time views.
 */

import React, { createContext, useContext, useState, ReactNode } from 'react';

export type YearSelection = number | 'ALL';

interface YearContextType {
  selectedYear: YearSelection;
  setSelectedYear: (year: YearSelection) => void;
  availableYears: number[];
  setAvailableYears: (years: number[]) => void;
  isAllTime: boolean;
}

const STORAGE_KEY = 'personametry_selected_year';

const YearContext = createContext<YearContextType | undefined>(undefined);

interface YearProviderProps {
  children: ReactNode;
}

export const YearProvider: React.FC<YearProviderProps> = ({ children }) => {
  const [availableYears, setAvailableYears] = useState<number[]>([]);
  const [requestedYear, setSelectedYearState] = useState<YearSelection>(() => {
    // Initialize from localStorage
    const stored = localStorage.getItem(STORAGE_KEY);
    if (stored === 'ALL') return 'ALL';
    if (stored) {
      const parsed = parseInt(stored, 10);
      if (!isNaN(parsed)) return parsed;
    }
    return new Date().getFullYear(); // Default to current year
  });

  // Persist to localStorage on change
  const setSelectedYear = (year: YearSelection) => {
    setSelectedYearState(year);
    localStorage.setItem(STORAGE_KEY, year.toString());
  };

  // Before the first sync of January, display the latest available year without
  // persisting it as a user choice. Switch back when the new data arrives.
  const selectedYear = requestedYear !== 'ALL' && availableYears.length > 0 &&
    !availableYears.includes(requestedYear) ? availableYears[0] : requestedYear;
  const isAllTime = selectedYear === 'ALL';

  return (
    <YearContext.Provider
      value={{
        selectedYear,
        setSelectedYear,
        availableYears,
        setAvailableYears,
        isAllTime,
      }}
    >
      {children}
    </YearContext.Provider>
  );
};

export const useYear = (): YearContextType => {
  const context = useContext(YearContext);
  if (!context) {
    throw new Error('useYear must be used within a YearProvider');
  }
  return context;
};

export default YearContext;
