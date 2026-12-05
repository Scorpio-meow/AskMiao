import { describe, expect, it, vi } from 'vitest';
import { keepClicksDuringTransitions } from './viewTransition';
type FakeEvent = { button: number; target: unknown; clientX: number; clientY: number; stopImmediatePropagation: () => void };
type Handler = (event: FakeEvent) => void;
const setup = () => {
  const handlers = new Map<string, Handler>();
  const root = {};
  const link = { click: vi.fn(), focus: vi.fn(), parentElement: null, closest: () => link };
  const icon = { parentElement: link, closest: () => link };
  const other = { click: vi.fn(), parentElement: null, closest: () => null };
  const transition = { skipTransition: vi.fn(), ready: { catch: vi.fn() } };
  const doc = {
    documentElement: root,
    activeViewTransition: null as typeof transition | null,
    under: icon as unknown,
    elementFromPoint: () => doc.under,
    addEventListener: (type: string, handler: Handler) => handlers.set(type, handler),
    removeEventListener: (type: string) => handlers.delete(type),
  };
  const uninstall = keepClicksDuringTransitions(doc as unknown as Document);
  const fire = (type: string, target: unknown) => {
    const event: FakeEvent = { button: 0, target, clientX: 10, clientY: 10, stopImmediatePropagation: vi.fn() };
    handlers.get(type)?.(event);
    return event;
  };
  return { doc, root, link, icon, other, transition, fire, uninstall, handlers };
};
describe('keepClicksDuringTransitions', () => {
  it('ends the transition and passes the click to the control under the pointer', () => {
    const { doc, root, link, transition, fire } = setup();
    doc.activeViewTransition = transition;
    fire('pointerdown', root);
    expect(transition.skipTransition).toHaveBeenCalledTimes(1);
    expect(transition.ready.catch).toHaveBeenCalledTimes(1);
    const misdirected = fire('click', root);
    expect(misdirected.stopImmediatePropagation).toHaveBeenCalledTimes(1);
    expect(link.focus).toHaveBeenCalledTimes(1);
    expect(link.click).toHaveBeenCalledTimes(1);
    const later = fire('click', root);
    expect(later.stopImmediatePropagation).not.toHaveBeenCalled();
    expect(link.click).toHaveBeenCalledTimes(1);
  });
  it('leaves presses alone when no transition is running', () => {
    const { root, link, fire } = setup();
    fire('pointerdown', root);
    fire('click', root);
    expect(link.click).not.toHaveBeenCalled();
  });
  it('does not click twice when the browser already delivered the click', () => {
    const { doc, root, icon, link, transition, fire } = setup();
    doc.activeViewTransition = transition;
    fire('pointerdown', root);
    fire('click', icon);
    expect(link.click).not.toHaveBeenCalled();
  });
  it('drops the click when the pointer left the control before release', () => {
    const { doc, root, link, other, transition, fire } = setup();
    doc.activeViewTransition = transition;
    fire('pointerdown', root);
    doc.under = other;
    fire('click', root);
    expect(link.click).not.toHaveBeenCalled();
    expect(other.click).not.toHaveBeenCalled();
  });
  it('stops listening once removed', () => {
    const { handlers, uninstall } = setup();
    uninstall();
    expect(handlers.size).toBe(0);
  });
});