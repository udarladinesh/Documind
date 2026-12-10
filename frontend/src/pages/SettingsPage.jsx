import { LogOut, RefreshCw, Sliders, User } from 'lucide-react';
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { AlertBanner } from '../components/common/AlertBanner';
import { Spinner } from '../components/common/Spinner';
import { useAuth } from '../hooks/useAuth';
import { usePreferences } from '../hooks/usePreferences';
import { formatDateTime } from '../utils/formatters';

export function SettingsPage() {
  const { user, refreshProfile, logout } = useAuth();
  const { preferences, updatePreference } = usePreferences();
  const navigate = useNavigate();

  const [isRefreshing, setIsRefreshing] = useState(false);
  const [statusMsg, setStatusMsg] = useState('');

  const handleRefreshProfile = async () => {
    setIsRefreshing(true);
    setStatusMsg('');
    await refreshProfile();
    setIsRefreshing(false);
    setStatusMsg('Profile synchronized with the server.');
  };

  const handleLogout = () => {
    logout();
    navigate('/login');
  };

  return (
    <div className="mx-auto max-w-3xl space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-white">Settings</h1>
        <p className="mt-1 text-sm text-slate-400">
          View your account profile and manage local workspace preferences.
        </p>
      </div>

      <AlertBanner
        variant="success"
        message={statusMsg}
        onDismiss={() => setStatusMsg('')}
      />

      {/* User Profile Card */}
      <section className="rounded-2xl border border-slate-800/90 bg-slate-900/60 p-6">
        <div className="flex items-center justify-between gap-4 border-b border-slate-800 pb-4">
          <div className="flex items-center gap-3">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-500/15 text-indigo-400">
              <User className="h-5 w-5" />
            </div>
            <div>
              <h2 className="text-base font-semibold text-white">Account Profile</h2>
              <p className="text-xs text-slate-400">Loaded from /api/auth/me</p>
            </div>
          </div>

          <button
            type="button"
            onClick={handleRefreshProfile}
            disabled={isRefreshing}
            className="inline-flex items-center gap-1.5 rounded-xl border border-slate-700 bg-slate-950 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:border-indigo-500/40 disabled:opacity-50"
          >
            {isRefreshing ? <Spinner size="sm" /> : <RefreshCw className="h-3.5 w-3.5" />}
            Refresh
          </button>
        </div>

        <dl className="mt-5 grid gap-4 sm:grid-cols-2">
          <div className="rounded-xl border border-slate-800/80 bg-slate-950/60 p-3.5">
            <dt className="text-xs text-slate-400">Name</dt>
            <dd className="mt-1 text-sm font-medium text-white">{user?.name || '—'}</dd>
          </div>
          <div className="rounded-xl border border-slate-800/80 bg-slate-950/60 p-3.5">
            <dt className="text-xs text-slate-400">Email</dt>
            <dd className="mt-1 text-sm font-medium text-white">{user?.email || '—'}</dd>
          </div>
          <div className="rounded-xl border border-slate-800/80 bg-slate-950/60 p-3.5">
            <dt className="text-xs text-slate-400">User ID</dt>
            <dd className="mt-1 truncate font-mono text-xs text-slate-300">
              {user?.id || '—'}
            </dd>
          </div>
          <div className="rounded-xl border border-slate-800/80 bg-slate-950/60 p-3.5">
            <dt className="text-xs text-slate-400">Member Since</dt>
            <dd className="mt-1 text-sm text-slate-200">
              {formatDateTime(user?.created_at)}
            </dd>
          </div>
        </dl>
      </section>

      {/* Application Preferences */}
      <section className="rounded-2xl border border-slate-800/90 bg-slate-900/60 p-6">
        <div className="flex items-center gap-3 border-b border-slate-800 pb-4">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-cyan-500/15 text-cyan-400">
            <Sliders className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-base font-semibold text-white">Preferences</h2>
            <p className="text-xs text-slate-400">
              Stored locally in your browser
            </p>
          </div>
        </div>

        <div className="mt-5 space-y-4">
          <div className="flex items-center justify-between gap-4 rounded-xl border border-slate-800/80 bg-slate-950/60 p-4">
            <div>
              <p className="text-sm font-medium text-white">Theme Preference</p>
              <p className="text-xs text-slate-400">
                DocuMind is optimized for the dark navy workspace theme.
              </p>
            </div>
            <select
              aria-label="Theme preference"
              value={preferences.theme}
              onChange={(e) => updatePreference('theme', e.target.value)}
              className="rounded-xl border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-white outline-none focus:border-indigo-500"
            >
              <option value="dark">Dark (Recommended)</option>
              <option value="light">Light Canvas</option>
            </select>
          </div>

          <div className="flex items-center justify-between gap-4 rounded-xl border border-slate-800/80 bg-slate-950/60 p-4">
            <div>
              <p className="text-sm font-medium text-white">Default Export Format</p>
              <p className="text-xs text-slate-400">
                Preferred format for downloading summaries and transcripts.
              </p>
            </div>
            <select
              aria-label="Default export format"
              value={preferences.defaultExportFormat}
              onChange={(e) => updatePreference('defaultExportFormat', e.target.value)}
              className="rounded-xl border border-slate-700 bg-slate-900 px-3 py-1.5 text-xs font-medium text-white outline-none focus:border-indigo-500"
            >
              <option value="pdf">PDF (.pdf)</option>
              <option value="txt">Plain Text (.txt)</option>
            </select>
          </div>

          <div className="flex items-center justify-between gap-4 rounded-xl border border-slate-800/80 bg-slate-950/60 p-4">
            <label htmlFor="pref-auto-suggestions" className="cursor-pointer">
              <p className="text-sm font-medium text-white">
                Auto-load Suggested Questions
              </p>
              <p className="text-xs text-slate-400">
                Automatically fetch suggested questions when opening a document.
              </p>
            </label>
            <input
              id="pref-auto-suggestions"
              type="checkbox"
              aria-label="Auto-load suggested questions"
              checked={Boolean(preferences.autoLoadSuggestions)}
              onChange={(e) =>
                updatePreference('autoLoadSuggestions', e.target.checked)
              }
              className="h-4 w-4 accent-indigo-500"
            />
          </div>
        </div>
      </section>

      {/* Sign Out */}
      <section className="flex items-center justify-between rounded-2xl border border-rose-500/20 bg-rose-500/5 p-6">
        <div>
          <h2 className="text-base font-semibold text-white">Session</h2>
          <p className="text-xs text-slate-400">
            Clear your local JWT access token and return to login.
          </p>
        </div>
        <button
          type="button"
          onClick={handleLogout}
          className="inline-flex items-center gap-2 rounded-xl bg-rose-600 px-4 py-2 text-sm font-medium text-white transition hover:bg-rose-500"
        >
          <LogOut className="h-4 w-4" />
          Sign Out
        </button>
      </section>
    </div>
  );
}
