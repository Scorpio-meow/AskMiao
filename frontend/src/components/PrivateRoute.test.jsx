import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Navigate } from 'react-router-dom';
import { mount } from '../testing/fakeHooks';
import { PublicRoute } from './PrivateRoute';
const router = vi.hoisted(() => ({ location: { pathname: '/login', state: null } }));
vi.mock('react', async (importOriginal) => ({
  ...(await importOriginal()),
  ...(await import('../testing/fakeHooks')).fakeHooks,
}));
vi.mock('react-router-dom', async (importOriginal) => ({
  ...(await importOriginal()),
  useLocation: () => router.location,
}));
let token;
beforeEach(() => {
  token = 'x';
  vi.stubGlobal('localStorage', { getItem: (key) => (key === 'access_token' ? token : null) });
});
afterEach(() => {
  vi.unstubAllGlobals();
});
describe('the sign-in page once someone is signed in', () => {
  it.each([
    [null, '/'],
    [{ from: { pathname: '/verify-email' } }, '/verify-email'],
  ])('continues to where the visitor was going', (state, to) => {
    router.location = { pathname: '/login', state };
    expect(mount(PublicRoute, { element: <form /> })(Navigate)[0].props).toMatchObject({ to, replace: true });
  });
  it('is shown to visitors', () => {
    token = null;
    const find = mount(PublicRoute, { element: <form /> });
    expect(find('form')).toHaveLength(1);
    expect(find(Navigate)).toEqual([]);
  });
});