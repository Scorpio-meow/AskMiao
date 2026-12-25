import { useState } from 'react';
import { useNavigate, useLocation, Link } from 'react-router-dom';
import { useAuth } from '../hooks/useAuth';
import { LOGOUT_UNCONFIRMED_PARAM } from '../services/api';
import { LOGOUT_UNCONFIRMED_NOTICE } from '../services/authService';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import { useRegistrationStatus } from '../hooks/useRegistrationStatus';
import { APP_NAME, APP_TAGLINE } from '../config/brand';
import { TextField, Button, Alert, IconButton, Icon } from '../components/ui';
import markUrl from '../assets/brand/askmiao-mark.png';
import styles from './Auth.module.css';
const LoginPage = () => {
  const navigate = useNavigate();
  const location = useLocation();
  const { login, loading, error: authError } = useAuth();
  const [formData, setFormData] = useState({
    username: '',
    password: ''
  });
  const [showPassword, setShowPassword] = useState(false);
  const [localError, setLocalError] = useState('');
  const registration = useRegistrationStatus();
  useDocumentTitle('登入');
  const from = location.state?.from?.pathname || '/';
  const logoutUnconfirmed = new URLSearchParams(location.search).has(LOGOUT_UNCONFIRMED_PARAM);
  const notice = location.state?.notice || (logoutUnconfirmed ? LOGOUT_UNCONFIRMED_NOTICE : null);
  const handleChange = (e) => {
    setFormData({
      ...formData,
      [e.target.name]: e.target.value
    });
    if (localError) setLocalError('');
  };
  const handleSubmit = async (e) => {
    e.preventDefault();
    if (!formData.username || !formData.password) {
      setLocalError('請輸入使用者名稱和密碼');
      return;
    }
    setLocalError('');
    const result = await login(formData.username, formData.password);
    if (result.success) {
      navigate(from, { replace: true });
    }
  };
  const error = localError || authError;
  return (
    <div className={styles.container}>
      <div className={styles.card}>
        <div className={styles.header}>
          <div className={styles.headerIcon}>
            <img src={markUrl} alt="" width="44" height="44" />
          </div>
          <h1 className={styles.title}>登入 {APP_NAME}</h1>
          <p className={styles.subtitle}>使用您的帳號登入系統</p>
        </div>
        {notice && !error && (
          <Alert severity={notice.severity} className={styles.alert}>
            {notice.message}
          </Alert>
        )}
        {error && (
          <Alert severity="error" className={styles.alert}>
            {error}
          </Alert>
        )}
        <form onSubmit={handleSubmit} className={styles.form}>
          <TextField
            fullWidth
            label="使用者名稱或電子郵件"
            name="username"
            value={formData.username}
            onChange={handleChange}
            disabled={loading}
            autoFocus
            autoComplete="username"
          />
          <TextField
            fullWidth
            label="密碼"
            name="password"
            type={showPassword ? 'text' : 'password'}
            value={formData.password}
            onChange={handleChange}
            disabled={loading}
            autoComplete="current-password"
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
          <Button
            fullWidth
            type="submit"
            variant="primary"
            size="lg"
            disabled={loading}
            loading={loading}
            className={styles.submitBtn}
          >
            登入
          </Button>
        </form>
        {registration?.enabled && (
          <div className={styles.footer}>
            還沒有帳號？
            <Link to="/register" className={styles.link}>
              立即註冊
            </Link>
          </div>
        )}
      </div>
      <p className={styles.copyright}>
        <span>{APP_NAME}</span>
        <span>{APP_TAGLINE}</span>
      </p>
    </div>
  );
};
export default LoginPage;