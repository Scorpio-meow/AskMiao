import { useState } from 'react';
import { Navigate, useNavigate, Link } from 'react-router-dom';
import { useAuth } from '../hooks/useAuth';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { useRegistrationStatus } from '../hooks/useRegistrationStatus';
import { useEmailLinkToken } from '../hooks/useEmailLinkToken';
import authService, { LOGOUT_UNCONFIRMED_NOTICE } from '../services/authService';
import { linkEmail } from '../utils/tokenUtils';
import AuthCard from '../components/AuthCard';
import { requestErrorMessage } from '../components/LlmConnections/requestErrorMessage';
import { TextField, Button, Alert, IconButton, Icon, Spinner } from '../components/ui';
import styles from './Auth.module.css';
const TOKEN_KEY = 'register_token';
const SIGN_IN_FOOTER = (
  <div className={styles.footer}>
    已有帳號？
    <Link to="/login" className={styles.link}>
      立即登入
    </Link>
  </div>
);
export function EmailRequest() {
  const [email, setEmail] = useState('');
  const [sentTo, setSentTo] = useState('');
  const [resent, setResent] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState('');
  const send = async (address) => {
    setSending(true);
    setError('');
    try {
      await authService.requestRegistrationEmail(address);
      setResent(address === sentTo);
      setSentTo(address);
    } catch (err) {
      setError(requestErrorMessage(err, '寄送驗證信失敗，請稍後再試'));
    } finally {
      setSending(false);
    }
  };
  const handleSubmit = (e) => {
    e.preventDefault();
    return send(email.trim());
  };
  const errorAlert = error && <Alert severity="error" className={styles.alert}>{error}</Alert>;
  if (sentTo) {
    return (
      <AuthCard title="請查看信箱" focusTitle>
        {errorAlert}
        <Alert severity="success" className={styles.alert}>
          {resent ? '已再次寄出，' : ''}驗證信已寄到 {sentTo}，請在 60 分鐘內開啟信中的連結。
        </Alert>
        <p className={styles.hint}>沒收到時，請先看看垃圾郵件匣。短時間內重複申請可能不會再寄。</p>
        <div className={styles.actions}>
          <Button fullWidth variant="secondary" onClick={() => send(sentTo)} loading={sending}>重新寄送</Button>
          <Button fullWidth variant="text" onClick={() => { setError(''); setSentTo(''); }} disabled={sending}>換一個信箱</Button>
        </div>
        {SIGN_IN_FOOTER}
      </AuthCard>
    );
  }
  return (
    <AuthCard title="建立新帳號" subtitle="先驗證電子郵件，再設定使用者名稱與密碼">
      {errorAlert}
      <form onSubmit={handleSubmit} className={styles.form}>
        <TextField
          fullWidth
          label="電子郵件"
          name="email"
          type="email"
          value={email}
          onChange={(e) => setEmail(e.target.value)}
          disabled={sending}
          autoFocus
          autoComplete="email"
          required
        />
        <Button fullWidth type="submit" size="lg" loading={sending} className={styles.submitBtn}>寄出驗證信</Button>
      </form>
      {SIGN_IN_FOOTER}
    </AuthCard>
  );
}
export function RegisterForm({ token, notice }) {
  const navigate = useNavigate();
  const [verifiedEmail] = useState(() => token && linkEmail(token));
  const { register, loading, error: authError } = useAuth();
  const [formData, setFormData] = useState({
    username: '',
    email: '',
    password: '',
    confirmPassword: ''
  });
  const [showPassword, setShowPassword] = useState(false);
  const [localError, setLocalError] = useState('');
  const [submitAttempted, setSubmitAttempted] = useState(false);
  const [success, setSuccess] = useState(false);
  const passwordRequirements = [
    { key: 'length', label: '至少 8 個字元', met: formData.password.trim().length >= 8 },
    {
      key: 'match',
      label: '兩次密碼輸入一致',
      met: formData.password === formData.confirmPassword && formData.password.length > 0
    },
  ];
  const isPasswordValid = passwordRequirements.every((req) => req.met);
  const handleChange = (e) => {
    setFormData({
      ...formData,
      [e.target.name]: e.target.value
    });
    if (localError) setLocalError('');
  };
  const handleSubmit = async (e) => {
    e.preventDefault();
    setSubmitAttempted(true);
    const { username, email, password } = formData;
    if (!username || !(token || email) || !password) {
      setLocalError('請填寫所有必填欄位');
      return;
    }
    if (!isPasswordValid) {
      setLocalError('密碼尚未符合下列要求');
      return;
    }
    setLocalError('');
    const result = await register(token ? { username, password, token } : { username, password, email });
    if (result.success) {
      sessionStorage.removeItem(TOKEN_KEY);
      setSuccess(true);
      setTimeout(() => {
        navigate('/', { replace: true });
      }, 2000);
    }
  };
  const error = localError || authError;
  if (success) {
    return (
      <div className={styles.container}>
        <div className={`${styles.card} ${styles.successCard}`} role="status">
          <div className={styles.successIcon}>
            <Icon name="check-circle" size={64} />
          </div>
          <h1 className={styles.title}>註冊成功！</h1>
          <p className={styles.subtitle}>正在前往首頁...</p>
        </div>
      </div>
    );
  }
  return (
    <AuthCard title="建立新帳號" subtitle={token ? '設定使用者名稱與密碼，完成註冊' : '填寫以下資料完成註冊'}>
      {notice && <Alert severity={notice.severity} className={styles.alert}>{notice.message}</Alert>}
      {error && (
        <Alert severity="error" className={styles.alert}>
          {error}
        </Alert>
      )}
      {verifiedEmail && <p className={styles.hint}>要驗證的信箱：<strong>{verifiedEmail}</strong></p>}
      <form onSubmit={handleSubmit} className={styles.form} noValidate>
        <TextField
          fullWidth
          label="使用者名稱"
          name="username"
          value={formData.username}
          onChange={handleChange}
          disabled={loading}
          autoFocus
          autoComplete="username"
          required
          helperText="3–50 個字元，只能包含中文、英文字母、數字、底線（_）與連字號（-）"
        />
        {!token && (
          <TextField
            fullWidth
            label="電子郵件"
            name="email"
            type="email"
            value={formData.email}
            onChange={handleChange}
            disabled={loading}
            autoComplete="email"
            required
          />
        )}
        <TextField
          fullWidth
          label="密碼"
          name="password"
          type={showPassword ? 'text' : 'password'}
          value={formData.password}
          onChange={handleChange}
          disabled={loading}
          autoComplete="new-password"
          required
          aria-describedby="password-requirements"
          endAdornment={
            <IconButton
              size="sm"
              onClick={() => setShowPassword(!showPassword)}
              aria-label={showPassword ? '隱藏密碼' : '顯示密碼'}
            >
              <Icon name={showPassword ? 'visibility-off' : 'visibility'} size={18} />
            </IconButton>
          }
        />
        <TextField
          fullWidth
          label="確認密碼"
          name="confirmPassword"
          type={showPassword ? 'text' : 'password'}
          value={formData.confirmPassword}
          onChange={handleChange}
          disabled={loading}
          autoComplete="new-password"
          required
        />
        <div className={styles.requirements} id="password-requirements">
          <div className={styles.requirementsTitle}>密碼要求：</div>
          <ul className={styles.requirementList} role="list">
            {passwordRequirements.map((req) => {
              const state = req.met ? 'met' : submitAttempted ? 'unmet' : 'pending';
              return (
                <li
                  key={req.key}
                  className={`${styles.requirement} ${state === 'met' ? styles.requirementMet : state === 'unmet' ? styles.requirementUnmet : ''}`}
                >
                  <Icon name={state === 'met' ? 'check' : state === 'unmet' ? 'close' : 'info'} size={14} />
                  <span>{req.label}</span>
                  <span className="sr-only">{state === 'met' ? '（已符合）' : '（尚未符合）'}</span>
                </li>
              );
            })}
          </ul>
        </div>
        <Button
          fullWidth
          type="submit"
          variant="primary"
          size="lg"
          disabled={loading}
          loading={loading}
          className={styles.submitBtn}
        >
          註冊
        </Button>
      </form>
      {token && (
        <div className={styles.footer}>
          連結失效了？
          <Link to="/register" replace className={styles.link} onClick={() => sessionStorage.removeItem(TOKEN_KEY)}>
            重新申請驗證信
          </Link>
        </div>
      )}
      {SIGN_IN_FOOTER}
    </AuthCard>
  );
}
const RegisterPage = () => {
  const navigate = useNavigate();
  const registration = useRegistrationStatus();
  const token = useEmailLinkToken(TOKEN_KEY);
  const { user, isAuthenticated, logout, loading } = useAuth();
  const [signedIn, setSignedIn] = useState(isAuthenticated);
  const [notice, setNotice] = useState(null);
  useDocumentTitle('註冊');
  const handleSignOut = async () => {
    const confirmed = await logout();
    if (!confirmed) setNotice(LOGOUT_UNCONFIRMED_NOTICE);
    setSignedIn(false);
  };
  if (signedIn && !token) return <Navigate to="/" replace />;
  if (!registration?.enabled) {
    return (
      <AuthCard title="建立新帳號">
        {registration === null ? (
          <div role="status" aria-label="正在確認是否開放註冊">
            <Spinner size={24} color="var(--color-primary)" />
          </div>
        ) : (
          <Alert severity="info" className={styles.alert}>
            目前不開放註冊，請聯絡管理員建立帳號
          </Alert>
        )}
        {SIGN_IN_FOOTER}
      </AuthCard>
    );
  }
  if (signedIn) {
    return (
      <AuthCard title="建立新帳號">
        <Alert severity="info" className={styles.alert}>目前已用 {user?.username} 登入。要用這個連結註冊新帳號，請先登出。</Alert>
        <div className={styles.actions}>
          <Button fullWidth size="lg" onClick={handleSignOut} loading={loading}>登出並繼續註冊</Button>
          <Button fullWidth variant="text" onClick={() => navigate('/', { replace: true })} disabled={loading}>回到首頁</Button>
        </div>
      </AuthCard>
    );
  }
  if (!registration.emailVerification) return <RegisterForm notice={notice} />;
  return token ? <RegisterForm key={token} token={token} notice={notice} /> : <EmailRequest />;
};
export default RegisterPage;