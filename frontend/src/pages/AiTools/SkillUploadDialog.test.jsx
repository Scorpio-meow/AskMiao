import { describe, expect, it, vi } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import SkillUploadDialog from './SkillUploadDialog';
vi.mock('../../components/ui', async (importOriginal) => ({
  ...(await importOriginal()),
  Dialog: ({ children }) => <div>{children}</div>,
}));
const noop = () => {};
const render = (skill) => renderToStaticMarkup(<SkillUploadDialog skill={skill} onClose={noop} onSaved={noop} />);
describe('skill upload dialog', () => {
  it('warns about scripts when the skill being updated may run them', () => {
    const html = render({ name: 'report', allow_scripts: true });
    expect(html).toContain('這個技能目前允許執行腳本');
    expect(html).not.toContain('腳本不會被執行');
  });
  it('shows no warning for a new skill or one without script permission', () => {
    expect(render(undefined)).not.toContain('目前允許執行腳本');
    expect(render({ name: 'report', allow_scripts: false })).not.toContain('目前允許執行腳本');
  });
});