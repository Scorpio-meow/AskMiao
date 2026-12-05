import { flushSync } from 'react-dom';
type Update = () => void | Promise<void>;
type TransitionDocument = Document & { activeViewTransition?: ViewTransition | null };
const FOCUSABLE_SELECTOR = 'a[href], button, input, select, textarea, [tabindex]';
const clickableFrom = (start: Element): HTMLElement | null => {
  for (let node: Element | null = start; node; node = node.parentElement) {
    if ('click' in node) return node as HTMLElement;
  }
  return null;
};
export const keepClicksDuringTransitions = (doc: TransitionDocument): (() => void) => {
  let pressed: Element | null = null;
  const onPointerDown = (event: PointerEvent) => {
    pressed = null;
    const active = doc.activeViewTransition;
    if (!active || event.button !== 0 || event.target !== doc.documentElement) return;
    active.ready.catch(() => undefined);
    active.skipTransition();
    pressed = doc.elementFromPoint(event.clientX, event.clientY);
  };
  const onClick = (event: MouseEvent) => {
    const target = pressed;
    pressed = null;
    if (!target || target === doc.documentElement || event.target !== doc.documentElement) return;
    if (doc.elementFromPoint(event.clientX, event.clientY) !== target) return;
    event.stopImmediatePropagation();
    target.closest<HTMLElement>(FOCUSABLE_SELECTOR)?.focus({ preventScroll: true });
    clickableFrom(target)?.click();
  };
  doc.addEventListener('pointerdown', onPointerDown, true);
  doc.addEventListener('click', onClick, true);
  return () => {
    doc.removeEventListener('pointerdown', onPointerDown, true);
    doc.removeEventListener('click', onClick, true);
  };
};
export const runViewTransition = (kind: string, update: Update): Promise<void> => {
  const reduceMotion = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  if (!document.startViewTransition || reduceMotion || document.visibilityState !== 'visible') {
    return Promise.resolve(update());
  }
  const root = document.documentElement;
  root.dataset.vt = kind;
  return new Promise<void>((resolve, reject) => {
    const transition = document.startViewTransition(() => {
      let result: void | Promise<void> = undefined;
      try {
        flushSync(() => {
          result = update();
        });
      } catch (err) {
        reject(err);
        return;
      }
      Promise.resolve(result).then(resolve, reject);
    });
    transition.finished.finally(() => {
      if (root.dataset.vt === kind) delete root.dataset.vt;
    });
  });
};