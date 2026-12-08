import React from 'react';
import ReactDOM from 'react-dom/client';
import App from './App';
import './styles/globals.css';
import { I18nProvider, readStoredLanguage } from './i18n/i18nContext';
import { loadLocale } from './i18n/locales';

async function bootstrap() {
  const initialLang = readStoredLanguage();
  if (initialLang !== 'en') {
    try {
      await loadLocale(initialLang);
    } catch (err) {
      console.warn(`[i18n] Could not preload persisted locale "${initialLang}", using English fallback:`, err);
    }
  }

  ReactDOM.createRoot(document.getElementById('root')!).render(
    <React.StrictMode>
      <I18nProvider>
        <App />
      </I18nProvider>
    </React.StrictMode>
  );
}

bootstrap();

// Register service worker for PWA support across all environments (production and local testing)
if ('serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    navigator.serviceWorker
      .register('/service-worker.js', { scope: '/', updateViaCache: 'none' })
      .then((registration) => {
        console.log('[PWA] ServiceWorker registered with scope:', registration.scope);
        // Listen for background SW updates without disrupting active application state
        registration.addEventListener('updatefound', () => {
          const installing = registration.installing;
          if (!installing) return;
          installing.addEventListener('statechange', () => {
            if (installing.state === 'installed' && navigator.serviceWorker.controller) {
              console.log('[PWA] Updated ServiceWorker installed; it will activate cleanly once open tabs close.');
            }
          });
        });
      })
      .catch((error) => {
        console.warn('[PWA] ServiceWorker registration notice:', error);
      });
  });
}
