// The whole documentation as one Markdown file, in reading order.
import type { APIRoute } from 'astro';
import { docsBySection } from '../lib/llms';
import { SITE } from '../site.mjs';

export const GET: APIRoute = async () => {
	// Links in the sources are site-absolute (/docs/...); spell out the host and base path.
	const root = new URL(import.meta.env.BASE_URL, SITE).href;
	const absolute = (text: string) => text.replace(/\]\(\/(?!\/)/g, `](${root}`);
	const parts: string[] = [];
	for (const [, entries] of await docsBySection()) {
		for (const entry of entries) {
			parts.push(`# ${entry.data.title}\n\n${absolute((entry.body ?? '').trim())}\n`);
		}
	}
	return new Response(parts.join('\n'), {
		headers: { 'Content-Type': 'text/plain; charset=utf-8' },
	});
};
