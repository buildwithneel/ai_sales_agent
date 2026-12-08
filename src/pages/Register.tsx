import React, { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { motion, useReducedMotion } from 'framer-motion';
import { AlertCircle, ArrowRight, Eye, EyeOff, Loader2, Sparkles } from 'lucide-react';
import { useAuth } from '../context/AuthContext';
import { useI18n } from '../i18n/i18nContext';
import { LanguageSelector } from '../components/ui/LanguageSelector';
import { ThemeToggle } from '../components/ui/ThemeToggle';

export const Register: React.FC = () => {
  const { t } = useI18n();
  const { register, loading } = useAuth();
  const [name, setName] = useState('');
  const [workspaceName, setWorkspaceName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const navigate = useNavigate();
  const prefersReducedMotion = useReducedMotion();

  const handleRegister = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);

    if (password.length < 8) {
      setError(
        t.auth?.passwordMinLengthError || 'Password must be at least 8 characters long.'
      );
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
      setError(
        msg ||
          t.auth?.registerFailedError ||
          'Registration failed. Please check your details and try again.'
      );
    }
  };

  const reveal = (delay: number) =>
    prefersReducedMotion
      ? {}
      : {
          initial: { opacity: 0, y: 18, filter: 'blur(6px)' },
          animate: { opacity: 1, y: 0, filter: 'blur(0px)' },
          transition: {
            duration: 0.55,
            delay,
            ease: [0.16, 1, 0.3, 1] as const,
          },
        };

  const inputWrapperClass =
    'rounded-2xl border border-zinc-200/90 bg-white/90 shadow-sm backdrop-blur-sm transition-all duration-200 focus-within:border-violet-500/70 focus-within:bg-violet-50/40 focus-within:ring-2 focus-within:ring-violet-500/15 dark:border-white/10 dark:bg-white/[0.05] dark:shadow-none dark:focus-within:border-violet-400/70 dark:focus-within:bg-violet-500/10 dark:focus-within:ring-0';

  const inputFieldClass =
    'w-full bg-transparent text-sm text-[#0F172A] placeholder:text-[#94A3B8] dark:text-[#FAFAFA] dark:placeholder:text-[#71717A] px-4 py-3.5 rounded-2xl focus:outline-none select-text transition-colors duration-200';

  return (
    <div className="min-h-[100dvh] w-full bg-[#FAFAFA] dark:bg-[#0A0A0A] text-[#0F172A] dark:text-[#FAFAFA] flex flex-col md:flex-row relative overflow-x-hidden select-none transition-colors duration-300">

      {/* Top-Right Controls */}
      <div className="absolute top-4 right-4 md:top-7 md:right-7 z-30 flex items-center gap-2">
        <ThemeToggle className="backdrop-blur-md shadow-xs" />
        <LanguageSelector variant="minimal" className="backdrop-blur-md" />
      </div>

      {/* Left Column: Registration Form */}
      <section className="flex-1 flex items-center justify-center px-6 py-16 sm:p-10 lg:p-12 relative z-10">
        <div className="w-full max-w-md flex flex-col gap-5">

          {/* Brand Mark */}
          <motion.div {...reveal(0.05)} className="flex items-center gap-3">
            <div className="inline-flex items-center justify-center w-10 h-10 rounded-xl bg-white border border-zinc-200/90 text-violet-600 shadow-sm dark:bg-white/[0.06] dark:border-white/10 dark:text-violet-400 transition-colors duration-300">
              <svg
                className="w-5 h-5 text-violet-600 dark:text-violet-400 transition-colors duration-300"
                viewBox="0 0 24 24"
                fill="none"
                stroke="currentColor"
                strokeWidth="2.4"
                strokeLinecap="round"
                strokeLinejoin="round"
                aria-hidden="true"
              >
                <path d="M4 4l8 16 8-16" />
                <path d="M8 4l4 8 4-8" />
              </svg>
            </div>

            <div className="flex flex-col">
              <span className="text-sm font-semibold tracking-tight text-[#0F172A] dark:text-[#FAFAFA] transition-colors duration-300">
                Vidur
              </span>
              <span className="text-xs text-[#64748B] dark:text-[#A1A1AA] transition-colors duration-300">
                {t.navigation?.aiSalesPlatform || 'Autonomous B2B Sales Platform'}
              </span>
            </div>
          </motion.div>

          {/* Hero Heading */}
          <div className="space-y-2">
            <motion.h1
              {...reveal(0.1)}
              className="text-4xl md:text-5xl font-light tracking-tighter leading-[1.1] text-[#0F172A] dark:text-[#FAFAFA] transition-colors duration-300"
            >
              {t.auth?.registerTitle || 'Create your Vidur Account'}
            </motion.h1>

            <motion.p
              {...reveal(0.18)}
              className="text-sm sm:text-[15px] text-[#475569] dark:text-[#A1A1AA] leading-relaxed transition-colors duration-300"
            >
              {t.auth?.registerSubtitle ||
                'Create an account, then register your business workspace'}
            </motion.p>
          </div>

          {/* Error Banner */}
          {error && (
            <div
              className="flex items-start gap-3 px-4 py-3.5 rounded-2xl border bg-red-50 border-red-200 text-red-700 dark:bg-red-500/10 dark:border-red-500/30 dark:text-red-300 text-sm backdrop-blur-sm transition-colors duration-300"
              role="alert"
              aria-live="assertive"
            >
              <AlertCircle className="w-4 h-4 mt-0.5 shrink-0" />
              <span>{error}</span>
            </div>
          )}

          {/* Registration Form */}
          <motion.form
            {...reveal(0.24)}
            onSubmit={handleRegister}
            className="space-y-4"
          >

            {/* Full Name */}
            <div>
              <label
                htmlFor="register-name"
                className="block text-sm font-medium text-[#475569] dark:text-[#A1A1AA] mb-1.5 transition-colors duration-300"
              >
                {t.auth?.nameLabel || 'Full Name'}
              </label>

              <div className={inputWrapperClass}>
                <input
                  id="register-name"
                  type="text"
                  required
                  value={name}
                  onChange={(e) => setName(e.target.value)}
                  placeholder="e.g. Alex Morgan"
                  autoComplete="name"
                  className={inputFieldClass}
                />
              </div>
            </div>

            {/* Workspace Name */}
            <div>
              <label
                htmlFor="register-workspace"
                className="block text-sm font-medium text-[#475569] dark:text-[#A1A1AA] mb-1.5 transition-colors duration-300"
              >
                {t.auth?.companyLabel || 'Business / Company Name (Optional)'}
              </label>

              <div className={inputWrapperClass}>
                <input
                  id="register-workspace"
                  type="text"
                  value={workspaceName}
                  onChange={(e) => setWorkspaceName(e.target.value)}
                  placeholder="e.g. Acme Technologies"
                  autoComplete="organization"
                  className={inputFieldClass}
                />
              </div>
            </div>

            {/* Email */}
            <div>
              <label
                htmlFor="register-email"
                className="block text-sm font-medium text-[#475569] dark:text-[#A1A1AA] mb-1.5 transition-colors duration-300"
              >
                {t.auth?.emailLabel || 'Work Email'}
              </label>

              <div className={inputWrapperClass}>
                <input
                  id="register-email"
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  placeholder="alex@acmetech.io"
                  autoComplete="email"
                  className={inputFieldClass}
                />
              </div>
            </div>

            {/* Password */}
            <div>
              <label
                htmlFor="register-password"
                className="block text-sm font-medium text-[#475569] dark:text-[#A1A1AA] mb-1.5 transition-colors duration-300"
              >
                {t.auth?.passwordLabel || 'Password'}
              </label>

              <div className={`relative ${inputWrapperClass}`}>
                <input
                  id="register-password"
                  type={showPassword ? 'text' : 'password'}
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  placeholder="Minimum 8 characters"
                  autoComplete="new-password"
                  className={`${inputFieldClass} pr-12`}
                />

                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  aria-label={showPassword ? 'Hide password' : 'Show password'}
                  className="absolute inset-y-0 right-3.5 flex items-center text-[#64748B] hover:text-[#0F172A] dark:text-[#A1A1AA] dark:hover:text-[#FAFAFA] transition-colors focus:outline-none focus-visible:text-violet-600 dark:focus-visible:text-violet-400"
                >
                  {showPassword ? (
                    <EyeOff className="w-5 h-5" />
                  ) : (
                    <Eye className="w-5 h-5" />
                  )}
                </button>
              </div>
            </div>

            {/* Registration Error */}
            {error && (
              <div
                role="alert"
                aria-live="assertive"
                className="rounded-xl border border-red-500/30 bg-red-500/10 px-4 py-3 text-sm text-red-600 dark:text-red-400"
              >
                {error}
              </div>
            )}

            {/* Submit Button */}
            <button
              type="submit"
              disabled={loading}
              className="w-full rounded-2xl bg-[#171717] hover:bg-[#27272A] text-[#FAFAFA] shadow-md shadow-black/10 dark:bg-[#EDEDED] dark:hover:bg-white dark:text-[#171717] dark:shadow-none active:scale-[0.99] py-4 px-5 text-sm font-medium transition-all duration-200 flex items-center justify-center gap-2 disabled:opacity-50 disabled:cursor-not-allowed focus:outline-none focus-visible:ring-2 focus-visible:ring-violet-500 dark:focus-visible:ring-violet-400 focus-visible:ring-offset-2 focus-visible:ring-offset-[#FAFAFA] dark:focus-visible:ring-offset-[#0A0A0A]"
            >
              {loading ? (
                <>
                  <Loader2 className="w-4 h-4 animate-spin shrink-0" />
                  <span>{t.auth?.registering || 'Creating account...'}</span>
                </>
              ) : (
                <>
                  <span>
                    {t.auth?.createAccountButton || 'Initialize Workspace'}
                  </span>
                  <ArrowRight className="w-4 h-4 shrink-0" />
                </>
              )}
            </button>

          </motion.form>

          {/* Footer Link */}
          <motion.div {...reveal(0.32)} className="space-y-3 pt-1 text-center">
            <div className="text-sm text-[#64748B] dark:text-[#A1A1AA] transition-colors duration-300">
              <span>
                {t.auth?.alreadyHaveAccount || 'Already have an account?'}
              </span>{' '}

              <Link
                to="/login"
                className="text-violet-600 hover:text-violet-700 dark:text-violet-400 dark:hover:text-violet-300 hover:underline font-medium transition-colors"
              >
                {t.auth?.signInButton || 'Sign in'}
              </Link>
            </div>

            <p className="text-[11px] leading-relaxed text-[#64748B]/90 dark:text-[#71717A] transition-colors duration-300">
              By continuing, you agree to the Vidur Enterprise Master Services Agreement &amp; Privacy Policy.
            </p>
          </motion.div>

        </div>
      </section>

      {/* Right Column: Visual Panel */}
      <section
        className="hidden md:block flex-1 relative p-4"
        aria-hidden="true"
      >
        <motion.div
          initial={
            prefersReducedMotion
              ? false
              : { opacity: 0, x: -32, filter: 'blur(8px)' }
          }
          animate={
            prefersReducedMotion
              ? undefined
              : { opacity: 1, x: 0, filter: 'blur(0px)' }
          }
          transition={{
            duration: 0.75,
            delay: 0.2,
            ease: [0.16, 1, 0.3, 1],
          }}
          className="relative w-full h-full rounded-3xl overflow-hidden border border-zinc-200/80 bg-[#EEF2FF] shadow-lg dark:border-white/10 dark:bg-[#141530] dark:shadow-none transition-all duration-300"
        >

          {/* Light Mode Background */}
          <div
            className="absolute inset-0 opacity-100 dark:opacity-0 transition-opacity duration-300"
            style={{
              background:
                'radial-gradient(120% 80% at 15% 15%, rgba(165, 180, 252, 0.72) 0%, transparent 58%), radial-gradient(90% 90% at 85% 20%, rgba(253, 164, 175, 0.55) 0%, transparent 55%), radial-gradient(100% 90% at 50% 80%, rgba(196, 181, 253, 0.65) 0%, transparent 62%), linear-gradient(145deg, #EEF2FF 0%, #E0E7FF 48%, #F5F3FF 100%)',
            }}
          />

          {/* Dark Mode Background */}
          <div
            className="absolute inset-0 opacity-0 dark:opacity-100 transition-opacity duration-300"
            style={{
              background:
                'radial-gradient(120% 80% at 15% 15%, rgba(99, 102, 241, 0.55) 0%, transparent 55%), radial-gradient(90% 90% at 85% 20%, rgba(244, 63, 94, 0.42) 0%, transparent 52%), radial-gradient(100% 90% at 50% 80%, rgba(139, 92, 246, 0.48) 0%, transparent 60%), linear-gradient(145deg, #1b1c3d 0%, #272252 45%, #161529 100%)',
            }}
          />

          {/* Abstract Waves */}
          <svg
            className="absolute inset-0 w-full h-full object-cover opacity-80 dark:opacity-90 transition-opacity duration-300"
            viewBox="0 0 800 1000"
            preserveAspectRatio="xMidYMid slice"
            fill="none"
          >
            <defs>
              <linearGradient id="vidurRegWaveA" x1="0%" y1="100%" x2="100%" y2="0%">
                <stop offset="0%" stopColor="#6366F1" stopOpacity="0.25" />
                <stop offset="45%" stopColor="#C7D2FE" stopOpacity="0.88" />
                <stop offset="72%" stopColor="#EEF2FF" stopOpacity="0.95" />
                <stop offset="100%" stopColor="#FB7185" stopOpacity="0.7" />
              </linearGradient>

              <linearGradient id="vidurRegWaveB" x1="10%" y1="90%" x2="95%" y2="10%">
                <stop offset="0%" stopColor="#4338CA" stopOpacity="0.6" />
                <stop offset="50%" stopColor="#A5B4FC" stopOpacity="0.82" />
                <stop offset="85%" stopColor="#F43F5E" stopOpacity="0.68" />
                <stop offset="100%" stopColor="#1E1B4B" stopOpacity="0.4" />
              </linearGradient>

              <linearGradient id="vidurRegWaveC" x1="0%" y1="60%" x2="100%" y2="40%">
                <stop offset="0%" stopColor="#818CF8" stopOpacity="0.3" />
                <stop offset="55%" stopColor="#E0E7FF" stopOpacity="0.75" />
                <stop offset="100%" stopColor="#F43F5E" stopOpacity="0.55" />
              </linearGradient>

              <filter
                id="vidurRegBlurSoft"
                x="-20%"
                y="-20%"
                width="140%"
                height="140%"
              >
                <feGaussianBlur stdDeviation="18" />
              </filter>
            </defs>

            <path
              d="M-120 360 C 120 220, 420 120, 920 -40 L 920 140 C 480 280, 180 420, -120 580 Z"
              fill="url(#vidurRegWaveB)"
              filter="url(#vidurRegBlurSoft)"
            />

            <path
              d="M-140 620 C 160 440, 470 280, 940 120 L 940 360 C 520 510, 210 660, -140 860 Z"
              fill="url(#vidurRegWaveA)"
            />

            <path
              d="M-100 840 C 180 680, 500 520, 920 360 L 920 540 C 540 690, 220 840, -100 1020 Z"
              fill="url(#vidurRegWaveC)"
              filter="url(#vidurRegBlurSoft)"
            />

            <path
              d="M-100 980 C 210 830, 520 690, 920 530 L 920 760 C 560 900, 250 1020, -100 1120 Z"
              fill="url(#vidurRegWaveB)"
              opacity="0.75"
            />
          </svg>

          {/* Vignette */}
          <div className="absolute inset-0 bg-gradient-to-t from-indigo-950/15 via-transparent to-white/10 dark:from-black/55 dark:via-transparent dark:to-black/15 transition-colors duration-300" />

          {/* Bottom Glass Card */}
          <div className="absolute bottom-8 inset-x-6 flex justify-center">
            <motion.div
              initial={
                prefersReducedMotion
                  ? false
                  : {
                      opacity: 0,
                      y: 28,
                      scale: 0.96,
                      filter: 'blur(6px)',
                    }
              }
              animate={
                prefersReducedMotion
                  ? undefined
                  : {
                      opacity: 1,
                      y: 0,
                      scale: 1,
                      filter: 'blur(0px)',
                    }
              }
              transition={{
                duration: 0.65,
                delay: 0.55,
                ease: [0.16, 1, 0.3, 1],
              }}
              className="flex items-start gap-3.5 rounded-3xl bg-white/75 backdrop-blur-xl border border-white/80 p-5 w-full max-w-xs shadow-xl dark:bg-zinc-900/55 dark:border-white/10 dark:shadow-2xl transition-colors duration-300"
            >
              <div className="w-10 h-10 rounded-2xl bg-violet-500/15 border border-violet-500/25 flex items-center justify-center text-violet-600 dark:bg-violet-500/20 dark:border-violet-400/30 dark:text-violet-300 shrink-0 transition-colors duration-300">
                <Sparkles className="w-5 h-5" />
              </div>

              <div className="space-y-1 text-sm leading-snug">
                <div className="flex flex-col">
                  <span className="font-medium text-[#0F172A] dark:text-[#FAFAFA] transition-colors duration-300">
                    Vidur Voice BDR
                  </span>

                  <span className="text-xs text-[#475569] dark:text-[#A1A1AA] transition-colors duration-300">
                    Autonomous Revenue OS
                  </span>
                </div>

                <p className="text-xs text-[#334155] dark:text-[#E4E4E7]/85 leading-relaxed pt-1 transition-colors duration-300">
                  Real-time buying intent signals, sub-500ms AI voice outreach, and automated pipeline qualification in one workspace.
                </p>
              </div>
            </motion.div>
          </div>

        </motion.div>
      </section>
    </div>
  );
};
