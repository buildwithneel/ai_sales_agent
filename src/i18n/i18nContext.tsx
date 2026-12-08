import React, {
  createContext,
  useContext,
  useState,
  useEffect,
  useCallback,
  useMemo,
  useRef,
  ReactNode,
} from 'react';
import {
  Language,
  getCachedLocale,
  getFallbackLocale,
  loadLocale,
} from './locales';
import { TranslationKeys } from './locales/en';

interface I18nContextType {
  language: Language;
  setLanguage: (lang: Language) => void;
  t: TranslationKeys;
}

const I18nContext = createContext<I18nContextType | undefined>(undefined);

export const LANGUAGE_STORAGE_KEY = 'vidur_language';

export function readStoredLanguage(): Language {
  try {
    const stored = localStorage.getItem(LANGUAGE_STORAGE_KEY);
    if (stored === 'en' || stored === 'hi' || stored === 'gu' || stored === 'mr') {
      return stored;
    }
  } catch {
    // Ignore storage access failures in restricted browsing contexts
  }
  return 'en';
}

function commitLanguageMetadata(lang: Language) {
  try {
    localStorage.setItem(LANGUAGE_STORAGE_KEY, lang);
  } catch {
    // Ignore storage write errors
  }
  document.documentElement.lang = lang;
}

export const I18nProvider: React.FC<{ children: ReactNode }> = ({ children }) => {
  const initialRef = useRef<{ lang: Language; dict: TranslationKeys } | null>(null);
  if (initialRef.current === null) {
    const stored = readStoredLanguage();
    const cached = getCachedLocale(stored);
    initialRef.current = {
      lang: cached ? stored : 'en',
      dict: cached ?? getFallbackLocale(),
    };
  }

  const [language, setLanguageState] = useState<Language>(() => readStoredLanguage());
  const [currentTranslations, setCurrentTranslations] = useState<TranslationKeys>(
    () => initialRef.current!.dict
  );
  const lastCommittedLangRef = useRef<Language>(initialRef.current.lang);
  const loadSeqRef = useRef(0);

  const setLanguage = useCallback((lang: Language) => {
    setLanguageState(lang);
  }, []);

  useEffect(() => {
    const cached = getCachedLocale(language);
    if (cached) {
      loadSeqRef.current += 1;
      lastCommittedLangRef.current = language;
      commitLanguageMetadata(language);
      setCurrentTranslations(cached);
      return;
    }

    const requestId = ++loadSeqRef.current;
    let cancelled = false;

    loadLocale(language)
      .then((loaded) => {
        if (!cancelled && loadSeqRef.current === requestId) {
          lastCommittedLangRef.current = language;
          commitLanguageMetadata(language);
          setCurrentTranslations(loaded);
        }
      })
      .catch((err) => {
        console.warn(`[i18n] Failed to load locale "${language}", reverting to active fallback:`, err);
        if (!cancelled && loadSeqRef.current === requestId) {
          const fallbackLang = lastCommittedLangRef.current;
          if (typeof document !== 'undefined') {
            document.documentElement.lang = fallbackLang;
          }
          setLanguageState(fallbackLang);
          setCurrentTranslations(getCachedLocale(fallbackLang) ?? getFallbackLocale());
        }
      });

    return () => {
      cancelled = true;
    };
  }, [language]);

  const value = useMemo<I18nContextType>(
    () => ({
      language,
      setLanguage,
      t: currentTranslations,
    }),
    [language, setLanguage, currentTranslations]
  );

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
};

export const useI18n = (): I18nContextType => {
  const context = useContext(I18nContext);
  if (!context) {
    throw new Error('useI18n must be used within an I18nProvider');
  }
  return context;
};
