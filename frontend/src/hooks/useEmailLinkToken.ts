import { useEffect, useMemo } from 'react';
import { useLocation } from 'react-router-dom';
const hideFragment = () => window.history.replaceState(window.history.state, '', window.location.pathname + window.location.search);
export function useEmailLinkToken(storageKey: string): string | null {
  const location = useLocation();
  const linkToken = new URLSearchParams(location.hash.slice(1)).get('token');
  const storedToken = useMemo(() => sessionStorage.getItem(storageKey), [location, storageKey]);
  useEffect(() => {
    if (linkToken) sessionStorage.setItem(storageKey, linkToken);
  }, [linkToken, storageKey]);
  useEffect(() => {
    if (linkToken) hideFragment();
  }, [location, linkToken]);
  useEffect(() => {
    window.addEventListener('hashchange', hideFragment);
    return () => window.removeEventListener('hashchange', hideFragment);
  }, []);
  return linkToken || storedToken;
}
export default useEmailLinkToken;