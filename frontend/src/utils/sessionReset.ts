const listeners = new Set<() => void>();
export const onSessionReset = (listener: () => void): (() => void) => {
  listeners.add(listener);
  return () => {
    listeners.delete(listener);
  };
};
export const resetSession = (): void => {
  listeners.forEach((listener) => listener());
};