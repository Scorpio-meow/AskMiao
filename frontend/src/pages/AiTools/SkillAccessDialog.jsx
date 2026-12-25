import { useEffect, useState } from 'react';
import { adminService, skillService } from '../../services/api';
import { updateSkillAccess } from '../../services/accessUpdates';
import { Alert, Button, Dialog, DialogActions, DialogContent, DialogTitle, Icon, Spinner } from '../../components/ui';
import UserEmail from '../../components/UserEmail';
import { CheckOption } from './FormParts';
import { getRequestErrorMessage } from './shared';
import styles from './AiTools.module.css';
export default function SkillAccessDialog({ skill, onClose, onSaved }) {
  const [users, setUsers] = useState(null);
  const [current, setCurrent] = useState(null);
  const [restricted, setRestricted] = useState(false);
  const [selected, setSelected] = useState(new Set());
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  useEffect(() => {
    let cancelled = false;
    Promise.all([adminService.getUsers(), skillService.getSkill(skill.id)])
      .then(([list, { skill: latest }]) => {
        if (cancelled) return;
        setUsers(list);
        setCurrent(latest);
        setRestricted(latest.allowed_user_ids !== null);
        setSelected(new Set(latest.allowed_user_ids || []));
      })
      .catch((err) => {
        if (!cancelled) setError(getRequestErrorMessage(err, '載入使用者範圍失敗'));
      });
    return () => {
      cancelled = true;
    };
  }, [skill.id]);
  const toggle = (userId) => setSelected((prev) => {
    const next = new Set(prev);
    if (next.has(userId)) next.delete(userId);
    else next.add(userId);
    return next;
  });
  const handleSave = async () => {
    if (restricted && selected.size === 0) {
      setError('限定使用者時至少要選擇一位使用者');
      return;
    }
    try {
      setSaving(true);
      setError('');
      if (await updateSkillAccess(current, restricted ? [...selected] : null)) onSaved(`已更新技能「${skill.name}」的使用者範圍`);
      else onClose();
    } catch (err) {
      setError(getRequestErrorMessage(err, '更新使用者範圍失敗'));
    } finally {
      setSaving(false);
    }
  };
  return (
    <Dialog open onClose={saving ? undefined : onClose} maxWidth="md">
      <DialogTitle onClose={onClose} closeDisabled={saving} subtitle="限定後，其他使用者的 AI 看不到這個技能">
        可使用「{skill.name}」的使用者
      </DialogTitle>
      <DialogContent className={styles.dialogBody}>
        {error && <Alert severity="error">{error}</Alert>}
        {current === null && !error && (
          <div className={styles.loadingRow}><Spinner size="sm" /><span>正在載入使用者範圍…</span></div>
        )}
        {current && (
          <fieldset className={styles.formSection}>
            <legend className={styles.formSectionTitle}>使用者範圍</legend>
            <div className={styles.optionGroup}>
              <CheckOption
                type="radio"
                name="skill-access"
                checked={!restricted}
                onChange={() => setRestricted(false)}
                label="所有使用者"
              />
              <CheckOption
                type="radio"
                name="skill-access"
                checked={restricted}
                onChange={() => setRestricted(true)}
                label="只限下列使用者"
                hint={`其他使用者的 AI 看不到這個技能，也無法用 /${skill.name} 指定`}
              />
            </div>
          </fieldset>
        )}
        {current && restricted && (
          <ul className={styles.choiceList} role="list" aria-label="使用者">
            {users.map((user) => (
              <li key={user.id}>
                <CheckOption
                  type="checkbox"
                  checked={selected.has(user.id)}
                  onChange={() => toggle(user.id)}
                  label={user.username}
                  hint={<UserEmail user={user} />}
                />
              </li>
            ))}
          </ul>
        )}
      </DialogContent>
      <DialogActions>
        <Button variant="secondary" onClick={onClose} disabled={saving}>
          取消
        </Button>
        <Button variant="primary" onClick={handleSave} loading={saving} disabled={current === null} startIcon={<Icon name="save" size={16} />}>
          儲存
        </Button>
      </DialogActions>
    </Dialog>
  );
}