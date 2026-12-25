import { APP_NAME, APP_TAGLINE } from '../config/brand';
import markUrl from '../assets/brand/askmiao-mark.png';
import styles from '../pages/Auth.module.css';
const focusElement = (element) => element?.focus();
export default function AuthCard({ title, subtitle, focusTitle, children }) {
  return (
    <div className={styles.container}>
      <div className={styles.card}>
        <div className={styles.header}>
          <div className={styles.headerIcon}>
            <img src={markUrl} alt="" width="44" height="44" />
          </div>
          <h1 className={styles.title} tabIndex={focusTitle ? -1 : undefined} ref={focusTitle ? focusElement : undefined}>{title}</h1>
          {subtitle && <p className={styles.subtitle}>{subtitle}</p>}
        </div>
        {children}
      </div>
      <p className={styles.copyright}>
        <span>{APP_NAME}</span>
        <span>{APP_TAGLINE}</span>
      </p>
    </div>
  );
}