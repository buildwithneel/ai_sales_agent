import React, { ComponentType, Suspense, lazy, useCallback, useEffect } from 'react';
import { BrowserRouter, Routes, Route, Navigate, useLocation } from 'react-router-dom';
import { Toaster } from 'sonner';
import { ErrorBoundary } from './components/ui/ErrorBoundary';
import { RouteLoadingFallback } from './components/ui/RouteLoadingFallback';
import { PWAInstallBanner } from './components/pwa/PWAInstallBanner';
import { ProtectedRoute } from './components/auth/ProtectedRoute';

import { ThemeProvider, useTheme } from './context/ThemeContext';
import { AuthProvider, useAuth } from './context/AuthContext';
import { BusinessProvider } from './context/BusinessContext';

function lazyWithRetry<T extends ComponentType<any>>(
  factory: () => Promise<{ default: T }>
) {
  return lazy(async () => {
    try {
      return await factory();
    } catch (firstErr) {
      await new Promise((resolve) => setTimeout(resolve, 250));
      return await factory();
    }
  });
}

const loadAppShell = () =>
  import('./components/shell/AppShell').then((m) => ({ default: m.AppShell }));

const ForceChangePasswordModal = lazyWithRetry(() =>
  import('./components/auth/ForceChangePasswordModal').then((m) => ({
    default: m.ForceChangePasswordModal,
  }))
);

const AppShell = lazyWithRetry(loadAppShell);
const LandingPage = lazyWithRetry(() => import('./pages/LandingPage'));
const Login = lazyWithRetry(() => import('./pages/Login').then((m) => ({ default: m.Login })));
const Register = lazyWithRetry(() => import('./pages/Register').then((m) => ({ default: m.Register })));
const DesignSystemShowcase = lazyWithRetry(() =>
  import('./pages/DesignSystemShowcase').then((m) => ({ default: m.DesignSystemShowcase }))
);

const Dashboard = lazyWithRetry(() => import('./pages/Dashboard'));
const BusinessOnboarding = lazyWithRetry(() => import('./pages/BusinessOnboarding'));
const LeadDiscovery = lazyWithRetry(() =>
  import('./pages/LeadDiscovery').then((m) => ({ default: m.LeadDiscovery }))
);
const LeadDetails = lazyWithRetry(() => import('./pages/LeadDetails'));
const AICalling = lazyWithRetry(() => import('./pages/AICalling'));
const CallResults = lazyWithRetry(() => import('./pages/CallResults'));
const Analytics = lazyWithRetry(() => import('./pages/Analytics'));
const ActionCenter = lazyWithRetry(() => import('./pages/ActionCenter'));
const Campaigns = lazyWithRetry(() => import('./pages/Campaigns'));
const CampaignDetail = lazyWithRetry(() => import('./pages/CampaignDetail'));
const FollowUps = lazyWithRetry(() => import('./pages/FollowUps'));
const Opportunities = lazyWithRetry(() =>
  import('./pages/Opportunities').then((m) => ({ default: m.Opportunities }))
);
const SalesCopilot = lazyWithRetry(() =>
  import('./pages/SalesCopilot').then((m) => ({ default: m.SalesCopilot }))
);
const RevenueCommandCenter = lazyWithRetry(() =>
  import('./pages/RevenueCommandCenter').then((m) => ({ default: m.RevenueCommandCenter }))
);
const CallerProtectionSettings = lazyWithRetry(() => import('./pages/CallerProtectionSettings'));
const RoutePlaceholder = lazyWithRetry(() =>
  import('./pages/RoutePlaceholder').then((m) => ({ default: m.RoutePlaceholder }))
);
const NotFound = lazyWithRetry(() => import('./pages/NotFound').then((m) => ({ default: m.NotFound })));

const AdminDashboard = lazyWithRetry(() => import('./pages/admin/AdminDashboard'));
const AdminUsers = lazyWithRetry(() => import('./pages/admin/AdminUsers'));
const AdminVoiceUsage = lazyWithRetry(() => import('./pages/admin/AdminVoiceUsage'));
const AdminBilling = lazyWithRetry(() => import('./pages/admin/AdminBilling'));
const AdminFraud = lazyWithRetry(() => import('./pages/admin/AdminFraud'));
const AdminAuditLogs = lazyWithRetry(() => import('./pages/admin/AdminAuditLogs'));

function AdminRoute({ children }: { children: React.ReactNode }) {
  const { isAdmin, isAuthenticated } = useAuth();
  const location = useLocation();

  if (!isAuthenticated) {
    const redirectUrl = encodeURIComponent(location.pathname + location.search);
    return <Navigate to={`/login?redirect=${redirectUrl}`} replace />;
  }

  if (!isAdmin) {
    return <Navigate to="/dashboard" replace />;
  }

  return <>{children}</>;
}

function AppRoutes() {
  const location = useLocation();
  const { isAuthenticated } = useAuth();

  useEffect(() => {
    if (isAuthenticated) {
      loadAppShell().catch(() => {});
    }
  }, [isAuthenticated]);

  const handleChunkRetryReload = useCallback(() => {
    window.location.reload();
  }, []);

  return (
    <ErrorBoundary
      resetKey={location.pathname}
      onReset={handleChunkRetryReload}
      fallbackMessage="Failed to load this page. Please refresh or try again."
    >
      <Suspense fallback={<RouteLoadingFallback fullScreen />}>
        <Routes>
          {/* PUBLIC ROUTES */}
          <Route path="/" element={<LandingPage />} />
          <Route path="/landing" element={<LandingPage />} />
          <Route path="/login" element={<Login />} />
          <Route path="/register" element={<Register />} />

          {/* INTERNAL DESIGN SYSTEM SHOWCASE (Standalone without AppShell) */}
          <Route path="/design-system" element={<DesignSystemShowcase />} />

          {/* APPLICATION ROUTES WRAPPED IN APP SHELL */}
          <Route
            path="*"
            element={
              <ProtectedRoute>
                <AppShell>
                  <ErrorBoundary
                    resetKey={location.pathname}
                    onReset={handleChunkRetryReload}
                    fallbackMessage="Failed to load workspace view. Please try again."
                  >
                    <Suspense fallback={<RouteLoadingFallback />}>
                      <Routes>
                        {/* Default Redirect */}
                        <Route path="/" element={<Navigate to="/dashboard" replace />} />

                        {/* Dashboard */}
                        <Route path="/dashboard" element={<Dashboard />} />

                        {/* Revenue Command Center */}
                        <Route path="/command-center" element={<RevenueCommandCenter />} />

                        {/* Opportunity Radar */}
                        <Route path="/opportunities" element={<Opportunities />} />
                        <Route path="/opportunities/:id" element={<Opportunities />} />

                        {/* Sales Copilot & Conversation Intelligence */}
                        <Route path="/copilot" element={<SalesCopilot />} />
                        <Route path="/copilot/:leadId" element={<SalesCopilot />} />

                        {/* Intent & Lead Discovery */}
                        <Route path="/intent" element={<Navigate to="/leads/discover" replace />} />
                        <Route path="/leads" element={<Navigate to="/leads/discover" replace />} />
                        <Route path="/leads/discover" element={<LeadDiscovery />} />
                        <Route path="/leads/:id" element={<LeadDetails />} />
                        <Route path="/leads/:leadId" element={<LeadDetails />} />

                        {/* Outreach Campaigns */}
                        <Route path="/campaigns" element={<Campaigns />} />
                        <Route path="/campaigns/:id" element={<CampaignDetail />} />

                        {/* Call Results & AI Qualification */}
                        <Route path="/calls/:id/results" element={<CallResults />} />
                        <Route path="/calls/:callId/results" element={<CallResults />} />

                        {/* AI Voice Agent Calls */}
                        <Route
                          path="/calls"
                          element={
                            <ErrorBoundary
                              resetKey={location.pathname}
                              onReset={handleChunkRetryReload}
                              fallbackMessage="The call session encountered an error. Please go back and try again."
                            >
                              <AICalling />
                            </ErrorBoundary>
                          }
                        />
                        <Route
                          path="/calls/:id"
                          element={
                            <ErrorBoundary
                              resetKey={location.pathname}
                              onReset={handleChunkRetryReload}
                              fallbackMessage="The call session encountered an error. Please go back and try again."
                            >
                              <AICalling />
                            </ErrorBoundary>
                          }
                        />
                        <Route
                          path="/calls/:callId"
                          element={
                            <ErrorBoundary
                              resetKey={location.pathname}
                              onReset={handleChunkRetryReload}
                              fallbackMessage="The call session encountered an error. Please go back and try again."
                            >
                              <AICalling />
                            </ErrorBoundary>
                          }
                        />

                        {/* Follow-ups Queue & Sequence Intelligence */}
                        <Route path="/follow-ups" element={<FollowUps />} />
                        <Route path="/follow-ups/:id" element={<FollowUps />} />

                        {/* Sales Action Center */}
                        <Route path="/actions" element={<ActionCenter />} />

                        {/* Analytics */}
                        <Route path="/analytics" element={<Analytics />} />

                        {/* Business Profile */}
                        <Route path="/business" element={<BusinessOnboarding />} />
                        <Route path="/business/onboarding" element={<BusinessOnboarding />} />

                        {/* Settings Sub-routes */}
                        <Route
                          path="/settings"
                          element={
                            <RoutePlaceholder
                              title="Workspace Settings"
                              description="Configure account preferences, integrations, security, and notification channels."
                              badge="Settings"
                            />
                          }
                        />
                        <Route
                          path="/settings/profile"
                          element={
                            <RoutePlaceholder
                              title="User Profile Settings"
                              description="Personal details, avatar, and authentication preferences."
                              badge="Settings"
                            />
                          }
                        />
                        <Route path="/settings/business" element={<BusinessOnboarding defaultToActiveEdit />} />
                        <Route
                          path="/settings/team"
                          element={
                            <RoutePlaceholder
                              title="Team & Member Seats"
                              description="Invite team members, assign sales roles, and manage permissions."
                              badge="Settings"
                            />
                          }
                        />
                        <Route
                          path="/settings/notifications"
                          element={
                            <RoutePlaceholder
                              title="Notification Channels"
                              description="Configure Slack, Email, and Webhook alert triggers for high-intent signals."
                              badge="Settings"
                            />
                          }
                        />
                        <Route
                          path="/settings/subscription"
                          element={
                            <RoutePlaceholder
                              title="Subscription & Billing"
                              description="Manage enterprise tier plan, invoice history, and AI voice usage credits."
                              badge="Settings"
                            />
                          }
                        />
                        <Route
                          path="/settings/security"
                          element={
                            <RoutePlaceholder
                              title="Security & SSO Settings"
                              description="SAML SSO integration, 2FA enforcement, and active session audit."
                              badge="Settings"
                            />
                          }
                        />
                        <Route path="/settings/guardrails" element={<CallerProtectionSettings />} />
                        <Route
                          path="/settings/guardrails/caller-protection"
                          element={<CallerProtectionSettings />}
                        />

                        {/* Admin Sub-routes */}
                        <Route
                          path="/admin"
                          element={
                            <AdminRoute>
                              <AdminDashboard />
                            </AdminRoute>
                          }
                        />
                        <Route
                          path="/admin/users"
                          element={
                            <AdminRoute>
                              <AdminUsers />
                            </AdminRoute>
                          }
                        />
                        <Route
                          path="/admin/voice-usage"
                          element={
                            <AdminRoute>
                              <AdminVoiceUsage />
                            </AdminRoute>
                          }
                        />
                        <Route
                          path="/admin/billing"
                          element={
                            <AdminRoute>
                              <AdminBilling />
                            </AdminRoute>
                          }
                        />
                        <Route
                          path="/admin/audit-logs"
                          element={
                            <AdminRoute>
                              <AdminAuditLogs />
                            </AdminRoute>
                          }
                        />
                        <Route
                          path="/admin/fraud"
                          element={
                            <AdminRoute>
                              <AdminFraud />
                            </AdminRoute>
                          }
                        />

                        {/* 404 Route */}
                        <Route path="*" element={<NotFound />} />
                      </Routes>
                    </Suspense>
                  </ErrorBoundary>
                </AppShell>
              </ProtectedRoute>
            }
          />
        </Routes>
      </Suspense>
    </ErrorBoundary>
  );
}

function AppContent() {
  const { theme } = useTheme();
  const { user } = useAuth();
  const handleSecurityChunkReload = useCallback(() => {
    window.location.reload();
  }, []);

  return (
    <BrowserRouter>
      <Toaster richColors position="bottom-right" theme={theme} closeButton />
      <PWAInstallBanner />
      {user?.must_change_password ? (
        <ErrorBoundary
          resetKey={user.user_id}
          onReset={handleSecurityChunkReload}
          fallbackMessage="Failed to load required password setup. Please refresh to continue."
        >
          <Suspense
            fallback={
              <div
                className="fixed inset-0 z-[100] flex items-center justify-center bg-black/80 backdrop-blur-md p-4 select-none"
                role="alertdialog"
                aria-modal="true"
                aria-label="Loading security setup"
              >
                <div className="w-8 h-8 border-2 border-primary border-t-transparent rounded-full animate-spin" />
              </div>
            }
          >
            <ForceChangePasswordModal />
          </Suspense>
        </ErrorBoundary>
      ) : null}
      <AppRoutes />
    </BrowserRouter>
  );
}

export function App() {
  return (
    <ThemeProvider>
      <AuthProvider>
        <BusinessProvider>
          <AppContent />
        </BusinessProvider>
      </AuthProvider>
    </ThemeProvider>
  );
}

export default App;
