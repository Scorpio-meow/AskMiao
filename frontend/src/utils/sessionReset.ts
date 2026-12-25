const listeners = new Set<() => void>();
let session = 0;
export const currentSession = (): number => session;
export const onSessionReset = (listener: () => void): (() => void) => {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
};
export const resetSession = (): void => {
  session += 1;
  listeners.forEach((listener) => listener());
};