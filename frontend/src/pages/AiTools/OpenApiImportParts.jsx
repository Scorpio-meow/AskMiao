import { Alert } from '../../components/ui';
import { MethodBadge, Tag } from './CatalogParts';
import { CheckOption, FormSection } from './FormParts';
import { AUTH_TYPE_LABELS, endpointBadge, endpointDestinations, endpointParameterCount, endpointTarget, isWorkflow } from './openApiImport';
import styles from './AiTools.module.css';
export function EndpointItem({ endpoint, mainOrigin, checked, onToggle }) {
  const otherHosts = isWorkflow(endpoint) ? [] : endpointDestinations(endpoint, mainOrigin).filter((destination) => destination !== mainOrigin);
  return (
    <label className={`${styles.endpointItem} ${checked ? styles.endpointSelected : ''}`}>
      <input type="checkbox" className={styles.endpointCheck} checked={checked} onChange={onToggle} />
      <span className={styles.endpointBody}>
        <span className={styles.endpointTitleLine}>
          <MethodBadge method={endpoint.method}>{endpointBadge(endpoint)}</MethodBadge>
          <span className={styles.endpointPath}>{endpointTarget(endpoint)}</span>
        </span>
        <span className={styles.endpointSummary}>{endpoint.display_name}</span>
        {otherHosts.map((host) => (
          <span key={host} className={styles.endpointWarnings}>
            {mainOrigin ? '送到另一台主機' : '送到'}：<span className={styles.mono}>{host}</span>
          </span>
        ))}
        {endpoint.warnings?.length > 0 && (
          <span className={styles.endpointWarnings}>{endpoint.warnings.join('；')}</span>
        )}
      </span>
      <span className={styles.endpointTags}>
        {endpoint.auth_type && endpoint.auth_type !== 'none' && (
          <Tag>{AUTH_TYPE_LABELS[endpoint.auth_type] || endpoint.auth_type}</Tag>
        )}
        <Tag>{endpointParameterCount(endpoint)} 參數</Tag>
      </span>
    </label>
  );
}
export function TokenDestinations({ destinations, mainOrigin, approved, onToggle }) {
  if (destinations.length === 0) {
    return (
      <Alert severity="info">
        選取的端點使用其他驗證方式，或規格沒有伺服器位址，所以匯入時不會套用這個權杖。需要的金鑰請在匯入後編輯工具填入。
      </Alert>
    );
  }
  return (
    <FormSection title="權杖要送往哪些主機" description="只有勾選的主機會收到這個權杖。工作流程會連到的每一台主機都勾選了才會帶上權杖。">
      {destinations.map((destination) => (
        <CheckOption
          key={destination}
          type="checkbox"
          checked={approved.includes(destination)}
          onChange={() => onToggle(destination)}
          label={destination}
          hint={destination === mainOrigin ? '整份規格的伺服器' : '規格中部分端點指定的主機，確認信任再勾選'}
        />
      ))}
    </FormSection>
  );
}