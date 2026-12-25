import { parseMarkdown } from './markdownTree';
self.onmessage = ({ data }: MessageEvent<string>) => self.postMessage(parseMarkdown(data));
self.postMessage('ready');