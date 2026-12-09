/**
 * translate.ts — translation (self-hosted Bhashini via the backend) + device speech.
 * File name kept so existing imports keep working. No external AI services are called.
 */
import axios from 'axios';
import { BASE_URL } from './api';

export interface Language {
  code: string;   // BCP-47, e.g. "hi-IN"
  name: string;   // native script name
  label: string;  // English name
  script: string; // representative glyph
  color: string;  // accent
}

export const SUPPORTED_LANGUAGES: Language[] = [
  { code: 'en-IN', name: 'English', label: 'English', script: 'A', color: '#3b82f6' },
  { code: 'hi-IN', name: 'हिंदी', label: 'Hindi', script: 'हि', color: '#f97316' },
  { code: 'ta-IN', name: 'தமிழ்', label: 'Tamil', script: 'த', color: '#10b981' },
  { code: 'te-IN', name: 'తెలుగు', label: 'Telugu', script: 'తె', color: '#8b5cf6' },
  { code: 'kn-IN', name: 'ಕನ್ನಡ', label: 'Kannada', script: 'ಕ', color: '#ec4899' },
  { code: 'ml-IN', name: 'മലയാളം', label: 'Malayalam', script: 'മ', color: '#06b6d4' },
  { code: 'bn-IN', name: 'বাংলা', label: 'Bengali', script: 'বাং', color: '#f59e0b' },
  { code: 'mr-IN', name: 'मराठी', label: 'Marathi', script: 'म', color: '#84cc16' },
  { code: 'gu-IN', name: 'ગુજરાતી', label: 'Gujarati', script: 'ગ', color: '#a78bfa' },
  { code: 'pa-IN', name: 'ਪੰਜਾਬੀ', label: 'Punjabi', script: 'ਪੰ', color: '#fb7185' },
  { code: 'od-IN', name: 'ଓଡ଼ିଆ', label: 'Odia', script: 'ଓ', color: '#34d399' },
];

const client = axios.create({ baseURL: BASE_URL, timeout: 25000 });

/** Translate English → target language. Returns the original text on any failure. */
export async function translate(text: string, target: string, source = 'en-IN'): Promise<string> {
  if (!text.trim() || target === 'en-IN') return text;
  try {
    const { data } = await client.post('/api/translate', {
      text, target_language: target, source_language: source,
    });
    return data.translated ?? text;
  } catch {
    return text;
  }
}

export interface TtsResult { ok: boolean; audioBase64: string | null; errorMessage?: string }

/** Server-side speech was removed; callers fall back to the device's speech engine. */
export async function textToSpeech(_text: string, _languageCode = 'en-IN'): Promise<TtsResult> {
  return { ok: false, audioBase64: null, errorMessage: 'Using device speech' };
}
