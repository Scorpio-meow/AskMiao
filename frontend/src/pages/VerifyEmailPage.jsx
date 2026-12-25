import { useState } from 'react';
import { Navigate, useNavigate } from 'react-router-dom';
import { useAuth } from '../hooks/useAuth';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { useEmailLinkToken } from '../hooks/useEmailLinkToken';
import authService, { LOGOUT_UNCONFIRMED_NOTICE } from '../services/authService';
import { linkEmail } from '../utils/tokenUtils';
import AuthCard from '../components/AuthCard';
import { requestErrorMessage } from '../components/LlmConnections/requestErrorMessage';
import { Alert, Button } from '../components/ui';
import styles from './Auth.module.css';
const TOKEN_KEY = 'verify_email_token';
const FROM_HERE = { pathname: '/verify-email' };
const SIGN_IN_NOTICE = { message: '請用申請驗證的帳號登入，登入後會繼續確認電子郵件', severity: 'info' };
export function ConfirmEmail({ token }) {
  const navigate = useNavigate();
  const { user, isAuthenticated, logout } = useAuth();
  const [confirming, setConfirming] = useState(false);
  const [confirmedEmail, setConfirmedEmail] = useState('');
  const [unusable, setUnusable] = useState(!token);
  const [error, setError] = useState('');
  const [email] = useState(() => token && linkEmail(token));
  const handleConfirm = async () => {
    setConfirming(true);
    setError('');
    try {
      const updated = await authService.confirmEmail(token);
      sessionStorage.removeItem(TOKEN_KEY);
      setConfirmedEmail(updated.email);
    } catch (err) {
      setError(requestErrorMessage(err, '確認失敗，請稍後再試'));
      if (err?.response?.status === 400) {
        sessionStorage.removeItem(TOKEN_KEY);
        setUnusable(true);
      }
    } finally {
      setConfirming(false);
    }
  };
  const handleSwitchAccount = async () => {
    const confirmed = await logout();
    if (!confirmed) navigate('/login', { replace: true, state: { from: FROM_HERE, notice: LOGOUT_UNCONFIRMED_NOTICE } });
  };
  if (confirmedEmail) {
    return (
      <AuthCard title="電子郵件已確認" focusTitle>
        <Alert severity="success" className={styles.alert}>你的帳號現在使用 {confirmedEmail}。</Alert>
        <Button fullWidth size="lg" onClick={() => navigate('/', { replace: true })}>開始使用</Button>
      </AuthCard>
    );
  }
  if (unusable) {
    return (
      <AuthCard title={error ? '無法確認電子郵件' : '確認電子郵件'} focusTitle={Boolean(error)}>
        <Alert severity={error ? 'error' : 'info'} className={styles.alert}>
          {error || '目前沒有待確認的電子郵件。如果還沒確認過，請直接開啟驗證信中的連結。'}
        </Alert>
        <p className={styles.hint}>需要新的驗證信時，請到個人資料重新寄送。</p>
        <Button fullWidth size="lg" onClick={() => navigate('/profile', { replace: true })}>前往個人資料</Button>
      </AuthCard>
    );
  }
  if (!isAuthenticated) return <Navigate to="/login" state={{ from: FROM_HERE, notice: SIGN_IN_NOTICE }} replace />;
  return (
    <AuthCard title="確認電子郵件" subtitle={`目前登入的帳號：${user?.username}`}>
      {error && <Alert severity="error" className={styles.alert}>{error}</Alert>}
      <p className={styles.hint}>
        {email && <>要確認的信箱：<strong>{email}</strong>。</>}按下「確認信箱」後，這個帳號就會使用信中的電子郵件。
      </p>
      <div className={styles.actions}>
        <Button fullWidth size="lg" onClick={handleConfirm} loading={confirming}>確認信箱</Button>
        <Button fullWidth variant="text" onClick={handleSwitchAccount} disabled={confirming}>改用其他帳號登入</Button>
      </div>
    </AuthCard>
  );
}
const VerifyEmailPage = () => {
  const token = useEmailLinkToken(TOKEN_KEY);
  useDocumentTitle('確認電子郵件');
  return <ConfirmEmail key={token} token={token} />;
};
export default VerifyEmailPage;