import { useEffect, useState } from 'react';
import authService, { RegistrationStatus } from '../services/authService';
export function useRegistrationStatus(): RegistrationStatus | null {
  const [status, setStatus] = useState<RegistrationStatus | null>(null);
  useEffect(() => {
    let active = true;
    authService.getRegistrationStatus()
      .then((current) => {
        if (active) setStatus(current);
      })
      .catch(() => {
        if (active) setStatus({ enabled: false, emailVerification: false });
      });
    return () => {
      active = false;
    };
  }, []);
  return status;
}
export default useRegistrationStatus;