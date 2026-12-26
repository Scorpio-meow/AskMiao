import { describe, expect, it } from 'vitest';
import { REASONING_EFFORT_OPTIONS, resolveReasoningEffort, supportsReasoningEffort } from './reasoningEffort';
describe('supportsReasoningEffort', () => {
  it('offers the highest efforts on Claude 4.7 and later, including models released later', () => {
    for (const model of ['claude-opus-5-6', 'claude-fable-5-2', 'claude-haiku-5-5', 'claude-opus-4-7']) {
      expect(supportsReasoningEffort(model, 'xhigh')).toBe(true);
    }
  });
  it('hides them on earlier Claude models, with or without a date in the name', () => {
    for (const model of ['claude-sonnet-4-6', 'claude-haiku-4-5', 'claude-opus-4-5-20251101']) {
      expect(supportsReasoningEffort(model, 'xhigh')).toBe(false);
      expect(supportsReasoningEffort(model, 'high')).toBe(true);
    }
  });
});
describe('Cloudflare Workers AI models', () => {
  const resolved = (model: string) => REASONING_EFFORT_OPTIONS.map(({ value }) => resolveReasoningEffort(model, value));
  it('moves an unsupported effort to the level the backend would send', () => {
    expect(resolved('@cf/google/gemma-4-26b-a4b-it')).toEqual(['none', 'high', 'high', 'high', 'high', 'high']);
    expect(resolved('@cf/openai/gpt-oss-120b')).toEqual(['low', 'low', 'medium', 'high', 'high', 'high']);
    expect(resolved('@cf/qwen/qwen3.8-27b')).toEqual(['none', 'low', 'medium', 'xhigh', 'xhigh', 'xhigh']);
    expect(resolved('@cf/deepseek-ai/deepseek-v4.1-flash-1214')).toEqual(['none', 'low', 'high', 'high', 'max', 'max']);
    expect(resolved('@cf/zai-org/glm-5.3')).toEqual(['low', 'low', 'high', 'high', 'max', 'max']);
    expect(resolved('@cf/thinkingmachines/inkling-2-small')).toEqual(['none', 'low', 'medium', 'high', 'max', 'max']);
  });
  it('turns off the levels a model does not have', () => {
    expect(supportsReasoningEffort('@cf/google/gemma-4-26b-a4b-it', 'medium')).toBe(false);
    expect(supportsReasoningEffort('@cf/openai/gpt-oss-120b', 'none')).toBe(false);
    expect(supportsReasoningEffort('@cf/meta/llama-3.3-70b-instruct-fp8-fast', 'medium')).toBe(true);
  });
  it('leaves every level open where the backend picks the nearest one', () => {
    expect(resolveReasoningEffort('openai/gpt-oss-120b', 'max')).toBe('high');
    for (const provider of ['openrouter', 'perplexity', 'groq']) {
      expect(resolveReasoningEffort('openai/gpt-oss-120b', 'max', provider)).toBe('max');
    }
  });
});