import type { ReactNode } from 'react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { chatService } from '../../services/api';
import QuestionCard from './QuestionCard';
const clicks = new Map<string, () => void>();
vi.mock('../../components/ui', async (importOriginal) => ({
  ...(await importOriginal<object>()),
  Button: ({ children, onClick }: { children: ReactNode; onClick?: () => void }) => {
    if (onClick) clicks.set(String(children), onClick);
    return <button type="button">{children}</button>;
  },
}));
afterEach(() => {
  clicks.clear();
  vi.restoreAllMocks();
});
describe('QuestionCard', () => {
  it('answers with the option exactly as the AI worded it', () => {
    const answer = vi.spyOn(chatService, 'answerQuestion').mockResolvedValue(undefined as never);
    const options = ['\uFEFFhttps://a.example/x', ' 全部 ', '否'];
    renderToStaticMarkup(<QuestionCard question={{ question_id: 'q1', step: 1, question: '要哪一個？', options }} />);
    expect(clicks.size).toBe(3);
    for (const option of options) clicks.get(option)?.();
    expect(answer.mock.calls).toEqual(options.map((option) => ['q1', option]));
  });
});