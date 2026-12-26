export const REASONING_EFFORT_OPTIONS = [
  { value: 'none', label: '無推理 (None / 快速)', shortLabel: '無 (None)', compactLabel: '無' },
  { value: 'low', label: '輕度推理 (Low / 平衡)', shortLabel: '輕度 (Low)', compactLabel: '輕度' },
  { value: 'medium', label: '標準推理 (Medium / 預設)', shortLabel: '標準 (Medium)', compactLabel: '標準' },
  { value: 'high', label: '深度推理 (High / 嚴密)', shortLabel: '深度 (High)', compactLabel: '深度' },
  { value: 'xhigh', label: '極致推理 (X-High / 長程)', shortLabel: '極致 (X-High)', compactLabel: '極致' },
  { value: 'max', label: '最大推理 (Max / 無限制)', shortLabel: '最大 (Max)', compactLabel: '最大' },
];
const CLAUDE_WITHOUT_XHIGH = /-4-[0-6](-|$)/;
const EFFORT_ORDER = REASONING_EFFORT_OPTIONS.map(({ value }) => value);
const CLOUDFLARE_EFFORTS: [string, string[]][] = [
  ['@cf/google/gemma-4', ['none', 'high']],
  ['@cf/zai-org/glm-4.7', ['none', 'high']],
  ['@cf/openai/gpt-oss', ['low', 'medium', 'high']],
  ['@cf/qwen/qwen3.8', ['none', 'low', 'medium', 'xhigh']],
  ['@cf/deepseek-ai/deepseek-v4', ['none', 'low', 'high', 'max']],
  ['@cf/zai-org/glm-5', ['low', 'high', 'max']],
  ['@cf/thinkingmachines/inkling', ['none', 'low', 'medium', 'high', 'max']],
];
const PROVIDERS_CHOOSING_THE_NEAREST = ['openrouter', 'perplexity', 'groq'];
const cloudflareEfforts = (model: string) => CLOUDFLARE_EFFORTS.find(([prefix]) => model.startsWith(prefix))?.[1];
export const supportsReasoningEffort = (model: string, effort: string, provider = ''): boolean => {
  if (PROVIDERS_CHOOSING_THE_NEAREST.includes(provider)) {
    return true;
  }
  if (model.startsWith('claude-')) {
    return (effort !== 'xhigh' && effort !== 'max') || !CLAUDE_WITHOUT_XHIGH.test(model);
  }
  if (model.startsWith('gemini-')) {
    if (effort === 'none') {
      return model.startsWith('gemini-2.5');
    }
    return effort !== 'xhigh' && effort !== 'max';
  }
  const efforts = cloudflareEfforts(model);
  if (efforts) {
    return efforts.includes(effort);
  }
  if (effort === 'max') {
    return model.startsWith('gpt-6');
  }
  return true;
};
export const resolveReasoningEffort = (model: string, effort: string, provider = ''): string => {
  if (supportsReasoningEffort(model, effort, provider)) {
    return effort;
  }
  const efforts = cloudflareEfforts(model);
  if (efforts) {
    const chosen = EFFORT_ORDER.indexOf(effort);
    return efforts.find((value) => EFFORT_ORDER.indexOf(value) > chosen) ?? efforts[efforts.length - 1];
  }
  return effort === 'none' ? 'low' : 'high';
};