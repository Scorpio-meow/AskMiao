import { sameAccess } from '../../services/accessUpdates';
import { changedFields } from '../../utils/changedFields';
export const parseModels = (text) => [...new Set(text.split(/[\n,]/).map((model) => model.trim()).filter(Boolean))];
export const connectionPayload = (form, { connection, shared, preset }) => {
  const fields = {
    name: form.name,
    provider: form.provider,
    api_base: form.api_base,
    models: parseModels(form.models),
    max_output_tokens: preset.uses_max_output_tokens && form.max_output_tokens ? Number(form.max_output_tokens) : null,
    omit_reasoning_effort: preset.can_omit_reasoning_effort && form.omit_reasoning_effort,
  };
  const endpoint = { provider: form.provider, api_base: form.api_base };
  const access = form.restricted ? [...form.selected].sort((a, b) => a - b) : null;
  return {
    ...(connection ? changedFields(fields, connection) : fields),
    ...(form.api_key ? { ...endpoint, api_key: form.api_key } : {}),
    ...(shared && (!connection || !sameAccess(access, connection.allowed_user_ids)) ? { allowed_user_ids: access || [] } : {}),
  };
};