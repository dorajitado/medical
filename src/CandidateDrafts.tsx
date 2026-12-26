/** In-memory, source-keyed candidate drafts outlive query/loading components.
 * They never enter localStorage or another CT's fields. Explicit saving uses
 * the existing versioned API; unloading with edits warns before discarding. */
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';

type Fields = { decision: string; note: string };
type Draft = Fields & { revision: number };
type DraftStore = {
  values: Record<string, Draft>;
  edit: (key: string, patch: Partial<Fields>, fallback: Fields) => void;
  clear: (key: string, revision?: number) => void;
};
const Context = createContext<DraftStore | null>(null);

export function CandidateDraftProvider({ children }: { children: ReactNode }) {
  const [values, setValues] = useState<Record<string, Draft>>({});
  const sequence = useRef(0);
  const edit = useCallback((key: string, patch: Partial<Fields>, fallback: Fields) => {
    const revision = ++sequence.current;
    setValues(previous => ({ ...previous, [key]: { ...(previous[key] || fallback), ...patch, revision } }));
  }, []);
  const clear = useCallback((key: string, revision?: number) => {
    setValues(previous => {
      // A slow save must not delete newer typing made while it was pending.
      if (!previous[key] || (revision !== undefined && previous[key].revision !== revision)) return previous;
      const next = { ...previous }; delete next[key]; return next;
    });
  }, []);
  const dirty = Object.keys(values).length > 0;
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ''; };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);
  return <Context.Provider value={{ values, edit, clear }}>{children}</Context.Provider>;
}

export function useCandidateDraft(key: string, fallback: Fields) {
  const store = useContext(Context);
  if (!store) throw new Error('Candidate drafts require the workspace provider.');
  return {
    draft: store.values[key] || { ...fallback, revision: 0 },
    dirty: !!store.values[key],
    edit: (patch: Partial<Fields>) => store.edit(key, patch, fallback),
    clear: (revision?: number) => store.clear(key, revision),
  };
}
