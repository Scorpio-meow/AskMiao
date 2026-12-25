import { describe, expect, it } from 'vitest';
import { ErrorBoundary } from './ErrorBoundary';
describe('ErrorBoundary', () => {
  it('replaces only its own content after a render error', () => {
    const boundary = new ErrorBoundary({ children: '內容', fallback: '無法顯示' });
    expect(boundary.render()).toBe('內容');
    boundary.state = ErrorBoundary.getDerivedStateFromError();
    expect(boundary.render()).toBe('無法顯示');
  });
});