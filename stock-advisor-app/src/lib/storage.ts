import AsyncStorage from '@react-native-async-storage/async-storage';
import { useCallback, useEffect, useState } from 'react';

const WATCH = 'watchlist:v1';
const RECENT = 'recent:v1';
const SETTINGS = 'settings:v1';
const ACCEPTED = 'disclaimer:v1';

export interface Settings {
  capital: number;
  riskPct: number;
  autoRefreshSec: number;
}
export const DEFAULT_SETTINGS: Settings = { capital: 100000, riskPct: 1, autoRefreshSec: 30 };

async function readJson<T>(key: string, fallback: T): Promise<T> {
  try {
    const v = await AsyncStorage.getItem(key);
    return v ? (JSON.parse(v) as T) : fallback;
  } catch {
    return fallback;
  }
}

type Listener = () => void;
const listeners = new Set<Listener>();
const emit = () => listeners.forEach((l) => l());

function useStored<T>(key: string, fallback: T) {
  const [value, setValue] = useState<T>(fallback);
  const [loaded, setLoaded] = useState(false);
  useEffect(() => {
    const load = () => readJson(key, fallback).then((v) => {
      setValue(v);
      setLoaded(true);
    });
    load();
    listeners.add(load);
    return () => {
      listeners.delete(load);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key]);
  const save = useCallback(
    async (v: T) => {
      setValue(v);
      await AsyncStorage.setItem(key, JSON.stringify(v));
      emit();
    },
    [key],
  );
  return [value, save, loaded] as const;
}

export function useWatchlist() {
  const [list, save] = useStored<string[]>(WATCH, ['RELIANCE', 'TCS', 'HDFCBANK', 'INFY', 'SBIN']);
  const toggle = useCallback(
    (s: string) => save(list.includes(s) ? list.filter((x) => x !== s) : [s, ...list].slice(0, 50)),
    [list, save],
  );
  return { list, toggle, has: (s: string) => list.includes(s) };
}

export function useRecent() {
  const [list, save] = useStored<{ symbol: string; name: string }[]>(RECENT, []);
  const push = useCallback(
    (item: { symbol: string; name: string }) => save([item, ...list.filter((x) => x.symbol !== item.symbol)].slice(0, 10)),
    [list, save],
  );
  return { list, push };
}

export function useSettings() {
  const [settings, save] = useStored<Settings>(SETTINGS, DEFAULT_SETTINGS);
  return { settings: { ...DEFAULT_SETTINGS, ...settings }, save };
}

export function useDisclaimer() {
  const [accepted, save, loaded] = useStored<boolean>(ACCEPTED, false);
  return { accepted, accept: () => save(true), loaded };
}
