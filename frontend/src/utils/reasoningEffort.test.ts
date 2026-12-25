import { describe, expect, it } from 'vitest';
import { supportsReasoningEffort } from './reasoningEffort';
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