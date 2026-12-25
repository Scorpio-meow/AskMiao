import { adminService, llmConnectionService, skillService, type LlmConnectionPayload, type UserConnectionAccess } from './api';
const sorted = (ids: number[] | null): number[] | null => ids && [...ids].sort((a, b) => a - b);
export const sameAccess = (a: number[] | null, b: number[] | null): boolean => JSON.stringify(sorted(a)) === JSON.stringify(sorted(b));
export const restrictedConnectionIds = (access: UserConnectionAccess): number[] =>
  access.shared.filter((connection) => !connection.all_users && connection.allowed).map((connection) => connection.id);
export class AccessChangedError extends Error {
  constructor() {
    super('其他人剛改過這份使用權限，這次沒有儲存。請關閉視窗後重新開啟，確認目前的內容再修改。');
  }
}
const requireUnchanged = (latest: number[] | null, opened: number[] | null): void => {
  if (!sameAccess(latest, opened)) throw new AccessChangedError();
};
export const updateSkillAccess = async (skill: { id: number; allowed_user_ids: number[] | null }, userIds: number[] | null): Promise<boolean> => {
  if (sameAccess(userIds, skill.allowed_user_ids)) return false;
  const latest = await skillService.getSkill(skill.id);
  requireUnchanged(latest.skill.allowed_user_ids, skill.allowed_user_ids);
  await skillService.updateSkillSettings(skill.id, { allowed_user_ids: userIds || [] });
  return true;
};
export const updateSharedConnection = async (
  connection: { id: number; allowed_user_ids?: number[] | null },
  payload: LlmConnectionPayload,
): Promise<void> => {
  if (payload.allowed_user_ids) {
    const latest = (await llmConnectionService.getShared()).find(({ id }) => id === connection.id);
    if (latest) requireUnchanged(latest.allowed_user_ids ?? null, connection.allowed_user_ids ?? null);
  }
  await llmConnectionService.updateShared(connection.id, payload);
};
export const requireUnchangedConnections = async (userId: number, opened: UserConnectionAccess): Promise<void> => {
  requireUnchanged(restrictedConnectionIds(await adminService.getUserConnections(userId)), restrictedConnectionIds(opened));
};