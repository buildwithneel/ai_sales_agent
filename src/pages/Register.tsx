import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { ArrowRight, Building2, Lock, Mail, User, AlertCircle } from 'lucide-react';
import { Button } from '../components/ui/Button';
import { Input } from '../components/ui/Input';
import { useAuth } from '../context/AuthContext';
import { useI18n } from '../i18n/i18nContext';
import { LanguageSelector } from '../components/ui/LanguageSelector';

export const Register: React.FC = () => {
  const { t } = useI18n();
  const { register, loading } = useAuth();
  const [name, setName] = useState('');
  const [workspaceName, setWorkspaceName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState<string | null>(null);
  const navigate = useNavigate();

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (password.length < 8) {
      setError(t.auth?.passwordMinLengthError || 'Password must be at least 8 characters long.');
      return;
    }

    try {
      await register(email.trim(), password, name.trim());
      const trimmedCompany = workspaceName.trim();
      const target = trimmedCompany
        ? `/business/onboarding?company=${encodeURIComponent(trimmedCompany)}`
        : '/business/onboarding';
      navigate(target, { replace: true });
    } catch (err: unknown) {
      const msg = err instanceof Error ? err.message : '';
      setError(msg || t.auth?.registerFailedError || 'Registration failed. Please check your details and try again.');
    }
  };

  return (
    <div className="min-h-screen bg-background flex flex-col justify-center py-12 sm:px-6 lg:px-8 select-none relative">
      <div className="absolute top-4 right-4 z-20">
        <LanguageSelector variant="minimal" />
      </div>

      <div className="sm:mx-auto sm:w-full sm:max-w-md text-center space-y-3">
        <div className="inline-flex items-center justify-center w-12 h-12 rounded-xl bg-surface-1 border border-primary/40 text-primary shadow-md">
          <svg
            className="w-6 h-6 text-primary"
            viewBox="0 0 24 24"
            fill="none"
            stroke="currentColor"
            strokeWidth="2.4"
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            <path d="M4 4l8 16 8-16" />
            <path d="M8 4l4 8 4-8" />
          </svg>
        </div>

        <div>
          <h2 className="text-2xl font-bold tracking-tight text-foreground">
            Vidur
          </h2>
          <p className="text-caption text-foreground-secondary mt-1">
            {t.navigation?.aiSalesPlatform || 'Autonomous B2B Sales Platform'}
          </p>
        </div>
      </div>

      <div className="mt-8 sm:mx-auto sm:w-full sm:max-w-md px-4 sm:px-0">
        <div className="bg-surface-0 border border-border-default rounded-xl p-6 sm:p-8 shadow-2xl space-y-6">
          <div className="space-y-1">
            <h3 className="text-lg font-semibold text-foreground">
              {t.auth?.registerTitle || 'Create your Vidur Account'}
            </h3>
            <p className="text-xs text-foreground-secondary">
              {t.auth?.registerSubtitle || 'Create an account, then register your business workspace'}
            </p>
          </div>

          {error && (
            <div
              className="flex items-start gap-3 px-4 py-3 rounded-lg border bg-red-50 dark:bg-red-500/10 border-red-300 dark:border-red-500/30 text-red-700 dark:text-red-300 text-sm font-medium"
              role="alert"
              aria-live="assertive"
            >
              <AlertCircle className="w-4 h-4 mt-0.5 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          <form onSubmit={handleRegister} className="space-y-4">
            <Input
              label={t.auth?.nameLabel || 'Full Name'}
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Alex Morgan"
              leftIcon={<User className="w-4 h-4" />}
            />

            <Input
              label={t.auth?.companyLabel || 'Business / Company Name (Optional)'}
              type="text"
              value={workspaceName}
              onChange={(e) => setWorkspaceName(e.target.value)}
              placeholder="e.g. Acme Technologies"
              leftIcon={<Building2 className="w-4 h-4" />}
            />

            <Input
              label={t.auth?.emailLabel || 'Work Email'}
              type="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              placeholder="alex@acmetech.io"
              leftIcon={<Mail className="w-4 h-4" />}
              autoComplete="email"
            />

            <Input
              label={t.auth?.passwordLabel || 'Password'}
              type="password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Minimum 8 characters"
              leftIcon={<Lock className="w-4 h-4" />}
              autoComplete="new-password"
            />

            <Button
              type="submit"
              variant="primary"
              size="md"
              className="w-full justify-center"
              isLoading={loading}
              rightIcon={<ArrowRight className="w-4 h-4" />}
            >
              {loading
                ? t.auth?.registering || 'Creating account...'
                : t.auth?.createAccountButton || 'Create Account & Continue'}
            </Button>
          </form>

          <div className="pt-2 border-t border-border-subtle flex items-center justify-between text-xs text-foreground-secondary">
            <span>{t.auth?.alreadyHaveAccount || 'Already have an account?'}</span>
            <Link to="/login" className="text-primary hover:text-primary-hover font-semibold">
              {t.auth?.signInButton || 'Sign in'}
            </Link>
          </div>
        </div>
      </div>
    </div>
  );
};
