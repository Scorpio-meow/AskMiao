import { useRef, useState } from 'react';
import { Alert, Button, TextField } from '../components/ui';
import { requestErrorMessage } from '../components/LlmConnections/requestErrorMessage';
import UserEmail from '../components/UserEmail';
import styles from './ProfilePage.module.css';
const FORM_ID = 'profile-email-form';
const SAME_EMAIL = '新的電子郵件和目前的相同';
export default function EmailSettings({ user, onUpdate }) {
  const [mode, setMode] = useState(null);
  const [newEmail, setNewEmail] = useState('');
  const [password, setPassword] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const openedBy = useRef(null);
  const changeButton = useRef(null);
  const verifying = mode === 'verify';
  const close = () => {
    setMode(null);
    openedBy.current.focus();
  };
  const toggle = (next) => (e) => {
    if (saving) return;
    openedBy.current = e.currentTarget;
    setMode(mode === next ? null : next);
    setNewEmail('');
    setPassword('');
    setError('');
    setNotice('');
  };
  const handleSubmit = async (e) => {
    e.preventDefault();
    const email = verifying ? user.email : newEmail.trim();
    if (!verifying && email === user.email) {
      setError(SAME_EMAIL);
      return;
    }
    setSaving(true);
    setError('');
    try {
      const { user: updated, verificationSent } = await onUpdate(email, password);
      if (!verifying && !verificationSent && updated.email === user.email) {
        setError(SAME_EMAIL);
        return;
      }
      if (updated.email_verified !== false) openedBy.current = changeButton.current;
      setNotice(verificationSent
        ? `驗證信已寄到 ${email}，請在 60 分鐘內開啟信中的連結，並以這個帳號登入確認。${verifying ? '' : '確認之前仍使用原本的電子郵件。'}沒收到時，請先看看垃圾郵件匣。`
        : verifying ? '這個電子郵件已經驗證過，不需要再驗證' : `電子郵件已改為 ${updated.email}`);
      close();
    } catch (err) {
      setError(requestErrorMessage(err, verifying ? '寄送驗證信失敗，請稍後再試' : '變更電子郵件失敗，請稍後再試'));
    } finally {
      setSaving(false);
    }
  };
  const toggleProps = (next) => ({
    size: 'sm',
    variant: 'secondary',
    onClick: toggle(next),
    'aria-expanded': mode === next,
    'aria-controls': mode === next ? FORM_ID : undefined,
  });
  return (
    <div className={`${styles.infoItem} ${mode || notice ? styles.infoItemWide : ''}`}>
      <dt className={styles.infoLabel}>電子郵件</dt>
      <dd className={styles.infoValue}><UserEmail user={user} /></dd>
      <dd className={styles.emailActions}>
        {user.email_verified === false && <Button {...toggleProps('verify')}>寄驗證信</Button>}
        <Button ref={changeButton} {...toggleProps('change')}>變更<span className="sr-only">電子郵件</span></Button>
      </dd>
      {notice && <dd className={styles.emailNotice}><Alert severity="success" onClose={() => setNotice('')}>{notice}</Alert></dd>}
      {mode && (
        <dd>
          <form key={mode} id={FORM_ID} className={styles.emailForm} onSubmit={handleSubmit}>
            {error && <Alert severity="error">{error}</Alert>}
            {!verifying && (
              <TextField
                fullWidth
                label="新的電子郵件"
                type="email"
                autoComplete="email"
                value={newEmail}
                onChange={(e) => setNewEmail(e.target.value)}
                autoFocus
                required
              />
            )}
            <TextField
              fullWidth
              label="目前的密碼"
              type="password"
              autoComplete="current-password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              autoFocus={verifying}
              required
            />
            <div className={styles.emailActions}>
              <Button type="submit" size="sm" loading={saving}>{verifying ? '寄出驗證信' : '確認變更'}</Button>
              <Button size="sm" variant="secondary" onClick={close} disabled={saving}>取消</Button>
            </div>
          </form>
        </dd>
      )}
    </div>
  );
}