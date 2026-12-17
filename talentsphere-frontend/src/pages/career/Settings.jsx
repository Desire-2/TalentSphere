import { useCallback, useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowUpRight, KeyRound, Save } from 'lucide-react';
import { toast } from 'sonner';
import { useAuthStore } from '../../stores/authStore';
import { careerApi } from '../../services/career';
import { ErrorState, Spinner } from '../../components/career/ui';

const EMAIL_TOGGLES = [
  ['enabled', 'Email notifications', 'Master switch for email delivery.'],
  ['job_alerts', 'New opportunity alerts', 'When a new listing matches your preferences.'],
  ['application_status', 'Application status changes', 'Employer decisions and your own submission records.'],
  ['deadline_reminders', 'Deadline reminders', 'Before a saved or matched opportunity closes.'],
  ['promotions', 'Product news', 'Occasional AfriTech Bridge updates.'],
];

export default function Settings() {
  const { user } = useAuthStore();
  const [preferences, setPreferences] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [saving, setSaving] = useState(false);
  const [passwords, setPasswords] = useState({ current_password: '', new_password: '', confirm: '' });
  const [passwordBusy, setPasswordBusy] = useState(false);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setPreferences(await careerApi.getNotificationPreferences());
    } catch (err) {
      setError(err);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { load(); }, [load]);

  const toggleEmail = (key) => {
    setPreferences((current) => ({
      ...current,
      email_preferences: { ...current.email_preferences, [key]: !current.email_preferences[key] },
    }));
  };

  const savePreferences = async () => {
    setSaving(true);
    try {
      const result = await careerApi.updateNotificationPreferences({
        email_preferences: preferences.email_preferences,
        push_preferences: preferences.push_preferences,
        digest_preferences: preferences.digest_preferences,
      });
      setPreferences(result.preferences);
      toast.success('Notification preferences saved.');
    } catch (err) {
      toast.error(err.message);
    } finally {
      setSaving(false);
    }
  };

  const changePassword = async (event) => {
    event.preventDefault();
    if (passwords.new_password.length < 8) return toast.error('Use at least 8 characters for the new password.');
    if (passwords.new_password !== passwords.confirm) return toast.error('The new passwords do not match.');
    setPasswordBusy(true);
    try {
      await careerApi.changePassword({ current_password: passwords.current_password, new_password: passwords.new_password });
      toast.success('Password changed.');
      setPasswords({ current_password: '', new_password: '', confirm: '' });
    } catch (err) {
      toast.error(err.message);
    } finally {
      setPasswordBusy(false);
    }
  };

  if (loading) return <div className="flex justify-center py-24"><Spinner label="Loading settings…" /></div>;
  if (error) return <ErrorState error={error} onRetry={load} />;

  return (
    <div className="mx-auto max-w-[820px]">
      <p className="career-section-title mb-2">Settings</p>
      <h1 className="career-display text-[34px] leading-tight text-[#0B1C3A]">Your account, your choices.</h1>

      <section className="career-card mt-7 p-6">
        <h2 className="career-display text-xl text-[#0B1C3A]">Account</h2>
        <div className="mt-4 grid gap-4 text-sm sm:grid-cols-2">
          <div><p className="career-section-title !text-[11px]">Name</p><p className="mt-1">{user?.first_name} {user?.last_name}</p></div>
          <div><p className="career-section-title !text-[11px]">Email</p><p className="mt-1">{user?.email}</p></div>
          <div><p className="career-section-title !text-[11px]">Role</p><p className="mt-1 capitalize">{user?.role?.replace('_', ' ')}</p></div>
          <div><p className="career-section-title !text-[11px]">Email verified</p><p className="mt-1">{user?.is_verified ? 'Yes' : 'Not yet'}</p></div>
        </div>
        <Link to="/jobseeker/settings" className="mt-5 inline-flex items-center gap-1.5 text-sm font-semibold text-[#1F9C86] no-underline hover:underline">
          Privacy, avatar and account deletion<ArrowUpRight size={15} />
        </Link>
      </section>

      {preferences && (
        <section className="career-card mt-6 p-6">
          <div className="flex items-center justify-between gap-3">
            <div>
              <h2 className="career-display text-xl text-[#0B1C3A]">Notifications</h2>
              <p className="mt-1 text-sm text-[#5D6B7E]">These preferences are saved to your account and used by the notification service.</p>
            </div>
            <button type="button" className="career-btn career-btn-primary career-btn-sm" onClick={savePreferences} disabled={saving}>
              <Save size={14} />{saving ? 'Saving…' : 'Save'}
            </button>
          </div>
          <div className="mt-5 divide-y divide-[#E3E1DC]">
            {EMAIL_TOGGLES.map(([key, label, description]) => (
              <label key={key} className="flex cursor-pointer items-center justify-between gap-4 py-4">
                <span>
                  <span className="block text-sm font-semibold text-[#0B1C3A]">{label}</span>
                  <span className="mt-0.5 block text-xs text-[#5D6B7E]">{description}</span>
                </span>
                <input
                  type="checkbox"
                  className="h-5 w-5 accent-[#0B1C3A]"
                  checked={Boolean(preferences.email_preferences?.[key])}
                  onChange={() => toggleEmail(key)}
                />
              </label>
            ))}
          </div>
        </section>
      )}

      <section className="career-card mt-6 p-6">
        <h2 className="career-display flex items-center gap-2 text-xl text-[#0B1C3A]"><KeyRound size={19} />Change password</h2>
        <form onSubmit={changePassword} className="mt-5 space-y-4">
          <div>
            <label className="career-label" htmlFor="current_password">Current password</label>
            <input id="current_password" type="password" autoComplete="current-password" className="career-input" required value={passwords.current_password} onChange={(event) => setPasswords({ ...passwords, current_password: event.target.value })} />
          </div>
          <div className="grid gap-4 sm:grid-cols-2">
            <div>
              <label className="career-label" htmlFor="new_password">New password</label>
              <input id="new_password" type="password" autoComplete="new-password" className="career-input" required value={passwords.new_password} onChange={(event) => setPasswords({ ...passwords, new_password: event.target.value })} />
            </div>
            <div>
              <label className="career-label" htmlFor="confirm_password">Confirm new password</label>
              <input id="confirm_password" type="password" autoComplete="new-password" className="career-input" required value={passwords.confirm} onChange={(event) => setPasswords({ ...passwords, confirm: event.target.value })} />
            </div>
          </div>
          <button type="submit" className="career-btn career-btn-outline" disabled={passwordBusy}>{passwordBusy ? 'Changing…' : 'Change password'}</button>
        </form>
      </section>
    </div>
  );
}
