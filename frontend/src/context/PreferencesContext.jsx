import { useCallback, useEffect, useMemo, useState } from 'react';
import { PreferencesContext } from './preferencesContextObject';

const PREFERENCES_KEY = 'documind_preferences';

const DEFAULT_PREFERENCES = {
  theme: 'dark',
  defaultExportFormat: 'pdf',
  autoLoadSuggestions: true,
};

export function PreferencesProvider({ children }) {
  const [preferences, setPreferences] = useState(() => {
    try {
      const raw = localStorage.getItem(PREFERENCES_KEY);
      if (!raw) return DEFAULT_PREFERENCES;
      return { ...DEFAULT_PREFERENCES, ...JSON.parse(raw) };
    } catch {
      return DEFAULT_PREFERENCES;
    }
  });

  useEffect(() => {
    try {
      localStorage.setItem(PREFERENCES_KEY, JSON.stringify(preferences));
    } catch {
      // Ignore storage errors
    }

    const root = document.documentElement;
    if (preferences.theme === 'light') {
      root.classList.remove('dark');
      root.classList.add('theme-light');
    } else {
      root.classList.add('dark');
      root.classList.remove('theme-light');
    }
  }, [preferences]);

  const updatePreference = useCallback((key, value) => {
    setPreferences((prev) => ({ ...prev, [key]: value }));
  }, []);

  const value = useMemo(
    () => ({
      preferences,
      updatePreference,
    }),
    [preferences, updatePreference],
  );

  return (
    <PreferencesContext.Provider value={value}>
      {children}
    </PreferencesContext.Provider>
  );
}
