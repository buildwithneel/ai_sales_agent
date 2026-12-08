import { en, type TranslationKeys } from './en';

export type Language = 'en' | 'hi' | 'gu' | 'mr';

export const languages: { code: Language; name: string; nativeName: string }[] = [
  { code: 'en', name: 'English', nativeName: 'English' },
  { code: 'hi', name: 'Hindi', nativeName: 'हिन्दी' },
  { code: 'gu', name: 'Gujarati', nativeName: 'ગુજરાતી' },
  { code: 'mr', name: 'Marathi', nativeName: 'मराठी' },
];

const localeCache: Partial<Record<Language, TranslationKeys>> = {
  en,
};

const inFlightLoads = new Map<Language, Promise<TranslationKeys>>();

const localeLoaders: Record<Exclude<Language, 'en'>, () => Promise<TranslationKeys>> = {
  hi: () => import('./hi').then((m) => m.hi),
  gu: () => import('./gu').then((m) => m.gu),
  mr: () => import('./mr').then((m) => m.mr),
};

export function getFallbackLocale(): TranslationKeys {
  return en;
}

export function getCachedLocale(lang: Language): TranslationKeys | undefined {
  return localeCache[lang];
}

export async function loadLocale(lang: Language): Promise<TranslationKeys> {
  const cached = localeCache[lang];
  if (cached) {
    return cached;
  }

  const existing = inFlightLoads.get(lang);
  if (existing) {
    return existing;
  }

  const loader = localeLoaders[lang as Exclude<Language, 'en'>];
  if (!loader) {
    return en;
  }

  const loadPromise = loader()
    .then((loaded) => {
      localeCache[lang] = loaded;
      inFlightLoads.delete(lang);
      return loaded;
    })
    .catch((err) => {
      inFlightLoads.delete(lang);
      throw err;
    });

  inFlightLoads.set(lang, loadPromise);
  return loadPromise;
}
