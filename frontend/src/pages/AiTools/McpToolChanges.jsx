import { Fragment } from 'react';
import { Alert } from '../../components/ui';
import { revealHiddenCharacters } from '../Chat/chatFormat';
import styles from './AiTools.module.css';
const FIELD_LABELS = { title: '標題', name: '名稱', description: '說明', inputSchema: '參數定義', arguments: '參數' };
const formatValue = (value) => (value === null || value === undefined
  ? '（無）'
  : revealHiddenCharacters(typeof value === 'string' ? value : JSON.stringify(value, null, 2)));
const names = (list) => list.map(revealHiddenCharacters).join('、');
export default function McpToolChanges({ result, onClose }) {
  const { server, approval_reset: approvalReset } = result;
  const kinds = [['工具', result.tool_changes], ['resource ', result.resource_changes], ['prompt ', result.prompt_changes]]
    .filter(([, changes]) => changes.added.length || changes.removed.length || changes.changed.length);
  if (kinds.length === 0) return null;
  return (
    <Alert severity={approvalReset ? 'warning' : 'info'} onClose={onClose}>
      <strong>「{server.display_name}」提供的內容和上次探索時不同</strong>
      {approvalReset && <p>這台伺服器已恢復為呼叫前需要核准。確認下列變更沒有問題後，可以在編輯畫面關閉核准。</p>}
      <ul className={styles.warningList}>
        {kinds.map(([kind, changes]) => (
          <Fragment key={kind}>
            {changes.added.length > 0 && <li>{kind}新增：{names(changes.added)}</li>}
            {changes.removed.length > 0 && <li>{kind}移除：{names(changes.removed)}</li>}
            {changes.changed.map(({ uri, name = uri, before, after }) => (
              <li key={name}>
                <details>
                  <summary>{kind}修改：{revealHiddenCharacters(name)}（{Object.keys(after).map((field) => FIELD_LABELS[field] || field).join('、')}）</summary>
                  {Object.keys(after).map((field) => (
                    <div key={field}>
                      <p>{FIELD_LABELS[field] || field}，修改前：</p>
                      <pre className={styles.codeViewer}>{formatValue(before[field])}</pre>
                      <p>修改後：</p>
                      <pre className={styles.codeViewer}>{formatValue(after[field])}</pre>
                    </div>
                  ))}
                </details>
              </li>
            ))}
          </Fragment>
        ))}
      </ul>
    </Alert>
  );
}