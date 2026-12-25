import { Button, Icon } from './ui';
import { useDocumentTitle } from '../hooks/useDocumentTitle';
import styles from './Forbidden.module.css';
const PageError = () => {
  useDocumentTitle('頁面發生錯誤');
  return (
    <div className={styles.container}>
      <div className={styles.card}>
        <div className={styles.icon}>
          <Icon name="error" size={26} />
        </div>
        <h1 className={styles.title}>這個頁面無法顯示</h1>
        <p className={styles.description}>顯示內容時發生錯誤。請重新載入；如果一再發生，請通知系統管理員。</p>
        <Button variant="primary" onClick={() => window.location.reload()} startIcon={<Icon name="refresh" size={16} />}>
          重新載入
        </Button>
      </div>
    </div>
  );
};
export default PageError;