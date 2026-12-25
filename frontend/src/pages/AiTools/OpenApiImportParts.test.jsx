import { describe, expect, it } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import { EndpointItem, TokenDestinations } from './OpenApiImportParts';
const noop = () => {};
const MAIN = 'https://api.example.com';
const item = (endpoint, mainOrigin = MAIN) =>
  renderToStaticMarkup(<EndpointItem endpoint={{ name: 'x', method: 'GET', path: '/users', display_name: '使用者', ...endpoint }} mainOrigin={mainOrigin} checked onToggle={noop} />);
describe('endpoint list', () => {
  it('names the host of an endpoint that goes somewhere else', () => {
    const html = item({ base_url: 'https://api.example.com@other.example/v1' });
    expect(html).toContain('送到另一台主機');
    expect(html).toContain('>https://other.example<');
  });
  it('does not repeat the host the whole document uses', () => {
    expect(item({ base_url: 'https://api.example.com/v2' })).not.toContain('送到');
    expect(item({})).not.toContain('送到');
  });
  it('names the host when the document has no server of its own', () => {
    expect(item({ base_url: 'https://other.example' }, '')).toContain('送到：<span');
  });
});
describe('token recipients', () => {
  it('says that the token is not used when no host can receive it', () => {
    const html = renderToStaticMarkup(<TokenDestinations destinations={[]} mainOrigin={MAIN} approved={[MAIN]} onToggle={noop} />);
    expect(html).toContain('不會套用這個權杖');
    expect(html).not.toContain('<input');
  });
  it('leaves other hosts unticked until the administrator approves them', () => {
    const html = renderToStaticMarkup(
      <TokenDestinations destinations={[MAIN, 'https://other.example']} mainOrigin={MAIN} approved={[MAIN]} onToggle={noop} />,
    );
    const inputs = [...html.matchAll(/<input[^>]*>/g)].map(([tag]) => tag.includes('checked'));
    expect(inputs).toEqual([true, false]);
    expect(html).toContain('https://other.example');
    expect(html).toContain('確認信任再勾選');
  });
});